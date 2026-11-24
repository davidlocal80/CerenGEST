"""Personal (P13): fichas de empleados y becarios, días de prácticas, coste real desde las nóminas y registro de
jornada. Solo lo ven los socios (módulo «personal»), y sus datos van en un compartimento propio que nunca llega a la
copia de un usuario limitado.

- La ficha cuelga de una persona del estudio (`personas_equipo`, P3): las vacaciones y ausencias son las de P3.
- El registro de jornada no está aquí sino en `jornada.py`, con las horas: cada empleado ficha desde su equipo sin la
  clave de personal. La ficha solo marca en la persona del estudio si ficha y hasta cuándo.
"""

from __future__ import annotations

import json
import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from .bd import ahora, nuevo_id, transaccion
from .terceros import DatoInvalido

D = Decimal
CLASES = {"empleado": "Empleado", "becario": "Becario (prácticas)"}
CONVENIO = "Convenio colectivo estatal de empresas de ingeniería y oficinas de estudios técnicos"
SITUACIONES = {1: "Monoparental con hijos a cargo", 2: "Casado, cónyuge sin rentas (más de 1.500 €)",
               3: "Otra situación o no la comunica"}
CONTRATOS = {1: "General", 2: "De menos de un año"}
SEMANAS_LABORABLES = 46            # para estimar las horas de jornada al año desde las semanales
FACTURABLE_PARTIDA = "85"          # % facturable de partida si la persona aún no tiene coste en la calculadora


# --- Fichas -----------------------------------------------------------------------------------------------------------

def _fecha(texto, campo: str, obligatoria: bool = True) -> str | None:
    t = (texto or "").strip()
    if not t:
        if obligatoria:
            raise DatoInvalido("Escribe la fecha.", campo=campo)
        return None
    try:
        return date.fromisoformat(t).isoformat()
    except ValueError as exc:
        raise DatoInvalido("Fecha no válida.", campo=campo) from exc


def empleados(con, *, todos: bool = True) -> list:
    sql = """SELECT e.*, p.nombre, p.usuario_id FROM empleados e JOIN personas_equipo p ON p.id = e.persona_id"""
    if not todos:
        sql += " WHERE e.fecha_baja IS NULL OR e.fecha_baja >= date('now')"
    return con.execute(sql + " ORDER BY p.nombre COLLATE NOCASE").fetchall()


def obtener(con, id_e: str):
    e = con.execute("""SELECT e.*, p.nombre, p.usuario_id FROM empleados e JOIN personas_equipo p
                       ON p.id = e.persona_id WHERE e.id = ?""", (id_e,)).fetchone()
    if e is None:
        raise DatoInvalido("Esa ficha de personal no existe.")
    return e


