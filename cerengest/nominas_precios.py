"""Precios del convenio por año (P26): lo que hace falta para calcular la nómina por cantidades.

Por convenio y año: precio de la hora extra (normal y por fuerza mayor, para todo el convenio o por nivel) o el
recargo sobre la hora ordinaria, euros por kilómetro, dietas (media y completa, en España y en el extranjero) y el
teletrabajo (por día y máximo al mes). Cada dato es una fila con su fuente (boletín y página) y su estado, como el
resto de las tablas de nóminas (`nominas_tablas`): lo que no se encuentra no se inventa.

CerenGEST los trae en `referencias/nominas_tablas.json` (en cada convenio, «precios»), los carga sin pisar lo cambiado
a mano y nacen «a revisar». Cada año los pasa una sesión de Claude desde el boletín (Configuración → Tareas del año).
"""

from __future__ import annotations

from .bd import ahora, transaccion
from .terceros import DatoInvalido

# clave → (etiqueta, «importe» o «pct», va por nivel)
CLAVES = {
    "hora_extra": ("Precio de la hora extra", "importe", True),
    "hora_extra_fm": ("Precio de la hora extra por fuerza mayor", "importe", True),
    "recargo_hora_extra_pct": ("Recargo de la hora extra sobre la ordinaria", "pct", False),
    "recargo_hora_extra_fm_pct": ("Recargo de la hora extra por fuerza mayor", "pct", False),
    "km": ("Euros por kilómetro", "importe", False),
    "dieta_media": ("Media dieta en España (sin dormir fuera)", "importe", False),
    "dieta_completa": ("Dieta completa en España (durmiendo fuera)", "importe", False),
    "dieta_media_extranjero": ("Media dieta en el extranjero", "importe", False),
    "dieta_completa_extranjero": ("Dieta completa en el extranjero", "importe", False),
    "teletrabajo_dia": ("Teletrabajo, por día", "importe", False),
    "teletrabajo_mes": ("Teletrabajo, máximo al mes", "importe", False),
}
ESTADOS = ("vigente", "revisar", "pendiente")


def _hay_tabla(con) -> bool:
    return con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'convenio_precios'").fetchone() \
        is not None


def _id(id_c: str, anio: int, clave: str, nivel: str | None) -> str:
    return f"{id_c}:{int(anio)}:{clave}" + (f":{nivel}" if nivel else "")


def _valores(clave: str, texto) -> tuple[int | None, str | None]:
    """(importe en céntimos, porcentaje) de lo escrito para esa clave."""
    from .contabilidad import a_centimos
    from .numeros import leer_pct

    texto = str(texto if texto is not None else "").strip()
    if CLAVES[clave][1] == "pct":
        return None, str(leer_pct(texto, que="El recargo", campo="valor"))
    cent = a_centimos(texto)
    if cent < 0:
        raise DatoInvalido("El importe no puede ser negativo.", campo="valor")
    return cent, None


def cargar_referencia(con) -> int:
    """Carga los precios que trae CerenGEST sin pisar nada que ya esté en la base. Devuelve cuántos ha añadido."""
    if not _hay_tabla(con):            # al crear una entidad, antes de M79: los carga la propia migración
        return 0
    from .nominas_tablas import _referencia

    nuevas = 0
    t = ahora()
    with transaccion(con):
        for c in _referencia()["convenios"]:
            if not con.execute("SELECT 1 FROM convenios WHERE id = ?", (c["id"],)).fetchone():
                continue
            for anio, claves in (c.get("precios") or {}).items():
                for clave, dato in claves.items():
                    if clave.startswith("_"):
                        continue
                    filas = dato.items() if isinstance(dato, dict) else [(None, dato)]
                    for nivel, (valor, fuente, estado) in filas:
                        importe, pct = _valores(clave, valor)
                        cur = con.execute(
                            "INSERT INTO convenio_precios (id, convenio_id, anio, clave, nivel, importe_cent, pct,"
                            " fuente, estado, modificado) VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT (id) DO NOTHING",
                            (_id(c["id"], anio, clave, nivel), c["id"], int(anio), clave, nivel, importe, pct, fuente,
                             estado, t))
                        nuevas += cur.rowcount
    return nuevas


def lista(con, id_c: str, anio: int) -> list:
    """Los precios de un convenio y año, en el orden de `CLAVES` (y por nivel)."""
    if not _hay_tabla(con):
        return []
    orden = {k: i for i, k in enumerate(CLAVES)}
    filas = con.execute("SELECT * FROM convenio_precios WHERE convenio_id = ? AND anio = ?", (id_c, int(anio))).fetchall()
    return sorted(filas, key=lambda f: (orden.get(f["clave"], 99), f["nivel"] or ""))


