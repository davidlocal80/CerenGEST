"""Tablas para calcular nóminas (P13B): parámetros por año (cotización e IRPF), convenios y sus niveles.

Nada va fijo en el código: CerenGEST trae las tablas recogidas de los boletines (`referencias/nominas_tablas.json`,
cada dato con su fuente y su estado) y se cargan en la base; allí se revisan y se cambian. Estados:

- vigente: leído en el boletín oficial;
- revisar: de una fuente secundaria o deducido de una regla del convenio, hay que comprobarlo;
- pendiente: no publicado o no encontrado. No se inventa: el cálculo se para y pide escribirlo.

El año 0 de los parámetros guarda los datos fijos del estudio para la Seguridad Social (cuenta de cotización y
número de autorizado RED).
"""

from __future__ import annotations

import json
import re
from decimal import Decimal, InvalidOperation
from importlib import resources

from .bd import ahora, transaccion
from .terceros import DatoInvalido

D = Decimal
ESTADOS = {"vigente": "Vigente", "revisar": "A revisar", "pendiente": "Pendiente"}
FIJOS = {"ccc": "Código de cuenta de cotización (11 cifras)", "autorizacion_red": "Número de autorizado RED"}
COLUMNAS = ("base_mes_cent", "base_dia_cent", "plus_anual_cent", "paga_extra_cent", "vacaciones_cent",
            "plus_mes_cent", "plus_dia_cent")
ETIQUETAS_COLUMNAS = {"base_mes_cent": "Salario base al mes", "base_dia_cent": "Salario base al día",
                      "plus_anual_cent": "Plus de convenio al año", "paga_extra_cent": "Cada paga extra",
                      "vacaciones_cent": "Vacaciones", "plus_mes_cent": "Pluses al mes",
                      "plus_dia_cent": "Pluses por día trabajado"}

# Grupos de cotización del Régimen General (lista cerrada; la ficha los ofrece en un desplegable).
GRUPOS_COTIZACION = {
    1: "Ingenieros y licenciados; alta dirección", 2: "Ingenieros técnicos, peritos y ayudantes titulados",
    3: "Jefes administrativos y de taller", 4: "Ayudantes no titulados", 5: "Oficiales administrativos",
    6: "Subalternos", 7: "Auxiliares administrativos", 8: "Oficiales de primera y segunda",
    9: "Oficiales de tercera y especialistas", 10: "Peones", 11: "Trabajadores menores de dieciocho años"}

# Grupo de cotización que CerenGEST propone para cada nivel de los convenios que trae (M77). Es una propuesta deducida
# de la categoría de cada nivel, no un dato del boletín: se revisa en «Tablas de nóminas». Los niveles de Valladolid
# (oficinas) solo traen un número y no se proponen.
_ROMANOS_CONSTRUCCION = {"II": 1, "III": 2, "IV": 3, "V": 3, "VI": 5, "VII": 8, "VIII": 8, "IX": 8, "X": 9, "XI": 9,
                         "XII": 10}
GRUPOS_PROPUESTOS = {
    "ingenieria": {"1": 1, "2": 2, "3": 3, "4": 3, "5": 5, "6": 5, "7": 7, "8": 7},
    "oficinas_sa": {"TGS": 1, "TGM": 2, "JP": 3, "JS": 3, "OP": 5, "OS": 5, "ADM": 5, "AUX": 7, "ANA": 2, "PRO": 3,
                    "OPE": 5, "OFI": 8, "VIG": 6},
    "construccion_sa": _ROMANOS_CONSTRUCCION, "construccion_va": _ROMANOS_CONSTRUCCION,
}


def _con_columnas_m77(con) -> bool:
    return any(f[1] == "grupo_cotizacion" for f in con.execute("PRAGMA table_info(convenio_tablas)"))


def proponer_grupos(con) -> int:
    """Pone el grupo propuesto en los niveles que aún no tienen ninguno. Devuelve cuántos ha puesto."""
    n = 0
    with transaccion(con):
        for id_c, grupos in GRUPOS_PROPUESTOS.items():
            for nivel_, grupo in grupos.items():
                n += con.execute("UPDATE convenio_tablas SET grupo_cotizacion = ? WHERE convenio_id = ? AND nivel = ?"
                                 " AND grupo_cotizacion IS NULL", (grupo, id_c, nivel_)).rowcount
    return n


