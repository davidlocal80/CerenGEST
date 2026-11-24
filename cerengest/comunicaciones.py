"""Comunicaciones (P19, tarea 4): lista para boletines y petición de consentimiento.

- **Lista para boletines:** un CSV (nombre, correo y clase de contacto) solo de quienes tienen anotado el
  consentimiento de comunicaciones comerciales, con correo y sin dar de baja ni anonimizar. Va a la carpeta de
  exportaciones, sin el cifrado de CerenGEST (se avisa). No hay conexión con ningún servicio de envío.
- **Petición de consentimiento:** un borrador en Outlook con una plantilla editable (nunca se envía solo). La
  respuesta se anota a mano en la ficha; la petición queda pendiente hasta que se anota un consentimiento de lo pedido
  con fecha igual o posterior, o hasta que se cierra a mano. Las pendientes se ven en Protección de datos, con su
  recordatorio (otro borrador) a partir de los 15 días.
"""

from __future__ import annotations

import csv
from datetime import date, datetime
from pathlib import Path

from .bd import ahora, nuevo_id, transaccion
from .terceros import DatoInvalido

CLASES_PEDIBLES = {"comunicaciones": "enviarte de vez en cuando noticias del estudio",
                   "imagenes": "usar fotografías de la obra en nuestro material",
                   "publicacion": "publicar el proyecto con tu nombre en nuestro currículum o en nuestra web"}
DIAS_RECORDATORIO = 15
CARPETA_BOLETIN = "Boletines"
AVISO_BOLETIN = ("La lista sale en un archivo CSV sin el cifrado de CerenGEST: contiene nombres y correos. Guárdala "
                 "donde no la vea nadie más y bórrala cuando la hayas cargado en el programa de envío.")

PETICION_ASUNTO = "Permiso para comunicaciones de {estudio}"
PETICION_CUERPO = """Hola, {cliente}:

Para tratar tus datos más allá de tu encargo necesitamos tu permiso. Nos gustaría {que_pedimos}.

Si estás de acuerdo, contesta a este correo diciéndolo. Puedes retirar el permiso cuando quieras escribiéndonos.

{clausula}

Un saludo,
{estudio}"""
HUECOS_PETICION = ("cliente", "estudio", "que_pedimos", "clausula")
CLAVE_PLANTILLA = "peticion_consentimiento"


# --- Lista para boletines --------------------------------------------------------------------------------------------

def lista_boletin(con) -> list[dict]:
    """Quienes se pueden poner en un boletín: con consentimiento de comunicaciones, correo y sin baja ni anonimizar."""
    from . import clientes_comercial

    filas = con.execute(
        """SELECT DISTINCT t.id, t.nombre, t.email, t.es_cliente, t.es_proveedor FROM terceros t
           JOIN consentimientos c ON c.tercero_id = t.id AND c.clase = 'comunicaciones'
           WHERE t.baja = 0 AND t.anonimizado IS NULL AND COALESCE(TRIM(t.email), '') <> ''
           ORDER BY t.nombre COLLATE NOCASE""").fetchall()
    salida = []
    for f in filas:
        estado = clientes_comercial.estado(con, f["id"])
        clase = clientes_comercial.ESTADOS.get(estado) if estado else ("Proveedor" if f["es_proveedor"] else "Contacto")
        salida.append({"id": f["id"], "nombre": f["nombre"], "email": f["email"].strip(), "clase": clase})
    return salida


