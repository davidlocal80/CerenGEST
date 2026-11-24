"""Documentos desde plantillas Word: presupuesto, hoja de encargo y, más adelante,
memorias e impresos.

Las plantillas son .docx normales que el estudio edita en Word, con huecos como
`{{ promotor.nombre }}`, `{{ presupuesto.total }}` o bucles como
`{%p for f in presupuesto.fases %}…{%p endfor %}` (sintaxis docxtpl/Jinja).
CerenGEST rellena una copia y la guarda en PDF con Word (si está instalado).
La plantilla original nunca se modifica.
"""

from __future__ import annotations

import json
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

from . import entidad
from . import expedientes as exp
from .bd import ahora, nuevo_id, transaccion, usuario_actual
from .terceros import DatoInvalido

MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre")
DATOS_ESTUDIO = ("nombre", "nif", "direccion", "cp", "municipio", "provincia", "telefono", "email", "web", "iban",
                 # Para los modelos de la AEAT (fase 8)
                 "iae", "contacto_fiscal", "representante_nif", "representante_nombre",
                 # Enlace a la aplicación de facturación de la AEAT (P3B)
                 "url_verifactu",
                 # Cláusula informativa de protección de datos para presupuestos y hojas de encargo (P13):
                 # en las plantillas, {{ estudio.clausula_rgpd }}
                 "clausula_rgpd")
# Página de la Sede de la AEAT con el acceso a su aplicación gratuita de facturación (comprobada el 17/11/2026).
URL_VERIFACTU = ("https://sede.agenciatributaria.gob.es/Sede/ayuda/consultas-informaticas/"
                 "presentacion-declaraciones-ayuda-tecnica/aplicacion-gratuita-verifactu-aeat.html")


# --- Formatos -------------------------------------------------------------------------

def _miles(entero: str) -> str:
    signo, entero = ("-", entero[1:]) if entero.startswith("-") else ("", entero)
    grupos = []
    while len(entero) > 3:
        grupos.insert(0, entero[-3:])
        entero = entero[:-3]
    return signo + ".".join([entero] + grupos)


def euros(valor) -> str:
    d = Decimal(str(valor)).quantize(Decimal("0.01"))
    entero, _, dec = format(d, "f").partition(".")
    return f"{_miles(entero)},{dec} €"


def numero(valor, decimales: int | None = None) -> str:
    d = Decimal(str(valor))
    d = d.quantize(Decimal(1).scaleb(-decimales)) if decimales is not None else (
        d.quantize(Decimal(1)) if d == d.to_integral_value() else d.normalize())
    entero, _, dec = format(d, "f").partition(".")
    return _miles(entero) + (f",{dec}" if dec else "")


def porcentaje(valor) -> str:
    return numero(Decimal(str(valor)) * 100) + " %"


def fecha_larga(d: date) -> str:
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


# --- Datos para las plantillas -------------------------------------------------------------

def datos_estudio(con) -> dict:
    meta = dict(con.execute("SELECT clave, valor FROM metadatos").fetchall())
    datos_ = {k: meta.get(k, "") for k in DATOS_ESTUDIO}
    if not datos_["clausula_rgpd"]:                 # P13: la de partida, con los datos del estudio
        from .proteccion_datos import clausula

        datos_["clausula_rgpd"] = clausula(con)
    return datos_


def guardar_datos_estudio(con, **datos) -> None:
    desconocidos = set(datos) - set(DATOS_ESTUDIO)
    if desconocidos:
        raise DatoInvalido(f"Datos desconocidos: {', '.join(sorted(desconocidos))}.")
    if datos.get("nif"):
        from . import nif

        try:
            datos["nif"] = nif.validar(datos["nif"]).valor
        except nif.NifInvalido as exc:
            raise DatoInvalido(f"NIF del estudio: {exc}") from exc
    if (datos.get("url_verifactu") or "").strip() and not datos["url_verifactu"].strip().startswith("https://"):
        raise DatoInvalido("La dirección de la aplicación de facturación tiene que empezar por https://.",
                           campo="url_verifactu")
    if "nombre" in datos and not (datos["nombre"] or "").strip():
        raise DatoInvalido("El nombre del estudio es obligatorio.")
    with transaccion(con):
        for clave, valor in datos.items():
            con.execute("INSERT INTO metadatos (clave, valor) VALUES (?, ?)"
                        " ON CONFLICT (clave) DO UPDATE SET valor = excluded.valor", (clave, (valor or "").strip()))