def categorias_de(fila) -> list[str]:
    """Categorías profesionales de un nivel: las escritas en «categorías» (separadas por «;») o, si no hay, las que
    se leen en su descripción («Nivel 1 · Ingeniero, arquitecto…» → Ingeniero, Arquitecto…). Un nivel que solo dice
    «Nivel 0» no tiene ninguna."""
    escritas = (fila["categorias"] if "categorias" in fila.keys() else None) or ""
    if escritas.strip():
        partes = escritas.split(";")
    else:
        texto = (fila["descripcion"] or "").strip()
        if " · " in texto:
            texto = texto.split(" · ", 1)[1]
        elif texto.lower().startswith("nivel"):
            return []
        # Fuera los paréntesis con importes o con «mensual»/«diario»; los demás se quedan (dicen qué categoría es).
        texto = re.sub(r"\s*\([^)]*(€|mensual|diario)[^)]*\)", "", texto)
        partes = re.split(r"[;,]", texto)
    salida = []
    for p in partes:
        p = " ".join(p.split())
        if p and p[0].upper() + p[1:] not in salida:
            salida.append(p[0].upper() + p[1:])
    return salida


def _referencia() -> dict:
    return json.loads(resources.files("cerengest").joinpath("referencias/nominas_tablas.json").read_text("utf-8"))


def _cent(texto) -> int | None:
    if texto in (None, ""):
        return None
    return int((D(str(texto)) * 100).to_integral_value())


def cargar_referencia(con) -> int:
    """Carga lo que trae CerenGEST sin pisar nada que ya esté en la base (lo cambiado a mano se respeta).
    Devuelve cuántas filas ha añadido."""
    ref = _referencia()
    nuevas = 0
    t = ahora()
    with transaccion(con):
        for anio, claves in ref["parametros"].items():
            for clave, valor in claves.items():
                if clave.startswith("_"):
                    continue
                cur = con.execute("INSERT INTO nomina_parametros (id, anio, clave, valor, fuente, estado, modificado)"
                                  " VALUES (?, ?, ?, ?, ?, 'vigente', ?) ON CONFLICT (id) DO NOTHING",
                                  (f"{anio}:{clave}", int(anio), clave, valor[0], valor[1], t))
                nuevas += cur.rowcount
        for c in ref["convenios"]:
            cur = con.execute(
                """INSERT INTO convenios (id, nombre, codigo, ambito, pagas_extra, meses_pagas, devengo_pagas,
                   horas_semana, jornada_anual, plus_convenio_pct, estado, fuente, notas, modificado)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT (id) DO NOTHING""",
                (c["id"], c["nombre"], c["codigo"] or None, c["ambito"], c["pagas_extra"], c["meses_pagas"],
                 c["devengo_pagas"], c["horas_semana"], c["jornada_anual"], c["plus_convenio_pct"], c["estado"],
                 c["fuente"], c["notas"], t))
            nuevas += cur.rowcount
            for anio, tabla in c["tablas"].items():
                filas = tabla.get("niveles") or c["tablas"][tabla["copia_de"]]["niveles"]
                for orden, fila in enumerate(filas):
                    fila = list(fila) + [None] * (9 - len(fila))
                    cur = con.execute(
                        f"""INSERT INTO convenio_tablas (id, convenio_id, anio, nivel, descripcion, orden,
                            {', '.join(COLUMNAS)}, fuente, estado, modificado)
                            VALUES (?,?,?,?,?,?,{','.join('?' for _ in COLUMNAS)},?,?,?) ON CONFLICT (id) DO NOTHING""",
                        (f"{c['id']}:{anio}:{fila[0]}", c["id"], int(anio), fila[0], fila[1], orden,
                         *(_cent(v) for v in fila[2:9]), tabla["fuente"], tabla["estado"], t))
                    nuevas += cur.rowcount
    if _con_columnas_m77(con):          # antes de M77 (al crear una entidad) lo pone la propia migración
        proponer_grupos(con)
    from .nominas_precios import cargar_referencia as cargar_precios

    return nuevas + cargar_precios(con)      # P26 (antes de M79, nada: los carga la migración)


# --- Parámetros -------------------------------------------------------------------------------------------------------

def parametros(con, anio: int) -> list:
    return con.execute("SELECT * FROM nomina_parametros WHERE anio = ? ORDER BY clave", (anio,)).fetchall()


