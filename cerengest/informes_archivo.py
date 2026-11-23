"""Informes en archivo (P12): el panel y cinco informes más, para consultarlos fuera de CerenGEST (el móvil).

En `<exportaciones>/Informes/<entidad>/` se dejan, cada vez que se rehacen (sustituyendo a los anteriores):

- un HTML por informe, en un solo archivo que se abre sin conexión (estilos dentro; sin programas, imágenes ni
  enlaces) y se imprime a PDF desde el navegador;
- `informes.xlsx`, con una hoja por informe.

Son del estudio entero y llevan todas las cifras: **solo los hace un socio**, con el botón o, si lo activa en «Este
equipo», una vez al día al abrir CerenGEST. **Salen sin el cifrado de CerenGEST**: si la carpeta está en Dropbox,
quedan con el cifrado propio de Dropbox. Aquí solo se lee la base; lo único que se escribe son esos archivos y, en
`equipo.json`, el ajuste y el día en que se hicieron.
"""

from __future__ import annotations

import os
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from jinja2 import Environment, FileSystemLoader
from markupsafe import Markup

from . import archivo, entidad, equipo, panel, rutas
from . import usuarios as us
from .terceros import DatoInvalido

INFORMES = {
    "panel_del_estudio": "Panel del estudio",
    "pendiente_de_cobro": "Pendiente de cobro",
    "prevision_de_tesoreria": "Previsión de tesorería",
    "iva_del_trimestre": "IVA del trimestre",
    "carga_de_trabajo": "Carga de trabajo",
    "obras_para_la_rc": "Obras para el seguro de RC",
}
EXCEL = "informes.xlsx"
AVISO = ("Estos archivos salen sin el cifrado de CerenGEST y llevan las cifras del estudio. Si la carpeta de "
         "exportaciones está en Dropbox, cualquiera con acceso a esa carpeta puede leerlos.")
_WEB = Path(__file__).resolve().parent / "web"
AVISOS_PLAN = {"retraso": "No llega", "ajustado": "Ajustado", "ok": "Llega", "sin_fin": "No acaba"}


# --- Dónde van y el ajuste de este equipo ----------------------------------------------------------------------------

def carpeta(con, carpeta_exportaciones) -> Path:
    """`<exportaciones>/Informes/<entidad>/`. El nombre lo pone el programa y no sale de exportaciones."""
    if not carpeta_exportaciones:
        raise DatoInvalido("No hay carpeta de exportaciones configurada en este equipo.")
    id_entidad = archivo.nombre_seguro(entidad.info(con).id) or "entidad"
    return rutas.dentro_de(carpeta_exportaciones, f"Informes/{id_entidad}")


def diarios_activos(con) -> bool:
    """Si en este equipo los informes de esta entidad se rehacen solos una vez al día al abrir CerenGEST."""
    return entidad.info(con).id in equipo.leer_seccion("informes").get("diarios", [])


def activar_diarios(con, activo: bool) -> None:
    datos = equipo.leer_seccion("informes")
    id_entidad = entidad.info(con).id
    diarios = [e for e in datos.get("diarios", []) if e != id_entidad] + ([id_entidad] if activo else [])
    equipo.guardar_seccion("informes", {**datos, "diarios": sorted(diarios)})


def estado(con, carpeta_exportaciones) -> dict:
    """Dónde están los informes y cuándo se hizo cada uno (para la pantalla). Solo lee."""
    try:
        destino = carpeta(con, carpeta_exportaciones)
    except DatoInvalido:
        return {"carpeta": None, "archivos": [], "diarios": diarios_activos(con)}
    archivos = []
    for nombre, titulo in [*((f"{k}.html", t) for k, t in INFORMES.items()), (EXCEL, "Todos, en Excel")]:
        ruta = destino / nombre
        archivos.append({"nombre": nombre, "titulo": titulo,
                         "hecho": datetime.fromtimestamp(ruta.stat().st_mtime) if ruta.is_file() else None})
    return {"carpeta": destino, "archivos": archivos, "diarios": diarios_activos(con)}