def _anidar(plano: dict[str, str]) -> dict:
    """{"promotor.nombre": "X"} → {"promotor": {"nombre": "X"}}"""
    anidado: dict = {}
    for clave, valor in plano.items():
        partes = clave.split(".")
        d = anidado
        for p in partes[:-1]:
            d = d.setdefault(p, {})
        d[partes[-1]] = valor
    return anidado


def _ficha_formateada(con, id_expediente: str, version: str | None = None) -> dict[str, str]:
    tipos = {f["campo"]: (f["tipo"], f["opciones"]) for f in con.execute("SELECT campo, tipo, opciones FROM campos_ficha")}
    plano = exp.ficha(con, id_expediente, version=version)
    for campo, valor in list(plano.items()):
        tipo = tipos.get(campo, (None, None))[0]
        if not valor:
            continue
        if tipo == "importe":
            plano[campo] = euros(valor)
        elif tipo == "numero":
            plano[campo] = numero(valor)
        elif tipo == "lista":
            plano[campo] = valor.replace("_", " ")
        elif tipo == "fecha":
            plano[campo] = fecha_larga(date.fromisoformat(valor))
    return plano


def _r2(x: Decimal) -> Decimal:
    from decimal import ROUND_HALF_UP

    return x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _datos_presupuesto(p) -> dict:
    r = json.loads(p["resultado"])
    entrada = json.loads(p["entrada"])
    incluidas = [l for l in r["lineas"] if Decimal(l["horas_finales"]) > 0]
    superficie = sum((Decimal(u["superficie"]) for u in entrada.get("usos", [])), Decimal(0))
    tipo_iva = Decimal(r["iva"]) / Decimal(r["base"]) if Decimal(r["base"]) else Decimal(0)
    return {
        "version": p["version"], "fecha": fecha_larga(date.fromisoformat(p["fecha"])),
        "validez_dias": p["validez_dias"], "tipo": r["tipo"], "descripcion_tipo": r["descripcion_tipo"],
        "tareas": [{"tarea": l["tarea"], "horas": numero(l["horas_finales"], 1), "importe": euros(l["importe"]),
                    "bloque": l["bloque"]} for l in incluidas],
        "tareas_tecnicas": [{"tarea": l["tarea"]} for l in incluidas if l["bloque"] == "TECNICO"],
        "total_horas": numero(r["total_horas"], 1), "honorarios": euros(r["honorarios"]),
        "rc": euros(r["rc"]), "kilometraje": euros(r["kilometraje"]), "base": euros(r["base"]),
        "iva": euros(r["iva"]), "iva_pct": porcentaje(Decimal(r["iva"]) / Decimal(r["base"])) if Decimal(r["base"]) else "",
        "suplidos": euros(r["suplidos"]) if Decimal(r["suplidos"]) else "", "total": euros(r["total"]),
        "fases": [{"nombre": f["nombre"], "pct": porcentaje(f["pct"]), "importe": euros(f["importe"]),
                   "iva": euros(_r2(Decimal(f["importe"]) * tipo_iva)),
                   "total": euros(Decimal(f["importe"]) + _r2(Decimal(f["importe"]) * tipo_iva))} for f in r["fases"]],
        "notas": p["notas"] or "",
        "plazo_semanas": numero(entrada["plazo_semanas"]) if entrada.get("plazo_semanas") else "",
        "superficie": numero(superficie) if superficie else "",
        "unidades": numero(entrada["unidades"]) if Decimal(entrada.get("unidades", "0")) else "",
    }


def datos(con, id_expediente: str, id_presupuesto: str | None = None, fase: str = "", hoy: date | None = None,
          version_ficha: str | None = None) -> dict:
    """Todo lo que puede usar una plantilla, con nombres fijos y formato español."""
    hoy = hoy or date.today()
    contexto = _anidar(_ficha_formateada(con, id_expediente, version_ficha))
    contexto["estudio"] = datos_estudio(con)
    contexto["entidad"] = {"nombre": entidad.info(con).nombre}
    contexto["fecha"] = fecha_larga(hoy)
    contexto["fecha_corta"] = hoy.strftime("%d/%m/%Y")
    if id_presupuesto is None:
        fila = con.execute("SELECT id FROM presupuestos WHERE expediente_id = ? ORDER BY estado = 'aceptado' DESC,"
                           " version DESC LIMIT 1", (id_expediente,)).fetchone()
        id_presupuesto = fila[0] if fila else None
    if id_presupuesto:
        p = con.execute("SELECT * FROM presupuestos WHERE id = ?", (id_presupuesto,)).fetchone()
        contexto["presupuesto"] = _datos_presupuesto(p)
    return contexto