def guardar(con, persona_id: str, datos: dict, id_e: str | None = None) -> str:
    """Crea o cambia la ficha de personal de una persona del estudio."""
    from . import nif as nifmod
    from .contabilidad import a_centimos

    if not con.execute("SELECT 1 FROM personas_equipo WHERE id = ?", (persona_id,)).fetchone():
        raise DatoInvalido("Elige la persona del estudio.", campo="persona")
    otra = con.execute("SELECT id FROM empleados WHERE persona_id = ?", (persona_id,)).fetchone()
    if otra and otra["id"] != id_e:
        raise DatoInvalido("Esa persona ya tiene ficha de personal.", campo="persona")
    clase = datos.get("clase") or "empleado"
    if clase not in CLASES:
        raise DatoInvalido("Elige si es empleado o becario.", campo="clase")
    v = {"clase": clase, "fecha_alta": _fecha(datos.get("fecha_alta"), "fecha_alta"),
         "fecha_baja": _fecha(datos.get("fecha_baja"), "fecha_baja", False)}
    if v["fecha_baja"] and v["fecha_baja"] < v["fecha_alta"]:
        raise DatoInvalido("La baja no puede ser anterior al alta.", campo="fecha_baja")
    nif = (datos.get("nif") or "").strip().upper()
    if nif:
        try:
            nif = nifmod.validar(nif).valor
        except Exception as exc:
            raise DatoInvalido(f"NIF: {exc}", campo="nif") from exc
    v["nif"] = nif or None
    nss = re.sub(r"\D", "", datos.get("nss") or "")
    if nss and len(nss) not in (11, 12):
        raise DatoInvalido("El número de la Seguridad Social tiene 12 cifras.", campo="nss")
    v["nss"] = nss or None
    anio = (datos.get("anio_nacimiento") or "").strip()
    if anio and not (anio.isdigit() and 1900 < int(anio) <= date.today().year):
        raise DatoInvalido("Año de nacimiento no válido.", campo="anio_nacimiento")
    v["anio_nacimiento"] = int(anio) if anio else None
    cp = (datos.get("cp") or "").strip()
    if cp and not re.fullmatch(r"\d{5}", cp):
        raise DatoInvalido("El código postal tiene cinco cifras.", campo="cp")
    v["cp"] = cp or None
    for campo, opciones in (("situacion_familiar", SITUACIONES), ("contrato", CONTRATOS)):
        valor = int(datos.get(campo) or (3 if campo == "situacion_familiar" else 1))
        if valor not in opciones:
            raise DatoInvalido("Opción no válida.", campo=campo)
        v[campo] = valor
    from . import nominas_tablas as nt

    v["grupo_cotizacion"] = nt.leer_grupo(datos.get("grupo_cotizacion"))
    jornada = (datos.get("jornada_horas_semana") or "").strip().replace(",", ".")
    try:
        v["jornada_horas_semana"] = float(D(jornada)) if jornada else None
    except Exception as exc:
        raise DatoInvalido("Horas de jornada a la semana: un número.", campo="jornada_horas_semana") from exc
    salario = (datos.get("salario_anual") or "").strip()
    v["salario_anual_cent"] = a_centimos(salario) if salario else None
    v["nombre_fiscal"] = (datos.get("nombre_fiscal") or "").strip() or None
    v["convenio"] = (datos.get("convenio") or "").strip() or CONVENIO
    # P13B: convenio y nivel de las tablas, pagas, contrato temporal y complemento fijo
    if datos.get("convenio_nivel"):
        datos = {**datos, "convenio_id": datos["convenio_nivel"].split("|", 1)[0],
                 "nivel": datos["convenio_nivel"].split("|", 1)[-1]}
    id_c = (datos.get("convenio_id") or "").strip() or None
    if id_c:
        v["convenio"] = nt.convenio(con, id_c)["nombre"]
    v["convenio_id"] = id_c
    v["nivel"] = (datos.get("nivel") or "").strip() or None
    v["por_dias"] = 1 if datos.get("por_dias") else 0
    v["prorrata_pagas"] = 1 if datos.get("prorrata_pagas") else 0
    v["temporal"] = 1 if datos.get("temporal") else 0
    complemento = (datos.get("complemento_mes") or "").strip()
    v["complemento_mes_cent"] = a_centimos(complemento) if complemento else None
    # Categoría: la elegida en el desplegable o, con «Otra…», la escrita a mano.
    if "categoria_lista" in datos:
        lista = (datos.get("categoria_lista") or "").strip()
        categoria = datos.get("categoria_otra") if lista == OTRA_CATEGORIA else lista
    else:
        categoria = datos.get("categoria")
    v["categoria"] = (categoria or "").strip() or None
    # Con convenio y nivel, lo que se deja vacío lo pone el nivel (categoría y grupo) y el salario pactado no puede
    # quedar por debajo de lo que paga el convenio con esa jornada.
    propuesta = propuesta_convenio(con, id_c, v["nivel"], v["jornada_horas_semana"], bool(v["por_dias"])) \
        if id_c and v["nivel"] else None
    if propuesta:
        if not v["categoria"] and propuesta["categorias"]:
            v["categoria"] = propuesta["categorias"][0]
        if v["grupo_cotizacion"] is None:
            v["grupo_cotizacion"] = propuesta["grupo"]
        if v["salario_anual_cent"] is not None and v["salario_anual_cent"] < propuesta["anual_cent"]:
            from .documentos import euros

            raise DatoInvalido(f"El salario pactado no puede ser menor que el del convenio con esta jornada "
                               f"({euros(propuesta['anual'])} al año, tabla de {propuesta['anio']}). Déjalo vacío "
                               "para pagar el del convenio.", campo="salario_anual")
    v["practicas_remuneradas"] = 1 if datos.get("practicas_remuneradas") else 0
    v["notas"] = (datos.get("notas") or "").strip() or None
    # registro de jornada: los empleados fichan (de partida); los becarios, solo si se marca
    ficha = bool(datos.get("ficha_jornada")) if "_ficha_en_formulario" in datos else clase == "empleado"
    from . import jornada

    with transaccion(con):
        if id_e:
            obtener(con, id_e)
            con.execute(f"UPDATE empleados SET persona_id = ?, {', '.join(k + ' = ?' for k in v)}, modificado = ?"
                        " WHERE id = ?", (persona_id, *v.values(), ahora(), id_e))
        else:
            id_e = nuevo_id()
            con.execute(f"INSERT INTO empleados (id, persona_id, {', '.join(v)}, creado, modificado)"
                        f" VALUES (?, ?, {', '.join('?' for _ in v)}, ?, ?)",
                        (id_e, persona_id, *v.values(), ahora(), ahora()))
        jornada.marcar(con, persona_id, ficha, v["fecha_baja"])
    return id_e