# --- Datos -----------------------------------------------------------------------------------------------------------------

def datos(con, hoy: date | None = None) -> dict:
    """Todo lo que llevan los informes: el estudio entero, con todas las cifras. No escribe nada."""
    from . import carga_trabajo as ct
    from . import cobros, seguimiento, tesoreria

    hoy = hoy or date.today()
    todo = {m: 2 for m in us.MODULOS}
    plan = ct.plan(con, hoy)
    nombres = {p.id: p.nombre for p in plan.personas}
    encargos = [{"codigo": e.codigo, "titulo": e.titulo, "etiqueta": e.etiqueta,
                 "responsable": nombres.get(e.persona_id, "Sin responsable"), "horas": e.horas_pendientes,
                 "fin": e.fin, "entrega": e.fecha_entrega, "aviso": AVISOS_PLAN.get(e.aviso or "", "")}
                for e in sorted(plan.encargos, key=lambda e: (nombres.get(e.persona_id, "zz"), e.fin or date.max))
                if e.horas_pendientes > 0]
    facturas = [{"cliente": p["factura"]["tercero"] or "Sin cliente", "referencia": p["factura"]["referencia"] or "",
                 "fecha": p["factura"]["fecha"], "vencimiento": p["vencimiento"], "dias": max(p["dias"], 0),
                 "pendiente": p["pendiente"]}
                for p in sorted(cobros.pendientes_con_vencimiento(con, hoy), key=lambda p: p["vencimiento"])]
    return {
        "entidad": entidad.info(con).nombre, "hoy": hoy, "panel": panel.datos(con, todo, hoy=hoy),
        "facturas": facturas, "prevision": tesoreria.prevision(con, hoy), "impuestos": tesoreria.impuestos(con, hoy),
        "encargos": encargos,
        "rc": [{"anio": anio, "obras": seguimiento.obras_rc(con, anio)} for anio in (hoy.year, hoy.year - 1)],
    }


# --- HTML ------------------------------------------------------------------------------------------------------------------

def _euros(cent) -> str:
    """Céntimos (entero) → «1.234,56 €». Sin `float`."""
    if cent is None:
        return ""
    entero, dec = divmod(abs(int(cent)), 100)
    return ("-" if int(cent) < 0 else "") + f"{entero:,}".replace(",", ".") + f",{dec:02d} €"


def _fecha(valor) -> str:
    if not valor:
        return ""
    texto = valor.isoformat() if isinstance(valor, date) else str(valor)[:10]
    return f"{texto[8:10]}/{texto[5:7]}/{texto[0:4]}"


def _numero(valor) -> str:
    if valor in (None, ""):
        return ""
    try:
        d = Decimal(str(valor))
    except InvalidOperation:                # un texto escrito a mano («186,40»): tal cual
        return str(valor)
    d = d.quantize(Decimal(1)) if d == d.to_integral_value() else d.normalize()
    entero, _, decimales = format(d, "f").partition(".")
    return f"{int(entero):,}".replace(",", ".") + ("," + decimales if decimales else "")


def _entorno() -> Environment:
    entorno = Environment(loader=FileSystemLoader(str(_WEB / "templates")), autoescape=True)   # lo de la base, escapado
    entorno.filters.update(euros=_euros, fecha=_fecha, numero=_numero)
    return entorno


def html(informe: str, d: dict, hecho: datetime | None = None) -> str:
    if informe not in INFORMES:
        raise DatoInvalido("Ese informe no existe.")
    # La hoja de estilos es un archivo del propio programa (no datos): va tal cual dentro del HTML.
    estilos = Markup((_WEB / "static" / "panel.css").read_text(encoding="utf-8"))
    return _entorno().get_template("informe_archivo.html").render(
        informe=informe, titulo=INFORMES[informe], d=d, estilos=estilos, aviso=AVISO,
        hecho=(hecho or datetime.now()).strftime("%d/%m/%Y a las %H:%M"))