def anios(con) -> list[int]:
    return [r[0] for r in con.execute("SELECT DISTINCT anio FROM nomina_parametros WHERE anio > 0 UNION"
                                      " SELECT DISTINCT anio FROM convenio_tablas ORDER BY 1 DESC")]


def valor(con, anio: int, clave: str) -> str:
    """El valor de un parámetro del año. Si no está o está pendiente, para el cálculo con un aviso claro."""
    fila = con.execute("SELECT valor, estado FROM nomina_parametros WHERE id = ?", (f"{anio}:{clave}",)).fetchone()
    if fila is None or fila["estado"] == "pendiente" or not (fila["valor"] or "").strip():
        raise DatoInvalido(f"Falta el dato «{clave}» de {anio} en las tablas de nóminas (Personal → Tablas de "
                           "nóminas). CerenGEST no lo inventa: escríbelo desde el boletín oficial.")
    return fila["valor"].strip()


def numero(con, anio: int, clave: str) -> Decimal:
    texto = valor(con, anio, clave)
    try:
        return D(texto.replace(",", "."))
    except InvalidOperation as exc:
        raise DatoInvalido(f"El dato «{clave}» de {anio} no es un número: {texto}.") from exc


def fijo(con, clave: str) -> str:
    fila = con.execute("SELECT valor FROM nomina_parametros WHERE id = ?", (f"0:{clave}",)).fetchone()
    return (fila["valor"] if fila else "").strip()


def guardar_parametro(con, anio: int, clave: str, valor_: str, fuente: str | None, estado: str) -> None:
    clave = (clave or "").strip()
    if not re.fullmatch(r"[a-z0-9_]+", clave):
        raise DatoInvalido("La clave va en minúsculas, sin espacios.", campo="clave")
    if estado not in ESTADOS:
        raise DatoInvalido("Estado no válido.", campo="estado")
    if anio == 0 and clave not in FIJOS:
        raise DatoInvalido("Dato fijo no válido.", campo="clave")
    if anio == 0 and clave == "ccc":
        valor_ = re.sub(r"\D", "", valor_ or "")
        if valor_ and len(valor_) != 11:
            raise DatoInvalido("El código de cuenta de cotización tiene 11 cifras (provincia, número y control).",
                               campo="valor")
    with transaccion(con):
        con.execute("INSERT INTO nomina_parametros (id, anio, clave, valor, fuente, estado, modificado)"
                    " VALUES (?,?,?,?,?,?,?) ON CONFLICT (id) DO UPDATE SET valor = excluded.valor,"
                    " fuente = excluded.fuente, estado = excluded.estado, modificado = excluded.modificado",
                    (f"{anio}:{clave}", anio, clave, (valor_ or "").strip(), (fuente or "").strip() or None, estado,
                     ahora()))


def copiar_parametros(con, de: int, a: int) -> int:
    """Copia los parámetros de un año al siguiente, marcados «revisar», para cambiar solo lo que cambie."""
    if a <= de:
        raise DatoInvalido("Se copia de un año a otro posterior.")
    n = 0
    with transaccion(con):
        for p in parametros(con, de):
            cur = con.execute("INSERT INTO nomina_parametros (id, anio, clave, valor, fuente, estado, modificado)"
                              " VALUES (?,?,?,?,?, 'revisar', ?) ON CONFLICT (id) DO NOTHING",
                              (f"{a}:{p['clave']}", a, p["clave"], p["valor"], f"Copiado de {de}: {p['fuente'] or ''}",
                               ahora()))
            n += cur.rowcount
    return n


# --- Convenios --------------------------------------------------------------------------------------------------------

def convenios(con) -> list:
    return con.execute("SELECT * FROM convenios ORDER BY nombre").fetchall()


def convenio(con, id_c: str):
    c = con.execute("SELECT * FROM convenios WHERE id = ?", (id_c or "",)).fetchone()
    if c is None:
        raise DatoInvalido("Elige el convenio.", campo="convenio_id")
    return c


def niveles(con, id_c: str, anio: int) -> list:
    return con.execute("SELECT * FROM convenio_tablas WHERE convenio_id = ? AND anio = ? ORDER BY orden, nivel",
                       (id_c, anio)).fetchall()


