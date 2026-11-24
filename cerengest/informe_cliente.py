"""Informe de estado para el cliente (P19, tarea 5; sustituye al «portal del cliente»).

Un Word (y PDF con Word) con la plantilla `estado_encargo.docx`: la fase del encargo, los pasos hechos y los
siguientes, los plazos y trámites con su estado, las próximas fechas, las entregas hechas y, **solo si se marca**
(apagado de partida), las facturas emitidas y lo pendiente de pago.

- Cada línea sale de un módulo y solo se ofrece a quien lo tiene (pasos, plazos y trámites → `obra`; fechas →
  `agenda` y `obra`; entregas → `documentos`; facturas → `contabilidad`). Antes de generarlo se ven todas con su
  casilla para quitar las que no deban salir.
- **Nunca** lleva horas, costes, márgenes, presupuestos internos, notas del bloc, notas de los pasos, del diario de
  obra ni de los trámites: no se leen.
- Se guarda en la subcarpeta «Para el cliente» del expediente (la que el estudio puede compartir por Dropbox) y se
  puede preparar un borrador de correo en Outlook con el PDF (o el Word) adjunto. Nunca se envía solo.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from . import archivo, rutas
from .terceros import DatoInvalido

SUBCARPETA = "Para el cliente"
SECCIONES = {"pasos_hechos": "Trabajos realizados", "pasos_siguientes": "Siguientes pasos",
             "plazos": "Plazos y trámites", "fechas": "Próximas fechas", "entregas": "Entregas realizadas",
             "facturas": "Facturas y pagos"}
MODULO_DE = {"pasos_hechos": "obra", "pasos_siguientes": "obra", "plazos": "obra", "fechas": "agenda",
             "entregas": "documentos", "facturas": "contabilidad"}
FASES = {"presupuesto": "Presupuesto pendiente de aceptar", "encargo": "Encargo en curso", "terminado": "Terminado",
         "rechazado": "No aceptado", "archivado": "Archivado"}
SIGUIENTES = 3
DIAS_FECHAS = 60
CLASES_CITA = ("reunion", "visita")        # de la agenda, solo las del estudio (nunca las privadas)


def _f(texto: str | None) -> str:
    return date.fromisoformat(texto[:10]).strftime("%d/%m/%Y") if texto else ""


def _eur(cent: int) -> str:
    from .documentos import euros

    return euros(cent / 100)


def lineas(con, id_expediente: str, niveles: dict, hoy: date | None = None) -> dict:
    """Lo que podría salir, por sección: [{"clave", "texto"}]. Solo las secciones de los módulos de quien lo pide."""
    from . import seguimiento

    hoy = hoy or date.today()
    e = con.execute("SELECT * FROM expedientes WHERE id = ?", (id_expediente,)).fetchone()
    if e is None:
        raise DatoInvalido("No existe ese expediente.")
    ve = {s: niveles.get(m, 0) >= 1 for s, m in MODULO_DE.items()}
    salida: dict[str, list[dict]] = {s: [] for s in SECCIONES}
    pasos = seguimiento.pasos(con, id_expediente) if ve["pasos_hechos"] else []
    for p in pasos:
        if p["hecho"]:
            salida["pasos_hechos"].append({"clave": f"paso:{p['id']}", "texto": f"{_f(p['fecha'])} · {p['texto']}"})
    for p in [p for p in pasos if not p["hecho"]][:SIGUIENTES]:
        salida["pasos_siguientes"].append({"clave": f"paso:{p['id']}", "texto": p["texto"]})
    if ve["plazos"]:
        for p in seguimiento.plazos(con, id_expediente):
            if p["estado"] == "anulado":
                continue
            salida["plazos"].append({"clave": f"plazo:{p['id']}", "texto":
                                     f"{seguimiento.CLASES_PLAZO[p['clase']]}: {p['descripcion']} · {_f(p['fecha'])}"
                                     f" · {seguimiento.ESTADOS_PLAZO[p['estado']].lower()}"})
        for t in seguimiento.tramites(con, id_expediente):
            if t["estado"] == "archivado":
                continue
            texto = f"{t['organismo']}: {t['asunto']} · {seguimiento.ESTADOS_TRAMITE[t['estado']].lower()}"
            if t["fecha_presentacion"]:
                texto += f", presentado el {_f(t['fecha_presentacion'])}"
            if t["numero_registro"]:
                texto += f" (registro {t['numero_registro']})"
            salida["plazos"].append({"clave": f"tramite:{t['id']}", "texto": texto})
    hasta = (hoy + timedelta(days=DIAS_FECHAS)).isoformat()
    if e["fecha_entrega"] and hoy.isoformat() <= e["fecha_entrega"] <= hasta and niveles.get("expedientes", 0) >= 1:
        salida["fechas"].append({"clave": "entrega", "texto": f"{_f(e['fecha_entrega'])} · Entrega prevista del trabajo"})
    if ve["fechas"]:
        marcas = ", ".join("?" for _ in CLASES_CITA)
        for a in con.execute(f"""SELECT * FROM agenda_eventos WHERE expediente_id = ? AND estado = 'pendiente'
                                 AND visibilidad = 'estudio' AND clase IN ({marcas}) AND repeticion = ''
                                 AND fecha BETWEEN ? AND ? ORDER BY fecha, hora_inicio""",
                             (id_expediente, *CLASES_CITA, hoy.isoformat(), hasta)):
            hora = f" a las {a['hora_inicio']}" if a["hora_inicio"] else ""
            salida["fechas"].append({"clave": f"agenda:{a['id']}", "texto": f"{_f(a['fecha'])}{hora} · {a['titulo']}"})
    if niveles.get("obra", 0) >= 1:
        v = con.execute("""SELECT id, proxima_visita FROM obra_diario WHERE expediente_id = ? AND clase = 'visita'
                           ORDER BY fecha DESC, creado DESC LIMIT 1""", (id_expediente,)).fetchone()
        if v and v["proxima_visita"] and hoy.isoformat() <= v["proxima_visita"] <= hasta:
            salida["fechas"].append({"clave": f"visita:{v['id']}",
                                     "texto": f"{_f(v['proxima_visita'])} · Próxima visita de obra"})
    salida["fechas"].sort(key=lambda x: x["texto"][6:10] + x["texto"][3:5] + x["texto"][:2])
    if ve["entregas"]:
        for x in con.execute("SELECT * FROM entregas WHERE expediente_id = ? ORDER BY fecha, version", (id_expediente,)):
            salida["entregas"].append({"clave": f"entrega:{x['id']}",
                                       "texto": f"{_f(x['fecha'])} · Entrega {x['version']}: {x['descripcion']}"})
    if ve["facturas"]:
        from . import operaciones as op

        for f in con.execute("""SELECT * FROM operaciones WHERE expediente_id = ? AND tipo = 'factura_emitida'
                                AND estado = 'activa' ORDER BY fecha""", (id_expediente,)).fetchall():
            pendiente = op.pendiente_de(con, f) if f["pendiente"] else 0
            texto = f"Factura {f['referencia'] or ''} del {_f(f['fecha'])}: {_eur(f['importe_cent'])}"
            texto += f" · pendiente de pago {_eur(pendiente)}" if pendiente else " · pagada"
            salida["facturas"].append({"clave": f"factura:{f['id']}", "texto": texto, "pendiente": pendiente})
    return {"fase": FASES.get(e["estado"], e["estado"]), "hechos": sum(1 for p in pasos if p["hecho"]),
            "total_pasos": len(pasos), "secciones": salida, "ve": ve}


def _elegidas(datos: dict, claves: set[str] | None, facturas: bool) -> list[dict]:
    secciones = []
    for s, titulo in SECCIONES.items():
        if s == "facturas" and not facturas:
            continue
        filas = [x for x in datos["secciones"][s] if claves is None or x["clave"] in claves]
        if filas:
            secciones.append({"titulo": titulo, "lineas": [x["texto"] for x in filas],
                              "pendiente": sum(x.get("pendiente", 0) for x in filas) if s == "facturas" else 0})
    return secciones


def generar(con, id_expediente: str, niveles: dict, *, claves: set[str] | None, facturas: bool = False,
            carpeta_plantillas, carpeta_expedientes, pdf: bool = True, hoy: date | None = None) -> list[Path]:
    """Word (y PDF) en `<expediente>/Para el cliente/AAAAMMDD_<código>_estado.docx`. `claves`: las líneas que se
    dejan (None = todas). Las facturas, solo con `facturas`."""
    from . import documentos as docs
    from . import plantillas_ejemplo

    if not (carpeta_plantillas and carpeta_expedientes):
        raise DatoInvalido("Faltan la carpeta de plantillas o la de expedientes en este equipo (Este equipo).")
    hoy = hoy or date.today()
    datos = lineas(con, id_expediente, niveles, hoy)
    plantilla = Path(carpeta_plantillas) / docs.PLANTILLA_ESTADO
    if not plantilla.exists():
        plantillas_ejemplo.crear_si_faltan(carpeta_plantillas)
    e = con.execute("SELECT codigo, titulo FROM expedientes WHERE id = ?", (id_expediente,)).fetchone()
    secciones = _elegidas(datos, claves, facturas)
    pendiente = sum(s["pendiente"] for s in secciones)
    ficha = docs.datos(con, id_expediente, hoy=hoy)
    contexto = {"estudio": ficha["estudio"], "expediente": ficha.get("expediente", {}),
                "emplazamiento": ficha.get("emplazamiento", {}), "promotor": ficha.get("promotor", {}),
                "fecha": docs.fecha_larga(hoy),
                "informe": {"fecha": docs.fecha_larga(hoy), "fase": datos["fase"],
                            "avance": (f"{datos['hechos']} de {datos['total_pasos']} pasos hechos"
                                       if datos["total_pasos"] and datos["ve"]["pasos_hechos"] else ""),
                            "secciones": secciones, "pendiente": _eur(pendiente) if pendiente else ""}}
    carpeta = rutas.dentro_de(archivo.carpeta_de(con, id_expediente, carpeta_expedientes), SUBCARPETA)
    carpeta.mkdir(parents=True, exist_ok=True)
    base, n = f"{hoy:%Y%m%d}_{archivo.nombre_seguro(e['codigo'])}_estado", 1
    while (carpeta / f"{base}.docx").exists():
        n += 1
        base = f"{hoy:%Y%m%d}_{archivo.nombre_seguro(e['codigo'])}_estado_{n}"
    docx = docs.rellenar(plantilla, contexto, carpeta / f"{base}.docx")
    archivos = [docx]
    if pdf:
        archivos.append(docs.a_pdf(docx))
    return archivos


def generados(con, id_expediente: str, carpeta_expedientes) -> list[Path]:
    """Los informes ya hechos de este expediente (en este equipo), del más reciente al más antiguo."""
    if not carpeta_expedientes:
        return []
    try:
        carpeta = rutas.dentro_de(archivo.carpeta_de(con, id_expediente, carpeta_expedientes), SUBCARPETA)
    except DatoInvalido:
        return []
    if not carpeta.is_dir():
        return []
    return sorted((p for p in carpeta.iterdir() if p.suffix.lower() in (".docx", ".pdf") and "_estado" in p.stem),
                  key=lambda p: p.name, reverse=True)


def ruta_generado(con, id_expediente: str, nombre: str, carpeta_expedientes) -> Path:
    carpeta = rutas.dentro_de(archivo.carpeta_de(con, id_expediente, carpeta_expedientes), SUBCARPETA)
    return rutas.dentro_de(carpeta, rutas.nombre_simple(nombre, frozenset({".docx", ".pdf"})))


def borrador_correo(con, id_expediente: str, adjunto: Path) -> None:
    """Borrador en Outlook para el cliente con el informe adjunto. Nunca se envía solo."""
    from . import correo

    e = con.execute("""SELECT e.codigo, e.titulo, t.nombre, t.email FROM expedientes e
                       LEFT JOIN terceros t ON t.id = e.cliente_id WHERE e.id = ?""", (id_expediente,)).fetchone()
    estudio = con.execute("SELECT valor FROM metadatos WHERE clave = 'nombre'").fetchone()
    cuerpo = (f"Hola{', ' + e['nombre'] if e['nombre'] else ''}:\n\nTe adjunto el estado de tu encargo "
              f"«{e['titulo']}» ({e['codigo']}). Si tienes cualquier duda, dímelo.\n\nUn saludo,\n"
              f"{estudio[0] if estudio else ''}")
    correo.borrador(e["email"] or "", f"{e['codigo']} · Estado de tu encargo", cuerpo, [adjunto])