# --- Excel -----------------------------------------------------------------------------------------------------------------

def _e(cent) -> Decimal | None:
    return None if cent is None else Decimal(cent) / 100


def libro_excel(d: dict):
    from openpyxl import Workbook

    from .excel import anadir_fila

    p = d["panel"]
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Panel del estudio"
    anadir_fila(hoja, ["Concepto", "Valor", "Nota"])
    t, c, r = p["tesoreria"], p["cobros"], p["resultado"]
    for fila in (
        ["Fecha", d["hoy"].isoformat(), d["entidad"]],
        ["Bancos hoy (€)", _e(t["saldo"]), None],
        ["Saldo mínimo previsto (€)", _e(t["minimo"]), f"hacia el {_fecha(t['fecha_minimo'])}"],
        *[[f"Saldo previsto a fin de {m['etiqueta']} (€)", _e(m["saldo"]), None] for m in t["meses"]],
        ["Pendiente de cobro (€)", _e(c["total"]), None], ["De ello, vencido (€)", _e(c["vencido"]), None],
        *[[f"IVA {i['trimestre']} (€)", _e(i["resultado"]), "pagado" if i["pagado"] else ""] for i in p["iva"]],
        [f"Resultado de {r['anio']} hasta hoy (€)", _e(r["resultado"]), None],
        [f"Resultado de {r['anio'] - 1} en los mismos meses (€)", _e(r["anterior_a_hoy"]), None],
        *[[f"Beneficio del año de {s['socio']} (€)", _e(s["beneficio"]), f"cobrado a cuenta: {_euros(s['cobrado'])}"]
          for s in p["socios"]],
        ["Presupuestos enviados sin respuesta", p["presupuestos"]["enviados"], _euros(p["presupuestos"]["base_enviados"])],
        [f"Aceptación en {p['presupuestos']['aceptacion']['anio']} (%)", p["presupuestos"]["aceptacion"]["pct"],
         f"{p['presupuestos']['aceptacion']['aceptados']} de {p['presupuestos']['aceptacion']['decididos']}"],
        ["Obras en marcha", len(p["obras"]["obras"]), None],
        ["Plazos en 30 días", len(p["obras"]["plazos"]), f"{p['obras']['vencidos']} vencidos"],
    ):
        anadir_fila(hoja, fila)

    hoja = libro.create_sheet("Pendiente de cobro")
    anadir_fila(hoja, ["Cliente", "Factura", "Fecha", "Vencimiento", "Días vencida", "Pendiente (€)"])
    for f in d["facturas"]:
        anadir_fila(hoja, [f["cliente"], f["referencia"], f["fecha"], f["vencimiento"], f["dias"], _e(f["pendiente"])])
    anadir_fila(hoja, ["Total", None, None, None, None, _e(c["total"])])

    hoja = libro.create_sheet("Previsión de tesorería")
    anadir_fila(hoja, ["Periodo", "Desde", "Hasta", "Entra (€)", "Sale (€)", "Saldo previsto (€)"])
    for nombre, filas in (("Semana", d["prevision"]["semanas"]), ("Mes", d["prevision"]["meses"])):
        for f in filas:
            anadir_fila(hoja, [nombre, f["desde"].isoformat(), f["hasta"].isoformat(), _e(f["entradas"]),
                               _e(f["salidas"]), _e(f["saldo"])])
    anadir_fila(hoja, [])
    anadir_fila(hoja, ["Fecha", "Entra o sale", "Qué es", "Concepto", "Importe (€)", "Dudoso"])
    for x in d["prevision"]["lineas"]:
        anadir_fila(hoja, [x["fecha"].isoformat(), x["clase"], x["grupo"], x["concepto"], _e(x["importe"]),
                           "sí" if x["dudosa"] else ""])

    hoja = libro.create_sheet("IVA del trimestre")
    anadir_fila(hoja, ["Trimestre", "Cobrado a clientes (€)", "Pagado a proveedores (€)", "Resultado (€)", "Pagado"])
    for i in p["iva"]:
        anadir_fila(hoja, [i["trimestre"], _e(i["repercutido"]), _e(i["soportado"]), _e(i["resultado"]),
                           "sí" if i["pagado"] else ""])
    anadir_fila(hoja, [])
    anadir_fila(hoja, ["Impuesto pendiente", "Hasta el", "A pagar (€)"])
    for i in d["impuestos"]:
        anadir_fila(hoja, [i["texto"], i["limite"].isoformat(), None if i["informativo"] else _e(i["importe"])])

    hoja = libro.create_sheet("Carga de trabajo")
    anadir_fila(hoja, ["Persona (% de su capacidad)", *[f"Semana del {s}" for s in p["carga"]["semanas"]]])
    for persona in p["carga"]["personas"]:
        anadir_fila(hoja, [persona["nombre"], *persona["carga"]])
    anadir_fila(hoja, [])
    anadir_fila(hoja, ["Encargo", "Título", "Responsable", "Horas pendientes", "Acaba", "Entrega", "Situación"])
    for e in d["encargos"]:
        anadir_fila(hoja, [e["codigo"] + (f" · {e['etiqueta']}" if e["etiqueta"] else ""), e["titulo"], e["responsable"],
                           e["horas"], e["fin"].isoformat() if e["fin"] else "", e["entrega"].isoformat() if e["entrega"]
                           else "", e["aviso"]])

    from .seguimiento import COLUMNAS_RC

    for grupo in d["rc"]:
        hoja = libro.create_sheet(f"Obras RC {grupo['anio']}")
        anadir_fila(hoja, COLUMNAS_RC)
        for o in grupo["obras"]:
            anadir_fila(hoja, [o["codigo"], o["titulo"], o["municipio"] or "", o["clase_intervencion"] or "",
                               o["uso"] or "", o["superficie"] or "", _e(o["pem_cent"]), o["fecha_visado"] or "",
                               o["fecha_inicio"] or "", o["fecha_fin"] or "", o["coautoria_pct"], o["nota"] or ""])
    return libro