OTRA_CATEGORIA = "_otra"            # en el desplegable de la categoría: «Otra…» (se escribe a mano)


def propuesta_convenio(con, id_c: str | None, nivel: str | None, horas=None, por_dias: bool = False,
                       anio: int | None = None) -> dict | None:
    """Lo que el convenio propone para ese nivel este año (o con la tabla más cercana): salario anual con la jornada,
    grupo de cotización y categorías. None sin convenio, sin nivel o si ese nivel no está en la tabla."""
    from . import nominas_calculo as nc
    from . import nominas_tablas as nt

    if not id_c or not nivel:
        return None
    anio = anio or date.today().year
    tabla = nt.anio_de_tabla(con, id_c, anio)
    if tabla is None:
        return None
    try:
        p = nc.salario_convenio(con, id_c, nivel, tabla, horas, por_dias)
    except DatoInvalido:
        return None
    p["otro_anio"] = tabla != anio
    return p


def guardar_contrato(con, id_e: str, carpeta: Path | str, nombre: str, contenido: bytes) -> str:
    """El contrato o el convenio de prácticas, en la carpeta de personal (fuera de las de expedientes)."""
    from .rutas import dentro_de

    e = obtener(con, id_e)
    extension = Path(nombre or "").suffix.lower()
    if extension not in (".pdf", ".docx", ".doc", ".jpg", ".jpeg", ".png"):
        raise DatoInvalido("El contrato va en PDF, Word o imagen.", campo="contrato")
    relativa = f"{e['id']}/contrato{extension}"
    destino = dentro_de(Path(carpeta), relativa)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(contenido)
    with transaccion(con):
        con.execute("UPDATE empleados SET contrato_archivo = ?, modificado = ? WHERE id = ?", (relativa, ahora(), id_e))
    return relativa


# --- Datos para la retención (modelo 145) ----------------------------------------------------------------------------

DISCAPACIDADES = {0: "Sin discapacidad (o menos del 33 %)", 1: "Del 33 % al 65 %",
                  2: "Del 33 % al 65 %, con ayuda de terceros o movilidad reducida", 3: "Del 65 % o más"}


