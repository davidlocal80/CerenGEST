"""Personal (P13): fichas de empleados y becarios, días de prácticas, coste real desde las nóminas y registro de
jornada. Solo lo ven los socios (módulo «personal»), y sus datos van en un compartimento propio que nunca llega a la
copia de un usuario limitado.

- La ficha cuelga de una persona del estudio (`personas_equipo`, P3): las vacaciones y ausencias son las de P3.
- Registro de jornada (obligatorio para los empleados, no para los socios): cada fichaje es una fila que no se
  modifica ni se borra (lo impiden disparadores de la base). Salir o corregir crea una fila nueva que sustituye a la
  anterior (`sustituye_a`), así queda el rastro; lo vigente es lo que nadie sustituye.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from .bd import ahora, nuevo_id, transaccion, usuario_actual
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
    grupo = (datos.get("grupo_cotizacion") or "").strip()
    if grupo and not (grupo.isdigit() and 1 <= int(grupo) <= 11):
        raise DatoInvalido("El grupo de cotización va del 1 al 11.", campo="grupo_cotizacion")
    v["grupo_cotizacion"] = int(grupo) if grupo else None
    jornada = (datos.get("jornada_horas_semana") or "").strip().replace(",", ".")
    try:
        v["jornada_horas_semana"] = float(D(jornada)) if jornada else None
    except Exception as exc:
        raise DatoInvalido("Horas de jornada a la semana: un número.", campo="jornada_horas_semana") from exc
    salario = (datos.get("salario_anual") or "").strip()
    v["salario_anual_cent"] = a_centimos(salario) if salario else None
    v["nombre_fiscal"] = (datos.get("nombre_fiscal") or "").strip() or None
    v["convenio"] = (datos.get("convenio") or "").strip() or CONVENIO
    v["categoria"] = (datos.get("categoria") or "").strip() or None
    v["practicas_remuneradas"] = 1 if datos.get("practicas_remuneradas") else 0
    v["notas"] = (datos.get("notas") or "").strip() or None
    with transaccion(con):
        if id_e:
            obtener(con, id_e)
            con.execute(f"UPDATE empleados SET persona_id = ?, {', '.join(k + ' = ?' for k in v)}, modificado = ?"
                        " WHERE id = ?", (persona_id, *v.values(), ahora(), id_e))
            return id_e
        id_e = nuevo_id()
        con.execute(f"INSERT INTO empleados (id, persona_id, {', '.join(v)}, creado, modificado)"
                    f" VALUES (?, ?, {', '.join('?' for _ in v)}, ?, ?)", (id_e, persona_id, *v.values(), ahora(), ahora()))
    return id_e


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
    """Pone en la calculadora (coste hora de P3) el coste anual de sus nóminas reales para ese año."""
    from . import personas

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
    personas.guardar_coste(con, e["persona_id"], anio, f"{D(c['anual']) / 100:.2f}".replace(".", ","), jornada, pct)
    return c["anual"]


# --- Registro de jornada ----------------------------------------------------------------------------------------------

def _hora(texto, campo: str, obligatoria: bool = True) -> str | None:
    t = (texto or "").strip()
    if not t:
        if obligatoria:
            raise DatoInvalido("Escribe la hora.", campo=campo)
        return None
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t):
        raise DatoInvalido("Hora no válida (HH:MM).", campo=campo)
    return t


def empleado_de_usuario(con, usuario: str | None):
    """La ficha de personal (empleado o becario de alta, no socio) del usuario que está dentro, o None."""
    if not usuario:
        return None
    from . import usuarios as us

    if us.es_socio(con, usuario):
        return None
    return con.execute(
        """SELECT e.*, p.nombre FROM empleados e JOIN personas_equipo p ON p.id = e.persona_id
           WHERE p.usuario_id = ? AND e.fecha_alta <= date('now') AND (e.fecha_baja IS NULL OR e.fecha_baja >= date('now'))""",
        (usuario,)).fetchone()


def vigentes(con, id_e: str | None = None, desde: str | None = None, hasta: str | None = None) -> list:
    """Fichajes vigentes (los que ninguna corrección sustituye)."""
    sql = """SELECT j.*, p.nombre FROM jornadas j JOIN empleados e ON e.id = j.empleado_id
             JOIN personas_equipo p ON p.id = e.persona_id
             WHERE NOT EXISTS (SELECT 1 FROM jornadas x WHERE x.sustituye_a = j.id)"""
    params: list = []
    for cond, valor in (("j.empleado_id = ?", id_e), ("j.fecha >= ?", desde), ("j.fecha <= ?", hasta)):
        if valor:
            sql += " AND " + cond
            params.append(valor)
    return con.execute(sql + " ORDER BY j.fecha, j.entrada", params).fetchall()


def abierta(con, id_e: str, hoy: str):
    return next((j for j in vigentes(con, id_e, hoy, hoy) if not j["salida"]), None)


def _insertar(con, id_e, fecha, entrada, salida, pausa, nota, sustituye_a=None, motivo=None) -> str:
    id_j = nuevo_id()
    with transaccion(con):
        con.execute("INSERT INTO jornadas (id, empleado_id, fecha, entrada, salida, pausa_min, nota, sustituye_a, motivo,"
                    " usuario_id, creado) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (id_j, id_e, fecha, entrada, salida, pausa, nota, sustituye_a, motivo, usuario_actual.get(), ahora()))
    return id_j


def fichar(con, id_e: str, momento: datetime | None = None) -> tuple[str, str]:
    """«Entrar» o «Salir» según haya o no una entrada abierta hoy. Devuelve (qué, id de la fila)."""
    momento = momento or datetime.now()
    obtener(con, id_e)
    hoy, hora = momento.date().isoformat(), momento.strftime("%H:%M")
    j = abierta(con, id_e, hoy)
    if j is None:
        return "entrada", _insertar(con, id_e, hoy, hora, None, 0, None)
    if hora < j["entrada"]:
        raise DatoInvalido("La salida no puede ser anterior a la entrada.")
    return "salida", _insertar(con, id_e, hoy, j["entrada"], hora, j["pausa_min"], j["nota"], j["id"], "salida")


def corregir(con, id_j: str, entrada: str, salida: str | None, pausa_min, motivo: str) -> str:
    """Corrige un fichaje: fila nueva que sustituye a la anterior, con el motivo (la anterior queda en el historial)."""
    j = con.execute("SELECT * FROM jornadas WHERE id = ?", (id_j,)).fetchone()
    if j is None:
        raise DatoInvalido("Ese fichaje no existe.")
    if con.execute("SELECT 1 FROM jornadas WHERE sustituye_a = ?", (id_j,)).fetchone():
        raise DatoInvalido("Ese fichaje ya está corregido: corrige el vigente.")
    motivo = (motivo or "").strip()
    if not motivo:
        raise DatoInvalido("Escribe por qué se corrige.", campo="motivo")
    e, s = _hora(entrada, "entrada"), _hora(salida, "salida", False)
    if s and s < e:
        raise DatoInvalido("La salida no puede ser anterior a la entrada.", campo="salida")
    pausa = str(pausa_min or "0").strip()
    if not pausa.isdigit():
        raise DatoInvalido("La pausa va en minutos.", campo="pausa_min")
    return _insertar(con, j["empleado_id"], j["fecha"], e, s, int(pausa), j["nota"], id_j, motivo)


def anadir(con, id_e: str, fecha: str, entrada: str, salida: str | None, pausa_min, motivo: str) -> str:
    """Un fichaje olvidado, añadido después (con su motivo)."""
    obtener(con, id_e)
    motivo = (motivo or "").strip()
    if not motivo:
        raise DatoInvalido("Escribe por qué se añade después.", campo="motivo")
    e, s = _hora(entrada, "entrada"), _hora(salida, "salida", False)
    if s and s < e:
        raise DatoInvalido("La salida no puede ser anterior a la entrada.", campo="salida")
    pausa = str(pausa_min or "0").strip()
    return _insertar(con, id_e, _fecha(fecha, "fecha"), e, s, int(pausa) if pausa.isdigit() else 0, None, None, motivo)


def historial(con, id_j: str) -> list:
    """La cadena de versiones de un fichaje, de la más antigua a la vigente."""
    cadena = []
    j = con.execute("SELECT * FROM jornadas WHERE id = ?", (id_j,)).fetchone()
    while j is not None:
        cadena.insert(0, j)
        j = con.execute("SELECT * FROM jornadas WHERE id = ?", (j["sustituye_a"],)).fetchone() if j["sustituye_a"] else None
    return cadena


def minutos(j) -> int:
    if not j["salida"]:
        return 0
    h1, m1 = map(int, j["entrada"].split(":"))
    h2, m2 = map(int, j["salida"].split(":"))
    return max((h2 * 60 + m2) - (h1 * 60 + m1) - (j["pausa_min"] or 0), 0)


def informe_mes(con, id_e: str, mes: str) -> dict:
    """Registro de jornada de un mes: días, horas y comparación con las horas apuntadas a expedientes."""
    e = obtener(con, id_e)
    desde, hasta = f"{mes}-01", f"{mes}-31"
    filas = [{**dict(j), "minutos": minutos(j), "corregido": bool(j["sustituye_a"])} for j in vigentes(con, id_e, desde, hasta)]
    total = sum(f["minutos"] for f in filas)
    partes = con.execute("SELECT COALESCE(SUM(horas), 0) FROM partes_horas WHERE persona_id = ? AND fecha BETWEEN ? AND ?",
                         (e["persona_id"], desde, hasta)).fetchone()[0]
    partes_min = int(D(str(partes)) * 60)
    return {"empleado": e, "mes": mes, "filas": filas, "minutos": total, "partes_min": partes_min,
            "aviso": partes_min > total, "sin_salida": [f for f in filas if not f["salida"]]}


def _hm(minutos_: int) -> str:
    return f"{minutos_ // 60}:{minutos_ % 60:02d}"


def exportar_mes(con, id_e: str, mes: str, carpeta: Path | str) -> tuple[Path, Path]:
    """Informe mensual para firmar (Word, del que se saca el PDF con Word) y en Excel."""
    from docx import Document
    from openpyxl import Workbook

    from .excel import anadir_fila

    r = informe_mes(con, id_e, mes)
    e = r["empleado"]
    meta = dict(con.execute("SELECT clave, valor FROM metadatos").fetchall())
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    base = carpeta / f"registro_jornada_{re.sub(r'[^A-Za-z0-9]+', '_', e['nombre'])}_{mes}"
    doc = Document()
    doc.add_heading(f"Registro de jornada · {mes[5:]}/{mes[:4]}", level=1)
    doc.add_paragraph(f"Empresa: {meta.get('nombre', '')} · NIF {meta.get('nif', '')}")
    doc.add_paragraph(f"Persona: {e['nombre_fiscal'] or e['nombre']} · NIF {e['nif'] or ''} · NSS {e['nss'] or ''}")
    tabla = doc.add_table(rows=1, cols=5)
    for celda, texto in zip(tabla.rows[0].cells, ("Día", "Entrada", "Salida", "Pausa (min)", "Horas")):
        celda.text = texto
    for f in r["filas"]:
        fila = tabla.add_row().cells
        for celda, texto in zip(fila, (f["fecha"][8:], f["entrada"], f["salida"] or "—", str(f["pausa_min"]),
                                       _hm(f["minutos"]) + (" (corregido)" if f["corregido"] else ""))):
            celda.text = texto
    doc.add_paragraph(f"Total del mes: {_hm(r['minutos'])} horas.")
    doc.add_paragraph("\nFirma de la empresa:                                Firma de la persona trabajadora:")
    docx = base.with_suffix(".docx")
    doc.save(docx)
    libro = Workbook()
    h = libro.active
    h.title = "Jornada"
    anadir_fila(h, ["Fecha", "Entrada", "Salida", "Pausa (min)", "Minutos", "Corregido", "Motivo"])
    for f in r["filas"]:
        anadir_fila(h, [f["fecha"], f["entrada"], f["salida"] or "", f["pausa_min"], f["minutos"],
                        "sí" if f["corregido"] else "", f["motivo"] or ""])
    xlsx = base.with_suffix(".xlsx")
    libro.save(xlsx)
    return docx, xlsx
