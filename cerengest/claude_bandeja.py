"""P22: la bandeja de propuestas de Claude: ver, corregir, confirmar y descartar.

Confirmar es lo único que apunta algo, y lo hace una persona en pantalla: con la función de la pantalla de siempre,
sus mismas comprobaciones y los permisos de quien confirma, en la misma transacción que el cambio de estado de la
propuesta. Está en un módulo aparte de `claude_entrada` a propósito: nada de aquí es alcanzable desde la entrada del
puente (lo comprueba `test_la_entrada_no_usa_la_bandeja`).
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal, InvalidOperation

from . import usuarios as us
from .bd import ahora, nuevo_id, transaccion
from .claude_entrada import ACCIONES, Accion, _abiertos, _hitos_pendientes, datos_de_proforma, id_equipo
from .terceros import DatoInvalido

ESTADOS = {"pendiente": "Pendientes", "confirmada": "Confirmadas", "descartada": "Descartadas"}
DIAS_AVISO = 7                          # las propuestas no caducan; se avisa de las que llevan más sin revisar
EQUIPO_DEMO = "demo"                    # las propuestas de ejemplo de la demo: se confirman en cualquier equipo
NO_EXISTE = "Esa propuesta no existe."


def _ve(con, usuario: str | None, p) -> bool:
    """Una propuesta la ve quien tiene su módulo y, si es de un expediente, ve ese expediente."""
    return us.puede(con, usuario, p["modulo"], 1) and (p["expediente_id"] is None
                                                      or us.ve_expediente(con, usuario, p["expediente_id"]))


def _titulo(accion: Accion, d: dict) -> str:
    """Una línea para la lista, con lo propuesto."""
    def corto(texto: str) -> str:
        texto = " ".join((texto or "").split())
        return texto if len(texto) <= 90 else texto[:89] + "…"

    etiquetas = {c.nombre: dict(c.opciones) for c in accion.campos if c.clase == "opcion"}
    if accion.codigo in ("diario_obra", "nota_expediente"):
        return f"{etiquetas['clase'].get(d['clase'], d['clase'])}: {corto(d['texto'])}"
    if accion.codigo == "parte_horas":
        return f"{d['horas']} h" + (f" · {corto(d['nota'])}" if d.get("nota") else "")
    if accion.codigo == "proforma_hito":
        return f"{d['base']} € + IVA · {corto(d['concepto'])}"
    if accion.codigo == "tarea":           # P18
        return "Tarea: " + corto(d["titulo"]) + (f" · para el {d['dia_previsto']}" if d.get("dia_previsto") else "")
    return f"{etiquetas['clase'].get(d['clase'], d['clase'])}: {corto(d['titulo'])}"


def _vista(con, p, hoy: date | None = None) -> dict:
    accion = ACCIONES[p["accion"]]
    datos = json.loads(p["datos"])
    apuntado = json.loads(p["apuntado"]) if p["apuntado"] else None
    e = con.execute("SELECT codigo, titulo FROM expedientes WHERE id = ?", (p["expediente_id"],)).fetchone() \
        if p["expediente_id"] else None
    nombres = dict(con.execute("SELECT id, nombre FROM usuarios WHERE id IN (?, ?)",
                               (p["pedido_por"], p["resuelto_por"] or "")).fetchall())
    dias = ((hoy or date.today()) - date.fromisoformat(p["creado"][:10])).days
    return {**dict(p), "accion_nombre": accion.nombre, "modulo_nombre": us.MODULOS[p["modulo"]], "datos": datos,
            "apuntado": apuntado, "titulo": _titulo(accion, apuntado or datos),
            "expediente": f"{e['codigo']} · {e['titulo']}" if e else "",
            "pedido_por_nombre": nombres.get(p["pedido_por"], p["pedido_por"]),
            "resuelto_por_nombre": nombres.get(p["resuelto_por"], p["resuelto_por"]),
            "dias": dias, "vieja": p["estado"] == "pendiente" and dias > DIAS_AVISO,
            # Solo se confirma en el equipo donde se pidió: en los demás se ve (así no se apunta dos veces).
            "aqui": bool(p["equipo"]) and (p["equipo"] == id_equipo() or _de_la_demo(con, p))}


def _de_la_demo(con, p) -> bool:
    """Una propuesta de ejemplo, en la entidad de demostración (para probar la bandeja sin conectar a Claude)."""
    return p["equipo"] == EQUIPO_DEMO and con.execute(
        "SELECT 1 FROM metadatos WHERE clave = 'id' AND valor = ?", (EQUIPO_DEMO,)).fetchone() is not None


def proponer_ejemplos(con, usuario: str = "david") -> None:
    """Dos propuestas pendientes para la demo: una visita de obra y la proforma de un hito."""
    def id_de(codigo):
        fila = con.execute("SELECT id FROM expedientes WHERE codigo = ?", (codigo,)).fetchone()
        return fila[0] if fila else None

    ejemplos = []
    if e1 := id_de("E26_001"):
        ejemplos.append(("diario_obra", e1, "apunta la visita de hoy a la obra de Ogíjares: se ha hormigonado el forjado",
                         {"clase": "visita", "fecha": date.today().isoformat(), "asistentes": "",
                          "texto": "Visita de obra. Se ha hormigonado el forjado de planta primera; el encargado "
                                   "confirma el desencofrado para dentro de tres semanas.", "proxima_visita": ""}))
    if e4 := id_de("E26_004"):
        hitos = _hitos_pendientes(con, e4)
        if len(hitos) > 1:
            ejemplos.append(("proforma_hito", e4, "prepara la proforma del proyecto básico de la vivienda de La Granja",
                             datos_de_proforma(con, e4, hitos[1]["id"])))
    with transaccion(con):
        for accion, id_e, peticion, datos in ejemplos:
            con.execute(
                "INSERT INTO claude_propuestas (id, accion, modulo, expediente_id, datos, peticion, pedido_por, equipo,"
                " creado) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (nuevo_id(), accion, ACCIONES[accion].modulo, id_e, json.dumps(datos, ensure_ascii=False, sort_keys=True),
                 peticion, usuario, EQUIPO_DEMO, ahora()))


def lista(con, usuario: str | None, estado: str = "pendiente") -> list[dict]:
    if estado not in ESTADOS:
        estado = "pendiente"
    orden = "creado" if estado == "pendiente" else "resuelto DESC"
    filas = con.execute(f"SELECT * FROM claude_propuestas WHERE estado = ? ORDER BY {orden} LIMIT 300", (estado,))
    return [_vista(con, p) for p in filas.fetchall() if _ve(con, usuario, p)]


def resumen(con, usuario: str | None) -> dict:
    """Para el aviso de Inicio: cuántas esperan (de las que ve ese usuario y se confirman en este equipo; las
    pedidas en otro equipo se avisan allí) y cuántas llevan más de siete días."""
    vistas = [p for p in lista(con, usuario) if p["aqui"]] if us.puede(con, usuario, "claude", 1) else []
    return {"pendientes": len(vistas), "viejas": sum(1 for p in vistas if p["vieja"])}


def obtener(con, id_propuesta: str, usuario: str | None) -> dict:
    p = con.execute("SELECT * FROM claude_propuestas WHERE id = ?", (id_propuesta,)).fetchone()
    if p is None or not _ve(con, usuario, p):
        raise DatoInvalido(NO_EXISTE)       # el mismo mensaje exista o no: lo que no se ve, no existe
    return _vista(con, p)


def opciones_de_destino(con, usuario: str | None, p: dict) -> dict:
    """Lo que se puede elegir al corregir: los expedientes abiertos que ve quien confirma (y el propuesto) y, para
    las horas, las actividades."""
    abiertos = [(e["id"], f"{e['codigo']} · {e['titulo']}") for e in _abiertos(con, usuario)]
    for id_e in (p["expediente_id"], (p["apuntado"] or {}).get("expediente_id")):      # aunque ya no esté abierto
        if id_e and id_e not in dict(abiertos):
            e = con.execute("SELECT codigo, titulo FROM expedientes WHERE id = ?", (id_e,)).fetchone()
            abiertos.insert(0, (id_e, f"{e['codigo']} · {e['titulo']}" if e else id_e))
    actividades = [(a["codigo"], a["descripcion"]) for a in con.execute(
        "SELECT codigo, descripcion FROM actividades WHERE activo = 1 ORDER BY codigo")] \
        if p["accion"] == "parte_horas" else []
    return {"expedientes": abiertos, "actividades": actividades, "clase": ACCIONES[p["accion"]].expediente}


def _pendiente_y_de_aqui(con, id_propuesta: str, usuario: str | None) -> dict:
    p = obtener(con, id_propuesta, usuario)
    if p["estado"] != "pendiente":
        raise DatoInvalido("Esa propuesta ya está confirmada o descartada.")
    if not p["aqui"]:
        raise DatoInvalido("Esta propuesta se pidió en otro equipo: se confirma o se descarta allí.")
    return p


def _resolver(con, p: dict, usuario: str, estado: str, **mas) -> None:
    columnas = {"estado": estado, "resuelto_por": usuario, "resuelto": ahora(), **mas}
    con.execute(f"UPDATE claude_propuestas SET {', '.join(f'{c} = ?' for c in columnas)} WHERE id = ?",
                [*columnas.values(), p["id"]])


def descartar(con, id_propuesta: str, usuario: str | None) -> None:
    """No se apunta nada y la propuesta queda, descartada, con quién lo hizo (no se borra)."""
    p = _pendiente_y_de_aqui(con, id_propuesta, usuario)
    if not us.puede(con, usuario, p["modulo"], 2):
        raise DatoInvalido(f"No tienes permiso para apuntar en «{p['modulo_nombre']}»: no puedes descartarla.")
    with transaccion(con):
        _resolver(con, p, usuario, "descartada")


def _corregido(accion: Accion, datos: dict, cambios: dict | None) -> dict:
    """Los datos que se van a apuntar: los propuestos, con lo que la persona haya corregido en el formulario."""
    final = dict(datos)
    for campo in accion.campos:
        if cambios is not None and campo.nombre in cambios:
            final[campo.nombre] = str(cambios[campo.nombre] or "").strip()
        if campo.clase == "opcion" and final.get(campo.nombre) not in dict(campo.opciones):
            raise DatoInvalido(f"Elige «{campo.etiqueta}».", campo=campo.nombre)
    return final


def _numero(texto: str, campo: str, etiqueta: str) -> Decimal:
    try:
        return Decimal((texto or "0").replace("%", "").strip().replace(",", ".") or "0")
    except InvalidOperation as exc:
        raise DatoInvalido(f"«{etiqueta}» no es un número.", campo=campo) from exc


def _apuntar_diario(con, usuario, d, id_expediente, entorno):
    from . import obra, visitas_movil

    comunes = dict(texto=d["texto"], fecha=d["fecha"], asistentes=d["asistentes"], proxima_visita=d["proxima_visita"])
    nombres = [n for n in entorno.get("adjuntos") or () if n]
    if nombres:
        # Fotos y notas de voz de «Entrada/Visitas», elegidas por la persona al confirmar: como «Visitas desde el
        # móvil». Claude no las ve ni las elige.
        if d["clase"] != "visita":
            raise DatoInvalido("Las fotos y notas de voz de la entrada solo se adjuntan a una visita.", campo="clase")
        hecho = visitas_movil.recoger(con, id_expediente, entorno.get("carpeta_documentos"),
                                      entorno.get("carpeta_recibidos"), nombres, **comunes)
        return "obra_diario", hecho["entrada"], [f"«{n}» está en el diario, pero no se ha podido apartar de la carpeta "
                                                 "de entrada: quítalo a mano." for n in hecho["sin_mover"]]
    return "obra_diario", obra.anotar(con, id_expediente, clase=d["clase"],
                                      carpeta_expedientes=entorno.get("carpeta_documentos"), **comunes), []


def _apuntar_horas(con, usuario, d, id_expediente, entorno):
    from . import horas

    # Como la pantalla de horas: quien solo ve sus expedientes solo apunta sus propias horas.
    propia = us.persona_de(con, usuario)
    if us.expedientes_visibles(con, usuario) is not None and (propia is None or propia["id"] != d["persona_id"]):
        raise DatoInvalido("Estas horas son de otra persona: las confirma ella o un socio.")
    actividad = None if id_expediente else (d["destino"][2:] or None)
    tipo = d["tipo"] if id_expediente else "GESTION"
    return "partes_horas", horas.registrar(con, d["fecha"], d["persona_id"], d["horas"], expediente_id=id_expediente,
                                           actividad=actividad, tipo=tipo, nota=d["nota"] or None), []


def _apuntar_nota(con, usuario, d, id_expediente, entorno):
    from . import notas

    return "notas_expediente", notas.crear(con, id_expediente, fecha=d["fecha"], clase=d["clase"], texto=d["texto"]), []


def _apuntar_proforma(con, usuario, d, id_expediente, entorno):
    """Como el formulario de la proforma abierto desde su hito. Queda como cualquier proforma: pendiente de factura."""
    from . import proformas
    from .expedientes import leer_numero

    try:
        base = leer_numero(d["base"]) * 100
    except (InvalidOperation, ValueError) as exc:
        raise DatoInvalido(f"«{d['base']}» no es un importe válido.", campo="base") from exc
    if base != base.to_integral_value():
        raise DatoInvalido(f"El importe {d['base']} tiene más de dos decimales.", campo="base")
    return "proformas", proformas.crear(
        con, id_expediente, concepto=d["concepto"], base_cent=int(base),
        iva_pct=_numero(d["iva_pct"], "iva_pct", "IVA"), hito_id=d["hito_id"], fecha=d["fecha"] or None,
        notas=d["notas"].strip() or None, ret_pct=_numero(d["ret_pct"], "ret_pct", "Retención"),
        pedido=d["pedido"]), []


def _apuntar_agenda(con, usuario, d, id_expediente, entorno):
    from . import agenda, agenda_anotaciones

    ctx = agenda.contexto(con, usuario)
    datos = {k: d[k] for k in ("clase", "titulo", "fecha", "hora_inicio", "hora_fin", "lugar", "nota", "aviso_dias",
                               "visibilidad")}
    # Como la anotación nueva de la pantalla: quien la apunta figura como participante.
    id_evento = agenda_anotaciones.guardar(
        con, {**datos, "expediente_id": id_expediente or "", "participantes": [ctx.persona] if ctx.persona else []}, ctx)
    return "agenda_eventos", id_evento, agenda_anotaciones.avisos_al_guardar(con, id_evento)


def _apuntar_tarea(con, usuario, d, id_expediente, entorno):
    """P18: como el alta de la pantalla de tareas."""
    from . import tareas

    if not id_expediente and us.expedientes_visibles(con, usuario) is not None:
        raise DatoInvalido("Elige uno de tus expedientes.", campo="destino")
    return "tareas", tareas.crear(con, d["titulo"], detalle=d["detalle"] or None, expediente_id=id_expediente,
                                  persona_id=d.get("persona_id") or None, vence=d["vence"] or None,
                                  dia_previsto=d["dia_previsto"] or None, horas_previstas=d["horas_previstas"] or None,
                                  prioridad=d["prioridad"]), []


_APUNTAR = {"diario_obra": _apuntar_diario, "parte_horas": _apuntar_horas, "nota_expediente": _apuntar_nota,
            "proforma_hito": _apuntar_proforma, "anotacion_agenda": _apuntar_agenda, "tarea": _apuntar_tarea}


def confirmar(con, id_propuesta: str, usuario: str | None, cambios: dict | None = None, **entorno) -> dict:
    """Apunta lo propuesto (con lo corregido en `cambios`) y deja la propuesta confirmada, con quién lo hizo y qué
    apunte salió. Si la función de siempre rechaza algo, no cambia nada y la propuesta sigue pendiente.

    `cambios` son los campos del formulario; `cambios['destino']` es el expediente («e:<id>») o la actividad
    («a:<código>») elegidos. `entorno`: carpetas de este equipo y, en una visita, los adjuntos elegidos."""
    p = _pendiente_y_de_aqui(con, id_propuesta, usuario)
    accion = ACCIONES[p["accion"]]
    if not us.puede(con, usuario, accion.modulo, 2):
        raise DatoInvalido(f"No tienes permiso para apuntar en «{p['modulo_nombre']}»: no puedes confirmarla.")
    final = _corregido(accion, p["datos"], cambios)
    # El destino: el propuesto, o el que elija quien confirma entre los que ve.
    if cambios is not None and "destino" in cambios:
        destino = str(cambios["destino"] or "").strip()           # vacío: sin expediente (si la acción lo admite)
    else:
        destino = f"e:{p['expediente_id']}" if p["expediente_id"] else p["datos"].get("destino", "")
    id_expediente = destino[2:] if destino.startswith("e:") else None
    if id_expediente and (not con.execute("SELECT 1 FROM expedientes WHERE id = ?", (id_expediente,)).fetchone()
                          or not us.ve_expediente(con, usuario, id_expediente)):
        raise DatoInvalido("Ese expediente no existe.", campo="destino")
    if accion.expediente == "si" and not id_expediente:
        raise DatoInvalido("Elige el expediente.", campo="destino")
    if accion.codigo == "parte_horas":
        if not id_expediente and not destino.startswith("a:"):
            raise DatoInvalido("Elige el expediente o la actividad de las horas.", campo="destino")
        final["destino"] = destino
    with transaccion(con):
        tabla, id_creado, avisos = _APUNTAR[accion.codigo](con, usuario, final, id_expediente, entorno)
        corregido = final != p["datos"] or (id_expediente or None) != p["expediente_id"]
        _resolver(con, p, usuario, "confirmada", tabla_creada=tabla, id_creado=id_creado,
                  apuntado=json.dumps({**final, "expediente_id": id_expediente}, ensure_ascii=False, sort_keys=True)
                  if corregido else None)
    return {"tabla": tabla, "id": id_creado, "expediente_id": id_expediente, "avisos": avisos, "corregido": corregido}