# --- Hacerlos --------------------------------------------------------------------------------------------------------------

def _sustituir(destino: Path, escribir) -> None:
    """O el archivo nuevo entero o el anterior: nunca uno a medias."""
    temporal = destino.with_name(destino.name + ".tmp")
    escribir(temporal)
    os.replace(temporal, destino)


def generar(con, carpeta_exportaciones, hoy: date | None = None) -> Path:
    """Rehace todos los informes (sustituyen a los anteriores). Devuelve la carpeta."""
    destino = carpeta(con, carpeta_exportaciones)
    d = datos(con, hoy)
    hecho = datetime.now()
    destino.mkdir(parents=True, exist_ok=True)
    for informe in INFORMES:
        texto = html(informe, d, hecho)
        _sustituir(destino / f"{informe}.html", lambda t, texto=texto: t.write_text(texto, encoding="utf-8"))
    libro = libro_excel(d)
    _sustituir(destino / EXCEL, libro.save)
    datos_equipo = equipo.leer_seccion("informes")
    hechos = {**datos_equipo.get("hechos", {}), entidad.info(con).id: (hoy or date.today()).isoformat()}
    equipo.guardar_seccion("informes", {**datos_equipo, "hechos": hechos})
    return destino


def hacer_si_toca(con, carpeta_exportaciones, hoy: date | None = None) -> Path | None:
    """Al abrir CerenGEST: si en este equipo están activados y hoy no se han hecho, los rehace. Nunca en un equipo
    con acceso limitado (no tiene los datos del estudio entero)."""
    hoy = hoy or date.today()
    if not carpeta_exportaciones or not diarios_activos(con) or entidad.es_limitada(con):
        return None
    if equipo.leer_seccion("informes").get("hechos", {}).get(entidad.info(con).id) == hoy.isoformat():
        return None
    return generar(con, carpeta_exportaciones, hoy)