# --- Generación -----------------------------------------------------------------------------

def _nombre_seguro(texto: str) -> str:
    return re.sub(r"[^\w\-]+", "_", texto).strip("_")


def rellenar(plantilla: Path | str, contexto: dict, destino: Path | str) -> Path:
    from docxtpl import DocxTemplate

    plantilla, destino = Path(plantilla), Path(destino)
    if not plantilla.exists():
        raise DatoInvalido(f"No se encuentra la plantilla {plantilla.name}.")
    from jinja2 import ChainableUndefined, Environment

    doc = DocxTemplate(str(plantilla))
    try:
        # Un dato que falte (p. ej. sin representante) se deja en blanco en vez de dar error.
        doc.render(contexto, jinja_env=Environment(undefined=ChainableUndefined, autoescape=True))
    except Exception as exc:  # error de sintaxis en la plantilla
        raise DatoInvalido(f"La plantilla {plantilla.name} tiene un hueco mal escrito: {exc}") from exc
    destino.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(destino))
    return destino


def a_pdf(docx: Path | str, pdf: Path | str | None = None) -> Path:
    """Guarda el .docx en PDF con Word (en segundo plano, sin tocar los Word abiertos)."""
    import pythoncom
    import win32com.client

    docx = Path(docx).resolve()
    pdf = Path(pdf).resolve() if pdf else docx.with_suffix(".pdf")
    pythoncom.CoInitialize()
    word = None
    try:
        try:
            word = win32com.client.DispatchEx("Word.Application")
        except Exception as exc:
            raise DatoInvalido("No se ha podido abrir Word para hacer el PDF. El documento Word sí se ha generado.") from exc
        word.Visible = False
        word.DisplayAlerts = 0
        doc = word.Documents.Open(str(docx), ReadOnly=True, AddToRecentFiles=False)
        try:
            doc.SaveAs2(str(pdf), FileFormat=17)  # 17 = PDF
        finally:
            doc.Close(False)
            del doc
    finally:
        if word is not None:
            word.Quit()
            del word  # soltar la referencia antes de cerrar COM
        pythoncom.CoUninitialize()
    return pdf


def generar(con, plantilla: Path | str, id_expediente: str, carpeta_salida: Path | str, *,
            id_presupuesto: str | None = None, id_proforma: str | None = None, pdf: bool = True,
            hoy: date | None = None, version_ficha: str | None = None,
            id_autopromocion: str | None = None, id_subcontrato: str | None = None) -> list[Path]:
    """Rellena la plantilla, guarda el .docx (y el PDF) y lo anota en el expediente."""
    plantilla = Path(plantilla)
    e = con.execute("SELECT codigo FROM expedientes WHERE id = ?", (id_expediente,)).fetchone()
    if e is None:
        raise DatoInvalido("No existe ese expediente.")
    contexto = datos(con, id_expediente, id_presupuesto, hoy=hoy, version_ficha=version_ficha)
    sufijo = f"_v{contexto['presupuesto']['version']}" if "presupuesto" in contexto else ""
    hoy = hoy or date.today()
    base = f"{e['codigo']}_{_nombre_seguro(plantilla.stem)}{sufijo}_{hoy:%Y-%m-%d}"
    if id_proforma:
        from . import proformas

        pf = proformas.obtener(con, id_proforma)
        if pf["expediente_id"] != id_expediente:
            raise DatoInvalido("Esa proforma no es de este expediente.")
        contexto["proforma"] = proformas.datos_plantilla(pf)
        base = f"{e['codigo']}_{pf['numero']}_proforma"
    if id_autopromocion:
        from . import autopromocion

        fila = autopromocion.obtener(con, id_autopromocion)
        if fila["expediente_id"] != id_expediente:
            raise DatoInvalido("Ese cuadro no es de este expediente.")
        contexto["autopromocion"] = autopromocion.datos_plantilla(fila)
        base = f"{e['codigo']}_autopromocion_v{fila['version']}_{hoy:%Y-%m-%d}"
    if id_subcontrato:          # P18: hoja de pedido a un colaborador
        from . import subcontratos

        s = subcontratos.obtener(con, id_subcontrato)
        if s["expediente_id"] != id_expediente:
            raise DatoInvalido("Ese subcontrato no es de este expediente.")
        contexto["pedido"] = subcontratos.datos_plantilla(s)
        base = f"{e['codigo']}_pedido_{_nombre_seguro(s['proveedor'])[:40]}_{hoy:%Y-%m-%d}"
    docx = rellenar(plantilla, contexto, Path(carpeta_salida) / f"{base}.docx")
    archivos = [docx]
    if pdf:
        archivos.append(a_pdf(docx))
    with transaccion(con):
        for archivo in archivos:
            con.execute("INSERT INTO documentos (id, expediente_id, presupuesto_id, plantilla, archivo, generado,"
                        " usuario_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (nuevo_id(), id_expediente, id_presupuesto, plantilla.name, archivo.name, ahora(),
                         usuario_actual.get()))
    return archivos