def para_pantalla(con, id_c: str, anio: int) -> list[dict]:
    """Una fila por precio para «Tablas de nóminas»: las que hay y, vacías, las de todo el convenio que faltan."""
    from .formato import casilla
    from .formato import numero

    hay = lista(con, id_c, anio)
    salida = []
    for clave, (etiqueta, tipo, _) in CLAVES.items():
        filas = [f for f in hay if f["clave"] == clave]
        if not any(f["nivel"] is None for f in filas):
            salida.append({"clave": clave, "etiqueta": etiqueta, "tipo": tipo, "nivel": None, "valor": "",
                           "estado": "revisar", "fuente": "", "existe": False})
        for f in sorted(filas, key=lambda f: (f["nivel"] is not None, f["nivel"] or "")):
            valor = numero(f["pct"]) if tipo == "pct" else casilla(f["importe_cent"])
            salida.append({"clave": clave, "etiqueta": etiqueta, "tipo": tipo, "nivel": f["nivel"], "valor": valor,
                           "estado": f["estado"], "fuente": f["fuente"] or "", "existe": True})
    return salida


def precio(con, id_c: str, anio: int, clave: str, nivel: str | None = None):
    """La fila del precio que vale para ese nivel (la del nivel o, si no hay, la de todo el convenio), o None si no
    hay ninguna o está pendiente."""
    if not _hay_tabla(con):
        return None
    for id_p in ([_id(id_c, anio, clave, nivel)] if nivel else []) + [_id(id_c, anio, clave, None)]:
        fila = con.execute("SELECT * FROM convenio_precios WHERE id = ?", (id_p,)).fetchone()
        if fila is not None and fila["estado"] != "pendiente":
            return fila
    return None


def guardar(con, id_c: str, anio: int, clave: str, nivel: str | None, valor, fuente: str | None,
            estado: str | None = None) -> None:
    """Escribe un precio. Sin valor, lo quita. Ninguno sin su fuente (boletín y página); uno nuevo nace «a revisar»."""
    from .nominas_tablas import convenio

    convenio(con, id_c)
    if clave not in CLAVES:
        raise DatoInvalido("Elige qué precio es.", campo="clave")
    nivel = (nivel or "").strip() or None
    if nivel and not CLAVES[clave][2]:
        raise DatoInvalido("Solo el precio de la hora extra va por nivel.", campo="nivel")
    try:
        anio = int(anio)
    except (TypeError, ValueError):
        raise DatoInvalido("Año no válido.", campo="anio") from None
    if not 2000 <= anio <= 2100:
        raise DatoInvalido("Año no válido.", campo="anio")
    id_p = _id(id_c, anio, clave, nivel)
    if not str(valor or "").strip():
        with transaccion(con):
            con.execute("DELETE FROM convenio_precios WHERE id = ?", (id_p,))
        return
    importe, pct = _valores(clave, valor)
    fuente = (fuente or "").strip()
    if not fuente:
        raise DatoInvalido("Escribe de dónde sale: el boletín y la página.", campo="fuente")
    estado = estado or "revisar"
    if estado not in ESTADOS:
        raise DatoInvalido("Estado no válido.", campo="estado")
    with transaccion(con):
        con.execute("INSERT INTO convenio_precios (id, convenio_id, anio, clave, nivel, importe_cent, pct, fuente,"
                    " estado, modificado) VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT (id) DO UPDATE SET"
                    " importe_cent = excluded.importe_cent, pct = excluded.pct, fuente = excluded.fuente,"
                    " estado = excluded.estado, modificado = excluded.modificado",
                    (id_p, id_c, anio, clave, nivel, importe, pct, fuente, estado, ahora()))


def copiar(con, id_c: str, de: int, a: int) -> int:
    """Copia los precios de un año al siguiente, marcados «a revisar» (como la tabla de niveles)."""
    if not _hay_tabla(con):
        return 0
    n = 0
    with transaccion(con):
        for f in lista(con, id_c, de):
            cur = con.execute(
                "INSERT INTO convenio_precios (id, convenio_id, anio, clave, nivel, importe_cent, pct, fuente, estado,"
                " modificado) VALUES (?,?,?,?,?,?,?,?, 'revisar', ?) ON CONFLICT (id) DO NOTHING",
                (_id(id_c, a, f["clave"], f["nivel"]), id_c, a, f["clave"], f["nivel"], f["importe_cent"], f["pct"],
                 f"Copiado de {de}: {f['fuente'] or ''}", ahora()))
            n += cur.rowcount
    return n


def por_revisar(con) -> int:
    if not _hay_tabla(con):
        return 0
    return con.execute("SELECT COUNT(*) FROM convenio_precios WHERE estado <> 'vigente'").fetchone()[0]