def anio_de_tabla(con, id_c: str, anio: int) -> int | None:
    """La tabla que se enseña en la ficha para el año `anio`: la de ese año si la hay; si no, la más reciente
    anterior; si no, la más antigua posterior. None si el convenio no tiene ninguna."""
    anios = anios_convenio(con, id_c)
    if not anios:
        return None
    anteriores = [a for a in anios if a <= anio]
    return max(anteriores) if anteriores else min(anios)


def anios_convenio(con, id_c: str) -> list[int]:
    return [r[0] for r in con.execute("SELECT DISTINCT anio FROM convenio_tablas WHERE convenio_id = ? ORDER BY 1 DESC",
                                      (id_c,))]


def nivel(con, id_c: str, anio: int, nivel_: str):
    """El nivel del convenio para ese año. Si el año no tiene tabla, se para (no se usa la de otro año sin
    decirlo: para eso está «copiar el año»)."""
    fila = con.execute("SELECT * FROM convenio_tablas WHERE id = ?", (f"{id_c}:{anio}:{nivel_}",)).fetchone()
    if fila is None or fila["estado"] == "pendiente":
        c = convenio(con, id_c)
        raise DatoInvalido(f"No hay tabla de {anio} del nivel «{nivel_}» en el {c['nombre']}. Cópiala del año "
                           "anterior o escríbela desde el boletín (Personal → Tablas de nóminas).")
    return fila


def guardar_nivel(con, id_c: str, anio: int, datos: dict) -> None:
    from .contabilidad import a_centimos

    convenio(con, id_c)
    nivel_ = (datos.get("nivel") or "").strip()
    if not nivel_:
        raise DatoInvalido("Escribe el nivel.", campo="nivel")
    estado = datos.get("estado") or "vigente"
    if estado not in ESTADOS:
        raise DatoInvalido("Estado no válido.", campo="estado")
    importes = {}
    for col in COLUMNAS:
        texto = (datos.get(col) or "").strip()
        importes[col] = a_centimos(texto) if texto else None
    if not (importes["base_mes_cent"] or importes["base_dia_cent"]):
        raise DatoInvalido("Escribe el salario base (al mes o al día).", campo="base_mes_cent")
    id_n = f"{id_c}:{anio}:{nivel_}"
    previo = con.execute("SELECT orden, grupo_cotizacion, categorias FROM convenio_tablas WHERE id = ?",
                         (id_n,)).fetchone()
    if previo is None:
        orden = con.execute("SELECT COALESCE(MAX(orden), -1) + 1 FROM convenio_tablas WHERE convenio_id = ? AND anio = ?",
                            (id_c, anio)).fetchone()[0]
    else:
        orden = previo["orden"]
    # Grupo y categorías (M77): si el formulario no los trae, se quedan como estaban.
    if "grupo_cotizacion" in datos:
        grupo = leer_grupo(datos.get("grupo_cotizacion"))
    else:
        grupo = previo["grupo_cotizacion"] if previo else None
    if "categorias" in datos:
        categorias = "; ".join(" ".join(c.split()) for c in (datos.get("categorias") or "").split(";")
                               if c.strip()) or None
    else:
        categorias = previo["categorias"] if previo else None
    with transaccion(con):
        con.execute(f"""INSERT INTO convenio_tablas (id, convenio_id, anio, nivel, descripcion, orden,
                        {', '.join(COLUMNAS)}, fuente, estado, grupo_cotizacion, categorias, modificado)
                        VALUES (?,?,?,?,?,?,{','.join('?' for _ in COLUMNAS)},?,?,?,?,?)
                        ON CONFLICT (id) DO UPDATE SET descripcion = excluded.descripcion,
                        {', '.join(f'{c} = excluded.{c}' for c in COLUMNAS)}, fuente = excluded.fuente,
                        estado = excluded.estado, grupo_cotizacion = excluded.grupo_cotizacion,
                        categorias = excluded.categorias, modificado = excluded.modificado""",
                    (id_n, id_c, anio, nivel_, (datos.get("descripcion") or "").strip() or None, orden,
                     *importes.values(), (datos.get("fuente") or "").strip() or None, estado, grupo, categorias,
                     ahora()))


def leer_grupo(texto) -> int | None:
    """Un grupo de cotización escrito o elegido (vacío = ninguno)."""
    texto = str(texto or "").strip()
    if not texto:
        return None
    if not texto.isdigit() or int(texto) not in GRUPOS_COTIZACION:
        raise DatoInvalido("El grupo de cotización va del 1 al 11.", campo="grupo_cotizacion")
    return int(texto)