PLANTILLA_PROFORMA = "proforma.docx"
PLANTILLA_AUTOPROMOCION = "autopromocion.docx"
PLANTILLA_ACTA = "acta_visita.docx"            # P9: se usa desde el diario de obra
PLANTILLA_PEDIDO = "pedido.docx"               # P18: se usa desde cada subcontrato del expediente
PLANTILLA_CURRICULUM = "curriculum.docx"       # P19: se usa desde «Currículum de proyectos»
PLANTILLA_ESTADO = "estado_encargo.docx"       # P19: el informe para el cliente, desde su expediente
PROPIAS = (PLANTILLA_PROFORMA, PLANTILLA_AUTOPROMOCION, PLANTILLA_ACTA, PLANTILLA_PEDIDO, PLANTILLA_CURRICULUM,
           PLANTILLA_ESTADO)


def plantillas_disponibles(carpeta: Path | str) -> list[Path]:
    """Plantillas para «Generar documento» (las que tienen su sitio propio, como la de proforma, no salen)."""
    carpeta = Path(carpeta)
    if not carpeta.exists():
        return []
    return sorted(p for p in carpeta.glob("*.docx") if not p.name.startswith("~$") and p.name not in PROPIAS)


EXTENSIONES_ADJUNTO = {".pdf", ".docx", ".doc", ".odt"}
LIMITE_ADJUNTO = 30 * 1024 * 1024


def adjuntar(con, id_expediente: str, carpeta_salida: Path | str, nombre_original: str, contenido: bytes, *,
             id_presupuesto: str | None = None, descripcion: str = "adjunto", hoy: date | None = None) -> str:
    """Guarda en la carpeta del expediente un archivo hecho fuera de CerenGEST (p. ej. el presupuesto
    retocado a mano en Word que se envió al cliente) y lo anota. Devuelve el id del documento."""
    e = con.execute("SELECT codigo FROM expedientes WHERE id = ?", (id_expediente,)).fetchone()
    if e is None:
        raise DatoInvalido("No existe ese expediente.")
    ext = Path(nombre_original or "").suffix.lower()
    if ext not in EXTENSIONES_ADJUNTO:
        raise DatoInvalido("Adjunta un PDF o un documento de Word (.pdf, .docx, .doc, .odt).")
    if not contenido:
        raise DatoInvalido("El archivo está vacío.")
    if len(contenido) > LIMITE_ADJUNTO:
        raise DatoInvalido("El archivo pasa de 30 MB.")
    hoy = hoy or date.today()
    sufijo = ""
    if id_presupuesto:
        v = con.execute("SELECT version FROM presupuestos WHERE id = ?", (id_presupuesto,)).fetchone()
        sufijo = f"_v{v[0]}" if v else ""
    carpeta = Path(carpeta_salida)
    carpeta.mkdir(parents=True, exist_ok=True)
    base = f"{e['codigo']}_{_nombre_seguro(descripcion)}{sufijo}_{hoy:%Y-%m-%d}"
    destino, n = carpeta / f"{base}{ext}", 2
    while destino.exists():
        destino, n = carpeta / f"{base}_{n}{ext}", n + 1
    destino.write_bytes(contenido)
    id_doc = nuevo_id()
    with transaccion(con):
        con.execute("INSERT INTO documentos (id, expediente_id, presupuesto_id, plantilla, archivo, generado,"
                    " usuario_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (id_doc, id_expediente, id_presupuesto, f"(adjunto: {Path(nombre_original).name})",
                     destino.name, ahora(), usuario_actual.get()))
    return id_doc


def id_de_archivo(con, id_expediente: str, archivo: str) -> str | None:
    f = con.execute("SELECT id FROM documentos WHERE expediente_id = ? AND archivo = ? ORDER BY generado DESC",
                    (id_expediente, archivo)).fetchone()
    return f[0] if f else None