def exportar_boletin(con, carpeta_exportaciones) -> tuple[Path, int]:
    """CSV (UTF-8, para Excel y los programas de envío) en `<exportaciones>/Boletines/`. Devuelve (archivo, filas)."""
    if not carpeta_exportaciones:
        raise DatoInvalido("Falta la carpeta de exportaciones en Configuración → Este equipo.")
    lista = lista_boletin(con)
    if not lista:
        raise DatoInvalido("Nadie tiene anotado el consentimiento de comunicaciones comerciales.")
    carpeta = Path(carpeta_exportaciones) / CARPETA_BOLETIN
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / f"lista_boletin_{datetime.now():%Y-%m-%d_%H%M%S}.csv"
    with open(destino, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Nombre", "Correo", "Clase de contacto"])
        for x in lista:
            # una celda que empiece por «=», «+», «-» o «@» se abriría en Excel como fórmula
            w.writerow(["'" + v if v[:1] in "=+-@" else v for v in (x["nombre"], x["email"], x["clase"])])
    return destino, len(lista)


# --- Plantilla de la petición ----------------------------------------------------------------------------------------

def plantilla(con) -> tuple[str, str]:
    fila = con.execute("SELECT asunto, cuerpo FROM plantillas_correo WHERE clave = ?", (CLAVE_PLANTILLA,)).fetchone()
    return (fila["asunto"], fila["cuerpo"]) if fila else (PETICION_ASUNTO, PETICION_CUERPO)


def guardar_plantilla(con, asunto: str, cuerpo: str) -> None:
    for campo, texto in (("asunto", asunto), ("cuerpo", cuerpo)):
        if not (texto or "").strip():
            raise DatoInvalido("No puede quedar vacío.", campo=campo)
        try:
            texto.format(**{h: "" for h in HUECOS_PETICION})
        except (KeyError, IndexError, ValueError) as ex:
            raise DatoInvalido(f"Hueco desconocido o mal cerrado: {ex}. Los que valen: "
                               + ", ".join("{" + h + "}" for h in HUECOS_PETICION), campo=campo) from ex
    with transaccion(con):
        con.execute("""INSERT INTO plantillas_correo (clave, asunto, cuerpo) VALUES (?, ?, ?)
                       ON CONFLICT(clave) DO UPDATE SET asunto = excluded.asunto, cuerpo = excluded.cuerpo""",
                    (CLAVE_PLANTILLA, asunto.strip(), cuerpo.strip()))


def _que_pedimos(clases: list[str]) -> str:
    partes = [CLASES_PEDIBLES[c] for c in clases]
    return partes[0] if len(partes) == 1 else ", ".join(partes[:-1]) + " y " + partes[-1]


def texto_peticion(con, id_tercero: str, clases: list[str]) -> tuple[str, str, str]:
    """(para, asunto, cuerpo) de la petición."""
    from .proteccion_datos import clausula

    t = con.execute("SELECT nombre, email, anonimizado FROM terceros WHERE id = ?", (id_tercero,)).fetchone()
    if t is None:
        raise DatoInvalido("No existe ese cliente.")
    if t["anonimizado"]:
        raise DatoInvalido("Esa persona está anonimizada.")
    clases = [c for c in CLASES_PEDIBLES if c in set(clases or [])]
    if not clases:
        raise DatoInvalido("Elige qué permiso pides.", campo="clases")
    estudio = con.execute("SELECT valor FROM metadatos WHERE clave = 'nombre'").fetchone()
    valores = {"cliente": t["nombre"], "estudio": estudio[0] if estudio else "", "que_pedimos": _que_pedimos(clases),
               "clausula": clausula(con)}
    asunto, cuerpo = plantilla(con)
    return (t["email"] or "").strip(), asunto.format(**valores), cuerpo.format(**valores)


# --- Peticiones --------------------------------------------------------------------------------------------------------

def pedir(con, id_tercero: str, clases: list[str], usuario: str | None = None, hoy: date | None = None) -> str:
    """Deja el borrador en Outlook y anota la petición (si Outlook falla, no se anota nada)."""
    from . import correo

    para, asunto, cuerpo = texto_peticion(con, id_tercero, clases)
    correo.borrador(para, asunto, cuerpo)
    id_p = nuevo_id()
    with transaccion(con):
        con.execute("""INSERT INTO peticiones_consentimiento (id, tercero_id, fecha, clases, para, usuario_id, creado,
                       modificado) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (id_p, id_tercero, (hoy or date.today()).isoformat(),
                     ",".join(c for c in CLASES_PEDIBLES if c in set(clases)), para or None, usuario, ahora(), ahora()))
    return id_p


def _respondida(con, p) -> bool:
    clases = [c for c in p["clases"].split(",") if c]
    marcas = ", ".join("?" for _ in clases)
    return bool(clases) and con.execute(
        f"SELECT 1 FROM consentimientos WHERE tercero_id = ? AND fecha >= ? AND clase IN ({marcas})",
        (p["tercero_id"], p["fecha"], *clases)).fetchone() is not None


def de_tercero(con, id_tercero: str) -> list[dict]:
    salida = []
    for p in con.execute("SELECT * FROM peticiones_consentimiento WHERE tercero_id = ? ORDER BY fecha DESC",
                         (id_tercero,)).fetchall():
        d = dict(p)
        d["respondida"] = _respondida(con, p)
        salida.append(d)
    return salida


def pendientes(con, hoy: date | None = None) -> list[dict]:
    """Las peticiones sin respuesta anotada ni cerradas, con los días que llevan y si toca recordar."""
    hoy = hoy or date.today()
    salida = []
    for p in con.execute("""SELECT p.*, t.nombre FROM peticiones_consentimiento p JOIN terceros t ON t.id = p.tercero_id
                            WHERE p.estado = 'pendiente' ORDER BY p.fecha""").fetchall():
        if _respondida(con, p):
            continue
        ultimo = max(p["fecha"], p["recordada"] or "")
        dias = (hoy - date.fromisoformat(ultimo)).days
        salida.append({**dict(p), "dias": (hoy - date.fromisoformat(p["fecha"])).days,
                       "toca_recordar": dias >= DIAS_RECORDATORIO,
                       "clases_texto": ", ".join(c for c in p["clases"].split(",") if c)})
    return salida


def recordar(con, id_peticion: str, hoy: date | None = None) -> None:
    """Otro borrador en Outlook con la misma petición y «Recordatorio» en el asunto; anota el día."""
    from . import correo

    p = con.execute("SELECT * FROM peticiones_consentimiento WHERE id = ?", (id_peticion,)).fetchone()
    if p is None or p["estado"] != "pendiente":
        raise DatoInvalido("Esa petición ya no está pendiente.")
    para, asunto, cuerpo = texto_peticion(con, p["tercero_id"], p["clases"].split(","))
    correo.borrador(para, "Recordatorio: " + asunto, cuerpo)
    with transaccion(con):
        con.execute("UPDATE peticiones_consentimiento SET recordada = ?, modificado = ? WHERE id = ?",
                    ((hoy or date.today()).isoformat(), ahora(), id_peticion))


def cerrar(con, id_peticion: str, nota: str | None = None) -> None:
    """Cierra a mano una petición que no se va a contestar (o que se contestó que no)."""
    with transaccion(con):
        if con.execute("UPDATE peticiones_consentimiento SET estado = 'cerrada', nota = ?, modificado = ? WHERE id = ?"
                       " AND estado = 'pendiente'", ((nota or "").strip() or None, ahora(), id_peticion)).rowcount == 0:
            raise DatoInvalido("Esa petición ya no está pendiente.")