def copiar_anio(con, id_c: str, de: int, a: int) -> int:
    """Copia la tabla de un año al siguiente, marcada «revisar» (ultraactividad o a falta de las nuevas)."""
    if a <= de:
        raise DatoInvalido("Se copia de un año a otro posterior.")
    filas = niveles(con, id_c, de)
    if not filas:
        raise DatoInvalido(f"No hay tabla de {de} que copiar.")
    n = 0
    with transaccion(con):
        for f in filas:
            cur = con.execute(
                f"""INSERT INTO convenio_tablas (id, convenio_id, anio, nivel, descripcion, orden,
                    {', '.join(COLUMNAS)}, fuente, estado, grupo_cotizacion, categorias, modificado)
                    VALUES (?,?,?,?,?,?,{','.join('?' for _ in COLUMNAS)},?, 'revisar', ?, ?, ?)
                    ON CONFLICT (id) DO NOTHING""",
                (f"{id_c}:{a}:{f['nivel']}", id_c, a, f["nivel"], f["descripcion"], f["orden"],
                 *(f[c] for c in COLUMNAS), f"Tabla de {de} copiada (sin tabla nueva publicada)",
                 f["grupo_cotizacion"], f["categorias"], ahora()))
            n += cur.rowcount
    from .nominas_precios import copiar as copiar_precios

    return n + copiar_precios(con, id_c, de, a)     # P26: los precios del año, también «a revisar»


def guardar_convenio(con, id_c: str, datos: dict) -> None:
    from .numeros import leer as leer_numero

    c = convenio(con, id_c)
    try:
        pagas = int(datos.get("pagas_extra") or c["pagas_extra"])
        horas = float(str(datos.get("horas_semana") or c["horas_semana"]).replace(",", "."))
        pct_texto = str(datos.get("plus_convenio_pct") or "").strip().replace(",", ".")
        pct = float(pct_texto) if pct_texto else None
        # P26: jornada anual (horas al año), para la hora ordinaria de las horas extra; vacía, sin dato
        jornada_texto = str(datos.get("jornada_anual", c["jornada_anual"] or "") or "").strip()
        jornada = float(leer_numero(jornada_texto)) if jornada_texto else None
    except (ValueError, InvalidOperation) as exc:
        raise DatoInvalido("Pagas, horas y porcentaje van en número.") from exc
    if jornada is not None and not 100 <= jornada <= 3000:
        raise DatoInvalido("La jornada anual va en horas al año (por ejemplo, 1.750).", campo="jornada_anual")
    meses = (datos.get("meses_pagas") or c["meses_pagas"]).replace(" ", "")
    if not re.fullmatch(r"(0[1-9]|1[0-2])(,(0[1-9]|1[0-2]))*", meses) or len(meses.split(",")) != pagas:
        raise DatoInvalido("Meses de las pagas: uno por paga, como «07,12».", campo="meses_pagas")
    devengo = datos.get("devengo_pagas") or c["devengo_pagas"]
    estado = datos.get("estado") or c["estado"]
    if devengo not in ("semestral", "anual") or estado not in ESTADOS or not 1 <= horas <= 60:
        raise DatoInvalido("Datos del convenio no válidos.")
    with transaccion(con):
        con.execute("""UPDATE convenios SET pagas_extra = ?, meses_pagas = ?, devengo_pagas = ?, horas_semana = ?,
                       jornada_anual = ?, plus_convenio_pct = ?, estado = ?, notas = ?, modificado = ? WHERE id = ?""",
                    (pagas, meses, devengo, horas, jornada, pct, estado, (datos.get("notas") or "").strip() or None,
                     ahora(), id_c))


def por_revisar(con) -> dict:
    """Cuántos datos quedan «a revisar» o «pendientes», para el aviso de la pantalla."""
    from .nominas_precios import por_revisar as precios_por_revisar

    return {"parametros": con.execute("SELECT COUNT(*) FROM nomina_parametros WHERE estado <> 'vigente'").fetchone()[0],
            "niveles": con.execute("SELECT COUNT(*) FROM convenio_tablas WHERE estado <> 'vigente'").fetchone()[0],
            "convenios": con.execute("SELECT COUNT(*) FROM convenios WHERE estado <> 'vigente'").fetchone()[0],
            "precios": precios_por_revisar(con)}