def guardar_145(con, id_e: str, datos: dict) -> None:
    """Lo que el trabajador comunica en el modelo 145 (situación, descendientes, ascendientes, discapacidad…), con la
    fecha de la comunicación. Formulario con filas: desc_anio_1, desc_adopcion_1, desc_mitad_1, desc_disc_1…"""
    e = obtener(con, id_e)
    fecha = _fecha(datos.get("fecha_145"), "fecha_145")
    anio_hoy = date.today().year + 1

    def anio(texto, campo, obligatorio=False):
        t = (texto or "").strip()
        if not t:
            if obligatorio:
                raise DatoInvalido("Escribe el año.", campo=campo)
            return None
        if not (t.isdigit() and 1900 < int(t) <= anio_hoy):
            raise DatoInvalido("Año no válido.", campo=campo)
        return int(t)

    def disc(texto, campo):
        try:
            d = int(texto or 0)
        except ValueError as exc:
            raise DatoInvalido("Discapacidad no válida.", campo=campo) from exc
        if d not in DISCAPACIDADES:
            raise DatoInvalido("Discapacidad no válida.", campo=campo)
        return d

    des, asc = [], []
    for i in range(1, 7):
        a = anio(datos.get(f"desc_anio_{i}"), f"desc_anio_{i}")
        if a:
            des.append({"anio": a, "adopcion": anio(datos.get(f"desc_adopcion_{i}"), f"desc_adopcion_{i}"),
                        "entero": not datos.get(f"desc_mitad_{i}"),
                        "discapacidad": disc(datos.get(f"desc_disc_{i}"), f"desc_disc_{i}")})
    for i in range(1, 5):
        a = anio(datos.get(f"asc_anio_{i}"), f"asc_anio_{i}")
        if a:
            try:
                conv = int(datos.get(f"asc_conv_{i}") or 1)
            except ValueError as exc:
                raise DatoInvalido("Convivencia: número de descendientes con los que convive.",
                                   campo=f"asc_conv_{i}") from exc
            asc.append({"anio": a, "convivencia": max(conv, 1),
                        "discapacidad": disc(datos.get(f"asc_disc_{i}"), f"asc_disc_{i}")})
    from .contabilidad import a_centimos

    importes = {}
    for k in ("pension_compensatoria", "anualidades"):
        t = (datos.get(k) or "").strip()
        importes[k] = format(D(a_centimos(t)) / 100, ".2f") if t else "0"
    nif_conyuge = (datos.get("nif_conyuge") or "").strip().upper()
    if e["situacion_familiar"] == 2 and not nif_conyuge:
        raise DatoInvalido("Con la situación 2 hace falta el NIF del cónyuge.", campo="nif_conyuge")
    d145 = {"discapacidad": disc(datos.get("discapacidad"), "discapacidad"), "movilidad": bool(datos.get("movilidad")),
            "vivienda": bool(datos.get("vivienda")), "nif_conyuge": nif_conyuge or None, **importes,
            "descendientes": des, "ascendientes": asc}
    with transaccion(con):
        con.execute("UPDATE empleados SET datos_145 = ?, fecha_145 = ?, modificado = ? WHERE id = ?",
                    (json.dumps(d145, ensure_ascii=False), fecha, ahora(), id_e))


# --- Becarios ---------------------------------------------------------------------------------------------------------

