"""Protección de datos (P13, tarea 6): cláusula informativa, consentimientos, plazos de conservación, derecho de
acceso, anonimización y registro de actividades de tratamiento.

Los plazos y los textos son una propuesta de partida para que la revise la asesoría: así se dice en pantalla.
Nada se borra solo: la lista de lo que ha pasado de plazo es para que un socio decida.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from .bd import ahora, nuevo_id, transaccion
from .terceros import DatoInvalido

CLAUSULA = (
    "Protección de datos. Responsable: {nombre} ({nif}), {direccion}. Finalidad: atender el encargo profesional, "
    "su facturación y las obligaciones legales que conlleva. Base jurídica: la ejecución del contrato y el "
    "cumplimiento de obligaciones legales. Conservación: durante el encargo y, después, los plazos que exige la "
    "ley. Destinatarios: Administraciones públicas y colegios profesionales cuando sea obligatorio, y los "
    "proveedores que nos prestan servicios (asesoría, almacenamiento). Derechos: acceso, rectificación, supresión, "
    "oposición, limitación y portabilidad, escribiendo a {email}; y reclamación ante la Agencia Española de "
    "Protección de Datos (www.aepd.es).")
# Obra: los diez años de la responsabilidad decenal más los dos de plazo para reclamar (Ley de Ordenación de la
# Edificación, arts. 17 y 18). Quien ya había guardado su plazo en pantalla lo conserva.
PLAZOS = {"contabilidad": (6, "Contabilidad y facturas"), "obra": (12, "Documentación de obra (desde el final)"),
          "presupuestos": (2, "Presupuestos no aceptados"), "personal": (4, "Personal y registro de jornada")}
CLASES_CONSENTIMIENTO = {"informacion": "Información de protección de datos entregada",
                         "hoja_encargo": "Hoja de encargo firmada", "comunicaciones": "Comunicaciones comerciales",
                         "imagenes": "Uso de imágenes de la obra",
                         "publicacion": "Publicación del proyecto con su nombre (currículum, web)", "otro": "Otro"}
ENCARGADOS = [("Dropbox", "Almacenamiento y sincronización de los archivos (cifrados los de la contabilidad)"),
              ("Asesoría fiscal y contable", "Contabilidad, impuestos y declaraciones"),
              ("Gestoría laboral (si la hay)", "Personal y Seguridad Social"),
              ("Anthropic (solo si se usa el lector con Claude)",
               "Lectura de facturas recibidas, a petición; en «Preguntar a los datos», solo la pregunta")]


def clausula(con) -> str:
    meta = dict(con.execute("SELECT clave, valor FROM metadatos").fetchall())
    if meta.get("clausula_rgpd"):
        return meta["clausula_rgpd"]
    return CLAUSULA.format(nombre=meta.get("nombre", ""), nif=meta.get("nif", ""),
                           direccion=" ".join(x for x in (meta.get("direccion"), meta.get("cp"), meta.get("municipio"))
                                              if x),
                           email=meta.get("email", ""))


# --- Consentimientos --------------------------------------------------------------------------------------------------

def anotar_consentimiento(con, tercero_id: str, fecha: str, clase: str, documento: str | None = None,
                          nota: str | None = None) -> str:
    if clase not in CLASES_CONSENTIMIENTO:
        raise DatoInvalido("Elige qué se ha firmado o entregado.", campo="clase")
    if not con.execute("SELECT 1 FROM terceros WHERE id = ?", (tercero_id,)).fetchone():
        raise DatoInvalido("Ese cliente no existe.")
    try:
        fecha = date.fromisoformat(fecha or "").isoformat()
    except ValueError as exc:
        raise DatoInvalido("Escribe la fecha.", campo="fecha") from exc
    id_c = nuevo_id()
    with transaccion(con):
        con.execute("INSERT INTO consentimientos (id, tercero_id, fecha, clase, documento, nota, creado)"
                    " VALUES (?,?,?,?,?,?,?)", (id_c, tercero_id, fecha, clase, (documento or "").strip() or None,
                                                (nota or "").strip() or None, ahora()))
    return id_c


def consentimientos(con, tercero_id: str) -> list:
    return con.execute("SELECT * FROM consentimientos WHERE tercero_id = ? ORDER BY fecha DESC", (tercero_id,)).fetchall()


# --- Plazos de conservación -------------------------------------------------------------------------------------------

def plazos(con) -> dict[str, int]:
    guardados = dict(con.execute("SELECT clase, anios FROM conservacion_plazos").fetchall())
    return {c: guardados.get(c, v[0]) for c, v in PLAZOS.items()}


def guardar_plazos(con, valores: dict[str, str]) -> None:
    with transaccion(con):
        for clase, texto in valores.items():
            if clase not in PLAZOS:
                raise DatoInvalido("Clase de dato desconocida.")
            texto = (texto or "").strip()
            if not texto:
                con.execute("DELETE FROM conservacion_plazos WHERE clase = ?", (clase,))
                continue
            if not texto.isdigit() or not 1 <= int(texto) <= 50:
                raise DatoInvalido("Los plazos van en años, de 1 a 50.", campo=f"plazo:{clase}")
            con.execute("INSERT INTO conservacion_plazos (clase, anios, modificado) VALUES (?,?,?) ON CONFLICT (clase)"
                        " DO UPDATE SET anios = excluded.anios, modificado = excluded.modificado",
                        (clase, int(texto), ahora()))


def _hace(hoy: date, anios: int) -> str:
    try:
        return hoy.replace(year=hoy.year - anios).isoformat()
    except ValueError:                     # 29 de febrero
        return hoy.replace(year=hoy.year - anios, day=28).isoformat()


def pasados_de_plazo(con, hoy: date | None = None) -> dict[str, list[dict]]:
    """Lo que ha superado su plazo de conservación, por clase, para que un socio decida (no se borra nada solo)."""
    hoy = hoy or date.today()
    p = plazos(con)
    salida: dict[str, list[dict]] = {c: [] for c in PLAZOS}
    limite = int(_hace(hoy, p["contabilidad"])[:4])
    for (anio,) in con.execute("SELECT DISTINCT CAST(substr(fecha, 1, 4) AS INTEGER) FROM asientos ORDER BY 1"):
        if anio < limite:
            salida["contabilidad"].append({"texto": f"Ejercicio {anio}: asientos, facturas y justificantes", "id": None})
    for e in con.execute("""SELECT id, codigo, titulo, fecha_fin FROM expedientes WHERE fecha_fin IS NOT NULL
                            AND fecha_fin < ? ORDER BY fecha_fin""", (_hace(hoy, p["obra"]),)):
        salida["obra"].append({"texto": f"{e['codigo']} {e['titulo']} (terminado el {e['fecha_fin']})", "id": e["id"]})
    for r in con.execute("""SELECT p.id, p.fecha, p.estado, e.codigo FROM presupuestos p JOIN expedientes e
                            ON e.id = p.expediente_id WHERE p.estado <> 'aceptado' AND p.fecha < ?
                            AND e.estado IN ('presupuesto', 'rechazado', 'archivado') AND e.fecha_encargo IS NULL
                            ORDER BY p.fecha""", (_hace(hoy, p["presupuestos"]),)):
        salida["presupuestos"].append({"texto": f"Presupuesto de {r['codigo']} del {r['fecha']} ({r['estado']})",
                                       "id": r["id"]})
    for e in con.execute("""SELECT e.id, p.nombre, e.fecha_baja FROM empleados e JOIN personas_equipo p
                            ON p.id = e.persona_id WHERE e.fecha_baja IS NOT NULL AND e.fecha_baja < ?""",
                         (_hace(hoy, p["personal"]),)):
        salida["personal"].append({"texto": f"{e['nombre']} (baja el {e['fecha_baja']}): ficha y registro de jornada",
                                   "id": e["id"]})
    return salida


# --- Derecho de acceso y supresión ------------------------------------------------------------------------------------

def exportar_persona(con, tercero_id: str, carpeta: Path | str) -> Path:
    """Derecho de acceso: todo lo que hay de esta persona (ficha, expedientes, documentos, facturas, consentimientos y
    reclamaciones) en un Excel."""
    from openpyxl import Workbook

    from .excel import anadir_fila

    t = con.execute("SELECT * FROM terceros WHERE id = ?", (tercero_id,)).fetchone()
    if t is None:
        raise DatoInvalido("Ese cliente o proveedor no existe.")
    libro = Workbook()
    h = libro.active
    h.title = "Ficha"
    for k in t.keys():
        if t[k] not in (None, "") and k not in ("id",):
            anadir_fila(h, [k, t[k]])
    expedientes = con.execute(
        """SELECT DISTINCT e.* FROM expedientes e LEFT JOIN expediente_personas p ON p.expediente_id = e.id
           WHERE e.cliente_id = ? OR p.tercero_id = ? ORDER BY e.codigo""", (tercero_id, tercero_id)).fetchall()
    h = libro.create_sheet("Expedientes")
    anadir_fila(h, ["Código", "Título", "Estado", "Alta", "Encargo", "Fin"])
    for e in expedientes:
        anadir_fila(h, [e["codigo"], e["titulo"], e["estado"], e["fecha_alta"], e["fecha_encargo"], e["fecha_fin"]])
    h = libro.create_sheet("Documentos")
    anadir_fila(h, ["Expediente", "Documento", "Fecha"])
    for e in expedientes:
        for d in con.execute("SELECT * FROM documentos WHERE expediente_id = ? ORDER BY creado", (e["id"],)):
            anadir_fila(h, [e["codigo"], d["nombre"] if "nombre" in d.keys() else d["id"], d["creado"]])
    h = libro.create_sheet("Facturas y operaciones")
    anadir_fila(h, ["Fecha", "Tipo", "Número", "Concepto", "Importe (€)"])
    for o in con.execute("SELECT * FROM operaciones WHERE tercero_id = ? AND estado = 'activa' ORDER BY fecha",
                         (tercero_id,)):
        anadir_fila(h, [o["fecha"], o["tipo"], o["referencia"], o["concepto"], o["importe_cent"] / 100])
    h = libro.create_sheet("Consentimientos")
    anadir_fila(h, ["Fecha", "Qué", "Documento", "Nota"])
    for c in consentimientos(con, tercero_id):
        anadir_fila(h, [c["fecha"], CLASES_CONSENTIMIENTO[c["clase"]], c["documento"], c["nota"]])
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    nombre = re.sub(r"[^A-Za-z0-9]+", "_", t["nombre"]).strip("_")[:40] or "tercero"
    destino = carpeta / f"datos_de_{nombre}_{date.today().isoformat()}.xlsx"
    libro.save(destino)
    return destino


def puede_anonimizar(con, tercero_id: str, hoy: date | None = None) -> str | None:
    """None si se puede; si no, la razón en llano."""
    hoy = hoy or date.today()
    p = plazos(con)
    limite_cont = _hace(hoy, p["contabilidad"])
    if con.execute("SELECT 1 FROM apuntes ap JOIN asientos a ON a.id = ap.asiento_id WHERE ap.tercero_id = ?"
                   " AND a.fecha >= ? LIMIT 1", (tercero_id, limite_cont)).fetchone() or \
            con.execute("SELECT 1 FROM operaciones WHERE tercero_id = ? AND fecha >= ? LIMIT 1",
                        (tercero_id, limite_cont)).fetchone():
        return (f"Tiene facturas o movimientos de la contabilidad de los últimos {p['contabilidad']} años: la ley obliga "
                "a conservarlos con sus datos. Se podrá anonimizar cuando pase ese plazo.")
    limite_obra = _hace(hoy, p["obra"])
    if con.execute("""SELECT 1 FROM expedientes e LEFT JOIN expediente_personas x ON x.expediente_id = e.id
                      WHERE (e.cliente_id = ? OR x.tercero_id = ?) AND (e.fecha_fin IS NULL OR e.fecha_fin >= ?)
                      AND e.estado NOT IN ('presupuesto', 'rechazado') LIMIT 1""",
                   (tercero_id, tercero_id, limite_obra)).fetchone():
        return (f"Tiene expedientes en curso o terminados hace menos de {p['obra']} años: su documentación de obra "
                "hay que conservarla.")
    return None


def anonimizar(con, tercero_id: str, hoy: date | None = None) -> None:
    """Supresión: se sustituyen el nombre, el NIF y los datos de contacto (la fila no se borra)."""
    hoy = hoy or date.today()
    t = con.execute("SELECT * FROM terceros WHERE id = ?", (tercero_id,)).fetchone()
    if t is None:
        raise DatoInvalido("Ese cliente o proveedor no existe.")
    if t["anonimizado"]:
        raise DatoInvalido("Ya está anonimizado.")
    razon = puede_anonimizar(con, tercero_id, hoy)
    if razon:
        raise DatoInvalido(razon)
    with transaccion(con):
        con.execute("""UPDATE terceros SET nombre = ?, nif = NULL, direccion = NULL, cp = NULL, municipio = NULL,
                       provincia = NULL, telefono = NULL, email = NULL, notas = NULL, iban = NULL, mandato_ref = NULL,
                       mandato_fecha = NULL, anonimizado = ?, baja = 1, modificado = ? WHERE id = ?""",
                    (f"Anonimizado el {hoy:%d/%m/%Y}", hoy.isoformat(), ahora(), tercero_id))


# --- Registro de actividades de tratamiento ---------------------------------------------------------------------------

def registro_actividades(con, carpeta: Path | str) -> Path:
    """Documento Word con el registro de actividades de tratamiento, con los datos del estudio (propuesta)."""
    from docx import Document

    meta = dict(con.execute("SELECT clave, valor FROM metadatos").fetchall())
    p = plazos(con)
    doc = Document()
    doc.add_heading("Registro de actividades de tratamiento", level=1)
    doc.add_paragraph(f"Responsable: {meta.get('nombre', '')} · NIF {meta.get('nif', '')} · "
                      f"{meta.get('direccion', '')} {meta.get('cp', '')} {meta.get('municipio', '')} · "
                      f"{meta.get('email', '')}")
    doc.add_paragraph("Propuesta generada por CerenGEST: revísela la asesoría antes de darla por buena.")
    actividades = [
        ("Clientes y encargos profesionales", "Clientes, promotores y sus representantes",
         "Identificación, contacto, datos del inmueble, facturación; correos y conversaciones de WhatsApp "
         "archivados en el expediente", "Ejecución del contrato; obligación legal",
         f"{p['obra']} años desde el final de la obra; contabilidad, {p['contabilidad']} años"),
        ("Contabilidad y fiscalidad", "Clientes y proveedores", "Identificación, facturación, cuentas bancarias",
         "Obligación legal", f"{p['contabilidad']} años"),
        ("Presupuestos", "Personas que piden presupuesto", "Identificación y contacto, datos del encargo",
         "Interés del interesado (medidas precontractuales)", f"{p['presupuestos']} años si no se aceptan"),
        ("Personal", "Empleados y becarios", "Identificación, Seguridad Social, nóminas, registro de jornada",
         "Contrato de trabajo; obligación legal", f"{p['personal']} años"),
    ]
    for nombre, interesados, datos, base, plazo in actividades:
        doc.add_heading(nombre, level=2)
        for etiqueta, valor in (("Interesados", interesados), ("Datos", datos), ("Base jurídica", base),
                                ("Conservación", plazo)):
            doc.add_paragraph(f"{etiqueta}: {valor}")
    doc.add_heading("Encargados del tratamiento", level=2)
    for nombre, para in ENCARGADOS:
        doc.add_paragraph(f"{nombre}: {para}", style="List Bullet")
    doc.add_heading("Medidas de seguridad", level=2)
    doc.add_paragraph("Bases de datos cifradas por entidad con claves en el almacén de Windows; copias cifradas; "
                      "sincronización solo con diarios cifrados; permisos por módulo y por expediente; registro de "
                      "cambios.")
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / f"registro_actividades_tratamiento_{date.today().isoformat()}.docx"
    doc.save(destino)
    return destino