def guardar_dias(con, id_e: str, mes: str, dias) -> None:
    """Días de prácticas del becario en ese mes (cotizan a la Seguridad Social desde el 1/1/2024)."""
    e = obtener(con, id_e)
    if e["clase"] != "becario":
        raise DatoInvalido("Los días de prácticas son de los becarios.")
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", mes or ""):
        raise DatoInvalido("Mes no válido (AAAA-MM).", campo="mes")
    texto = str(dias if dias is not None else "").strip()
    with transaccion(con):
        if not texto:
            con.execute("DELETE FROM practicas_dias WHERE id = ?", (f"{id_e}:{mes}",))
            return
        if not texto.isdigit() or int(texto) > 31:
            raise DatoInvalido("Días: de 0 a 31.", campo="dias")
        con.execute("INSERT INTO practicas_dias (id, empleado_id, mes, dias, modificado) VALUES (?,?,?,?,?)"
                    " ON CONFLICT (id) DO UPDATE SET dias = excluded.dias, modificado = excluded.modificado",
                    (f"{id_e}:{mes}", id_e, mes, int(texto), ahora()))


def dias_del_mes(con, mes: str) -> list[dict]:
    """Lista para la gestoría (o para SILTRA): becarios de alta en el mes y sus días de prácticas."""
    salida = []
    for e in empleados(con):
        if e["clase"] != "becario" or e["fecha_alta"][:7] > mes or (e["fecha_baja"] and e["fecha_baja"][:7] < mes):
            continue
        fila = con.execute("SELECT dias FROM practicas_dias WHERE id = ?", (f"{e['id']}:{mes}",)).fetchone()
        salida.append({"empleado": e, "dias": fila["dias"] if fila else None})
    return salida


# --- Nóminas y coste real ---------------------------------------------------------------------------------------------

def nominas(con, id_e: str, anio: int | None = None) -> list[dict]:
    sql = "SELECT * FROM operaciones WHERE tipo = 'nomina' AND estado = 'activa' AND json_extract(datos, '$.empleado') = ?"
    params: list = [id_e]
    if anio:
        sql += " AND substr(json_extract(datos, '$.mes'), 1, 4) = ?"
        params.append(str(anio))
    return [{**dict(o), **json.loads(o["datos"])} for o in con.execute(sql + " ORDER BY json_extract(datos, '$.mes')",
                                                                        params)]


def coste_real(con, id_e: str, anio: int) -> dict | None:
    """Lo que ha costado la persona en el año según sus nóminas (bruto + Seguridad Social de la empresa), y
    llevado al año entero si solo hay algunos meses."""
    lista = nominas(con, id_e, anio)
    if not lista:
        return None
    total = sum(int(n["bruto_cent"]) + int(n.get("ss_empresa_cent") or 0) for n in lista)
    meses = len({n["mes"] for n in lista})
    anual = int((D(total) * 12 / meses).quantize(D(1), rounding=ROUND_HALF_UP))
    return {"meses": meses, "total": total, "anual": anual}


def aplicar_coste_real(con, id_e: str, anio: int) -> int:
    """Pone en la calculadora (coste hora de P3) el coste anual de sus nóminas reales para ese año. Como la pantalla
    de costes: si ese año aún hereda del anterior, antes se copia entero (si no, las demás personas se quedarían sin
    coste ese año)."""
    from . import coste_hora

    e = obtener(con, id_e)
    c = coste_real(con, id_e, anio)
    if c is None:
        raise DatoInvalido(f"{e['nombre']} no tiene nóminas apuntadas en {anio}.")
    fila = con.execute("SELECT jornada_h, pct_facturable FROM personas_coste WHERE persona_id = ? AND anio <= ?"
                       " ORDER BY anio DESC LIMIT 1", (e["persona_id"], anio)).fetchone()
    if fila:
        jornada, pct = str(fila["jornada_h"]), str(D(str(fila["pct_facturable"])) * 100)
    else:
        horas = e["jornada_horas_semana"] or con.execute("SELECT horas_semana FROM personas_equipo WHERE id = ?",
                                                         (e["persona_id"],)).fetchone()[0]
        jornada, pct = str(D(str(horas)) * SEMANAS_LABORABLES), FACTURABLE_PARTIDA
    coste_hora.guardar_coste_persona(con, e["persona_id"], anio, f"{D(c['anual']) / 100:.2f}".replace(".", ","), jornada, pct)
    return c["anual"]
