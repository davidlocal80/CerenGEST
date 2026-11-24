"""Oportunidades (P19, tarea 1): los expedientes en «presupuesto» vistos como posibles encargos.

- **Etapa calculada, no tecleada:** contacto (ni visita ni presupuesto enviado), visita (con fecha de visita),
  presupuesto enviado y en negociación (enviado y con una nota del bloc o una reunión, llamada o visita de la agenda
  posterior al envío). Se puede fijar a mano.
- **Probabilidad de partida:** la tasa de aceptación histórica de esa procedencia y ese tipo de encargo (el último
  presupuesto decidido de cada expediente, como «Estadísticas comerciales»); con menos de cinco casos, la general del
  estudio; sin ningún caso, 50 %. Se puede escribir otra.
- **Importe:** la base (sin IVA) del último presupuesto vivo (borrador o enviado). **Ponderado** = importe ×
  probabilidad, redondeado al céntimo en cada oportunidad.
- **Próxima acción:** la siguiente anotación de la agenda ligada al expediente; aviso si no la hay y si pasan más de
  30 días sin contacto.

Lo comercial pertenece al módulo `honorarios` (tabla `oportunidades`, una fila por expediente con id fijo). Solo
`guardar`, `guardar_perdida`, `rechazar` y los motivos escriben.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from .bd import ahora, id_fijo, transaccion
from .terceros import DatoInvalido

ETAPAS = {"contacto": "Contacto", "visita": "Visita", "enviado": "Presupuesto enviado",
          "negociacion": "En negociación"}
MOTIVOS_INICIALES = (("PRECIO", "Precio"), ("PLAZO", "Plazo"), ("OTRO_ESTUDIO", "Otro estudio"),
                     ("NO_SE_HACE", "No se hace la obra"), ("SIN_RESPUESTA", "Sin respuesta"), ("OTRO", "Otro"))
CASOS_MINIMOS = 5
SIN_HISTORIA = Decimal(50)
DIAS_SIN_CONTACTO = 30
CLASES_CONTACTO = ("reunion", "visita", "llamada")      # anotaciones de la agenda que cuentan como contacto
SIN_PROCEDENCIA = "Sin indicar"                         # las mismas claves que `comercial.decididos`
SIN_TIPO = "—"
CIEN = Decimal(100)
CERO = Decimal(0)


def _id(id_expediente: str) -> str:
    return id_fijo("oportunidad", id_expediente)


def _redondear(valor: Decimal) -> int:
    return int(valor.quantize(Decimal(1), rounding=ROUND_HALF_UP))


# --- Motivos de pérdida (lista editable) ---------------------------------------------------------------------------

def sembrar(con) -> None:
    """M73: la lista de partida (códigos fijos: todos los equipos crean las mismas filas)."""
    for i, (codigo, nombre) in enumerate(MOTIVOS_INICIALES, start=1):
        con.execute("INSERT OR IGNORE INTO motivos_perdida (codigo, nombre, activo, orden) VALUES (?, ?, 1, ?)",
                    (codigo, nombre, i * 10))


def motivos(con, todos: bool = False) -> list:
    return con.execute("SELECT * FROM motivos_perdida" + ("" if todos else " WHERE activo = 1")
                       + " ORDER BY orden, nombre").fetchall()


def crear_motivo(con, nombre: str) -> str:
    from .procedencias import _plano, codigo_de

    nombre = " ".join((nombre or "").split())
    if not nombre:
        raise DatoInvalido("Escribe el motivo.", campo="motivo_nuevo")
    for m in motivos(con, todos=True):
        if _plano(m["nombre"]) == _plano(nombre):
            with transaccion(con):
                con.execute("UPDATE motivos_perdida SET activo = 1 WHERE codigo = ?", (m["codigo"],))
            return m["codigo"]
    codigo = codigo_de(nombre)
    with transaccion(con):
        while con.execute("SELECT 1 FROM motivos_perdida WHERE codigo = ?", (codigo,)).fetchone():
            codigo += "_"
        orden = con.execute("SELECT COALESCE(MAX(orden), 0) + 10 FROM motivos_perdida").fetchone()[0]
        con.execute("INSERT INTO motivos_perdida (codigo, nombre, activo, orden) VALUES (?, ?, 1, ?)",
                    (codigo, nombre, orden))
    return codigo


def cambiar_motivo(con, codigo: str, *, nombre: str | None = None, activo: bool | None = None) -> None:
    if not con.execute("SELECT 1 FROM motivos_perdida WHERE codigo = ?", (codigo,)).fetchone():
        raise DatoInvalido("Ese motivo no existe.")
    with transaccion(con):
        if nombre is not None:
            nombre = " ".join(nombre.split())
            if not nombre:
                raise DatoInvalido("El nombre no puede quedar vacío.", campo=f"motivo_nombre:{codigo}")
            con.execute("UPDATE motivos_perdida SET nombre = ? WHERE codigo = ?", (nombre, codigo))
        if activo is not None:
            con.execute("UPDATE motivos_perdida SET activo = ? WHERE codigo = ?", (int(activo), codigo))


def _motivo_valido(con, codigo: str | None) -> str | None:
    codigo = (codigo or "").strip() or None
    if codigo and not con.execute("SELECT 1 FROM motivos_perdida WHERE codigo = ?", (codigo,)).fetchone():
        raise DatoInvalido("Elige el motivo de la lista.", campo="motivo_perdida")
    return codigo


# --- Lo anotado en cada oportunidad --------------------------------------------------------------------------------

def leer_pct(texto) -> Decimal | None:
    """«35», «35,5» o «35 %» → Decimal entre 0 y 100. Vacío → None."""
    texto = str(texto or "").replace("%", "").strip().replace(",", ".")
    if not texto:
        return None
    try:
        valor = Decimal(texto)
    except InvalidOperation as exc:
        raise DatoInvalido("La probabilidad es un número de 0 a 100.", campo="probabilidad") from exc
    if not CERO <= valor <= CIEN:
        raise DatoInvalido("La probabilidad va de 0 a 100.", campo="probabilidad")
    return valor


def _fecha(texto, campo: str) -> str | None:
    texto = (texto or "").strip()
    if not texto:
        return None
    try:
        return date.fromisoformat(texto).isoformat()
    except ValueError as exc:
        raise DatoInvalido("Escribe la fecha como día/mes/año.", campo=campo) from exc


def de_expediente(con, id_expediente: str):
    return con.execute("SELECT * FROM oportunidades WHERE id = ?", (_id(id_expediente),)).fetchone()


def _escribir(con, id_expediente: str, **valores) -> None:
    columnas = list(valores)
    con.execute(
        f"""INSERT INTO oportunidades (id, expediente_id, {', '.join(columnas)}, modificado)
            VALUES (?, ?, {', '.join('?' for _ in columnas)}, ?)
            ON CONFLICT (id) DO UPDATE SET {', '.join(f'{c} = excluded.{c}' for c in columnas)},
            modificado = excluded.modificado""",
        (_id(id_expediente), id_expediente, *valores.values(), ahora()))


def guardar(con, id_expediente: str, *, probabilidad=None, decision_prevista=None, etapa_fijada=None) -> None:
    """Probabilidad (vacía = la de partida), fecha prevista de la decisión y etapa fijada a mano (vacía = la
    calculada). Solo en un expediente en presupuesto."""
    e = con.execute("SELECT estado FROM expedientes WHERE id = ?", (id_expediente,)).fetchone()
    if e is None:
        raise DatoInvalido("No existe ese expediente.")
    if e["estado"] != "presupuesto":
        raise DatoInvalido("Solo un expediente en presupuesto es una oportunidad.")
    pct = leer_pct(probabilidad)
    etapa = (etapa_fijada or "").strip() or None
    if etapa and etapa not in ETAPAS:
        raise DatoInvalido("Elige la etapa de la lista.", campo="etapa_fijada")
    with transaccion(con):
        _escribir(con, id_expediente, probabilidad=str(pct) if pct is not None else None,
                  decision_prevista=_fecha(decision_prevista, "decision_prevista"), etapa_fijada=etapa)


def guardar_perdida(con, id_expediente: str, motivo: str | None, nota: str | None = None) -> None:
    """Motivo de pérdida de un expediente rechazado (también se pide al rechazar su presupuesto)."""
    e = con.execute("SELECT estado FROM expedientes WHERE id = ?", (id_expediente,)).fetchone()
    if e is None:
        raise DatoInvalido("No existe ese expediente.")
    if e["estado"] != "rechazado":
        raise DatoInvalido("El motivo de pérdida es de un expediente rechazado.")
    codigo = _motivo_valido(con, motivo)
    with transaccion(con):
        _escribir(con, id_expediente, motivo_perdida=codigo, nota_perdida=(nota or "").strip() or None)


def rechazar(con, id_presupuesto: str, fecha: str | None = None, motivo: str | None = None,
             motivo_perdida: str | None = None) -> bool:
    """Rechaza el presupuesto (como siempre) y, si con eso el expediente queda rechazado, anota el motivo de
    pérdida. Devuelve si el expediente ha quedado rechazado."""
    from . import presupuestos as pres

    codigo = _motivo_valido(con, motivo_perdida)
    with transaccion(con):
        pres.rechazar(con, id_presupuesto, fecha, motivo)
        id_e = con.execute("SELECT expediente_id FROM presupuestos WHERE id = ?", (id_presupuesto,)).fetchone()[0]
        perdido = con.execute("SELECT estado FROM expedientes WHERE id = ?", (id_e,)).fetchone()[0] == "rechazado"
        if perdido and codigo:
            _escribir(con, id_e, motivo_perdida=codigo, nota_perdida=(motivo or "").strip() or None)
    return perdido


# --- Probabilidad de partida -------------------------------------------------------------------------------------

def _pct(parte: int, total: int) -> Decimal:
    return (Decimal(parte) * CIEN / Decimal(total)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def tasas(con) -> dict:
    """Aceptados y decididos de todo el estudio, en general y por (procedencia, tipo de encargo)."""
    from . import comercial

    combinadas: dict[tuple, list[int]] = {}
    general = [0, 0]
    for p in comercial.decididos(con):
        par = combinadas.setdefault((p["procedencia"], p["tipo"]), [0, 0])
        for x in (par, general):
            x[0] += int(p["aceptado"])
            x[1] += 1
    return {"general": tuple(general), "combinadas": {k: tuple(v) for k, v in combinadas.items()}}


def partida(t: dict, procedencia: str, tipo: str) -> tuple[Decimal, str]:
    """(probabilidad de partida, de dónde sale, en llano)."""
    aceptados, decididos = t["combinadas"].get((procedencia, tipo), (0, 0))
    if decididos >= CASOS_MINIMOS:
        return _pct(aceptados, decididos), f"aceptación de «{procedencia}» en {tipo}: {aceptados} de {decididos}"
    aceptados, decididos = t["general"]
    if decididos:
        return _pct(aceptados, decididos), f"aceptación general del estudio: {aceptados} de {decididos}"
    return SIN_HISTORIA, "sin presupuestos decididos todavía: 50 %"


# --- La lista ----------------------------------------------------------------------------------------------------------

def _contactos_agenda(con, usuario: str | None, hoy: date) -> tuple[dict, dict]:
    """De la agenda, con lo que ve `usuario` (sin usuario, todo: lo usan los informes y las pruebas):
    (expediente → días pasados de reunión, llamada o visita, expediente → próxima anotación pendiente)."""
    from . import agenda

    ctx = agenda.contexto(con, usuario, hoy)
    pasados: dict[str, list[str]] = {}
    proxima: dict[str, object] = {}
    for ev in agenda._anotaciones(con, hoy - timedelta(days=730), hoy + timedelta(days=365), ctx,
                                  ver_todo=usuario is None):
        if not ev.expediente_id:
            continue
        if ev.fecha <= hoy.isoformat():
            if ev.clase in CLASES_CONTACTO:
                pasados.setdefault(ev.expediente_id, []).append(ev.fecha)
        if ev.fecha >= hoy.isoformat() and ev.estado == "pendiente":
            actual = proxima.get(ev.expediente_id)
            if actual is None or (ev.fecha, ev.hora_inicio or "") < (actual.fecha, actual.hora_inicio or ""):
                proxima[ev.expediente_id] = ev
    return pasados, proxima


def lista(con, filtro: str = "", params=(), *, hoy: date | None = None, usuario: str | None = None) -> list[dict]:
    """Las oportunidades abiertas (expedientes en presupuesto) que ve quien mira, con todo lo calculado.

    `filtro` y `params`: el alcance por expediente (`usuarios.filtro_expedientes`, sobre «e.id»)."""
    hoy = hoy or date.today()
    filas = con.execute(
        """SELECT e.id, e.codigo, e.titulo, e.procedencia, e.tipo_encargo, e.fecha_alta, e.fecha_visita,
                  e.cliente_id, t.nombre AS cliente, o.probabilidad, o.decision_prevista, o.etapa_fijada
           FROM expedientes e LEFT JOIN terceros t ON t.id = e.cliente_id
           LEFT JOIN oportunidades o ON o.expediente_id = e.id
           WHERE e.estado = 'presupuesto'""" + filtro + " ORDER BY e.codigo", list(params)).fetchall()
    if not filas:
        return []
    ids = [f["id"] for f in filas]
    marcas = ", ".join("?" for _ in ids)
    presupuestos: dict[str, list] = {}
    for p in con.execute(f"""SELECT * FROM presupuestos WHERE expediente_id IN ({marcas})
                             AND estado IN ('borrador', 'enviado') ORDER BY version DESC""", ids):
        presupuestos.setdefault(p["expediente_id"], []).append(p)
    notas: dict[str, list[str]] = {}
    for n in con.execute(f"""SELECT expediente_id, fecha FROM notas_expediente WHERE anulada = 0
                             AND expediente_id IN ({marcas})""", ids):
        notas.setdefault(n["expediente_id"], []).append(n["fecha"])
    pasados, proximas = _contactos_agenda(con, usuario, hoy)
    t = tasas(con)
    salida = []
    for f in filas:
        vivos = presupuestos.get(f["id"], [])
        ultimo = vivos[0] if vivos else None
        envios = [p["fecha_envio"] for p in vivos if p["estado"] == "enviado" and p["fecha_envio"]]
        envio = max(envios) if envios else None
        despues = [x for x in notas.get(f["id"], []) + pasados.get(f["id"], []) if x <= hoy.isoformat()]
        if envio:
            calculada = "negociacion" if any(x > envio for x in despues) else "enviado"
        else:
            calculada = "visita" if f["fecha_visita"] else "contacto"
        procedencia = f["procedencia"] or SIN_PROCEDENCIA
        tipo = (json.loads(ultimo["entrada"]).get("tipo") if ultimo else None) or f["tipo_encargo"] or SIN_TIPO
        if f["probabilidad"] is not None:
            probabilidad, origen = Decimal(f["probabilidad"]), "anotada a mano"
        else:
            probabilidad, origen = partida(t, procedencia, tipo)
        importe = ultimo["base_cent"] if ultimo else None
        contactos = [x for x in [f["fecha_alta"], f["fecha_visita"], envio, *despues] if x and x <= hoy.isoformat()]
        ultimo_contacto = max(contactos) if contactos else None
        dias = (hoy - date.fromisoformat(ultimo_contacto[:10])).days if ultimo_contacto else None
        proxima = proximas.get(f["id"])
        avisos = []
        if proxima is None:
            avisos.append("sin próxima acción")
        if dias is not None and dias > DIAS_SIN_CONTACTO:
            avisos.append(f"{dias} días sin contacto")
        salida.append({
            "id": f["id"], "codigo": f["codigo"], "titulo": f["titulo"], "cliente": f["cliente"],
            "cliente_id": f["cliente_id"], "procedencia": procedencia, "tipo": tipo,
            "etapa": f["etapa_fijada"] or calculada, "etapa_calculada": calculada, "etapa_fijada": f["etapa_fijada"],
            "presupuesto": ultimo, "fecha_envio": envio, "importe": importe,
            "probabilidad": probabilidad, "origen": origen, "probabilidad_anotada": f["probabilidad"] is not None,
            "ponderado": _redondear(Decimal(importe) * probabilidad / CIEN) if importe else 0,
            "decision_prevista": f["decision_prevista"], "ultimo_contacto": ultimo_contacto,
            "dias_sin_contacto": dias,
            "proxima": {"fecha": proxima.fecha, "hora": proxima.hora_inicio, "titulo": proxima.titulo,
                        "clase": proxima.nombre_clase} if proxima else None,
            "avisos": avisos,
        })
    return salida


def resumen(oportunidades: list[dict], hoy: date | None = None) -> dict:
    """Totales: importe, ponderado, por etapa y ponderado por mes de decisión prevista (lo pasado cuenta en el mes
    actual; sin fecha, aparte)."""
    hoy = hoy or date.today()
    mes_actual = hoy.isoformat()[:7]
    por_etapa = {k: {"etapa": k, "nombre": v, "n": 0, "importe": 0, "ponderado": 0} for k, v in ETAPAS.items()}
    por_mes: dict[str, int] = {}
    sin_fecha = 0
    for o in oportunidades:
        e = por_etapa[o["etapa"]]
        e["n"] += 1
        e["importe"] += o["importe"] or 0
        e["ponderado"] += o["ponderado"]
        if o["decision_prevista"]:
            mes = max(o["decision_prevista"][:7], mes_actual)
            por_mes[mes] = por_mes.get(mes, 0) + o["ponderado"]
        else:
            sin_fecha += o["ponderado"]
    return {"n": len(oportunidades), "importe": sum(o["importe"] or 0 for o in oportunidades),
            "ponderado": sum(o["ponderado"] for o in oportunidades), "por_etapa": list(por_etapa.values()),
            "por_mes": [{"mes": m, "ponderado": v} for m, v in sorted(por_mes.items())], "sin_fecha": sin_fecha,
            "sin_accion": sum(1 for o in oportunidades if o["proxima"] is None),
            "sin_contacto": sum(1 for o in oportunidades
                                if (o["dias_sin_contacto"] or 0) > DIAS_SIN_CONTACTO)}


# --- Pérdidas ----------------------------------------------------------------------------------------------------------

AGRUPACIONES = {"motivo": "Por motivo", "procedencia": "Por procedencia", "tipo": "Por tipo de encargo"}


def perdidas(con, filtro: str = "", params=(), anio: int | None = None) -> dict:
    """Expedientes rechazados con su motivo, procedencia y tipo (el del último presupuesto rechazado), y los
    totales por cada uno. Año: el de la respuesta de ese presupuesto."""
    filas = con.execute(
        """WITH ultimo AS (
               SELECT p.*, ROW_NUMBER() OVER (PARTITION BY p.expediente_id ORDER BY p.version DESC) AS n
               FROM presupuestos p WHERE p.estado = 'rechazado')
           SELECT e.id, e.codigo, e.titulo, t.nombre AS cliente,
                  COALESCE(e.procedencia, 'Sin indicar') AS procedencia,
                  COALESCE(json_extract(u.entrada, '$.tipo'), e.tipo_encargo, '—') AS tipo,
                  COALESCE(m.nombre, 'Sin indicar') AS motivo, o.nota_perdida, u.base_cent,
                  COALESCE(u.fecha_respuesta, substr(e.modificado, 1, 10)) AS fecha
           FROM expedientes e LEFT JOIN ultimo u ON u.expediente_id = e.id AND u.n = 1
           LEFT JOIN terceros t ON t.id = e.cliente_id
           LEFT JOIN oportunidades o ON o.expediente_id = e.id
           LEFT JOIN motivos_perdida m ON m.codigo = o.motivo_perdida
           WHERE e.estado = 'rechazado'""" + filtro + " ORDER BY fecha DESC, e.codigo DESC", list(params)).fetchall()
    anios = sorted({int(f["fecha"][:4]) for f in filas if f["fecha"]}, reverse=True)
    elegidas = [dict(f) for f in filas if anio is None or (f["fecha"] and int(f["fecha"][:4]) == anio)]
    grupos = {}
    for clave in AGRUPACIONES:
        g: dict[str, dict] = {}
        for f in elegidas:
            x = g.setdefault(f[clave], {"clave": f[clave], "n": 0, "importe": 0})
            x["n"] += 1
            x["importe"] += f["base_cent"] or 0
        grupos[clave] = sorted(g.values(), key=lambda x: (-x["n"], x["clave"]))
    return {"filas": elegidas, "anios": anios, "anio": anio, "grupos": grupos,
            "total": {"n": len(elegidas), "importe": sum(f["base_cent"] or 0 for f in elegidas)}}


# --- Para la previsión de tesorería -------------------------------------------------------------------------------

def probable(con, oportunidades: list[dict], hoy: date | None = None) -> list[dict]:
    """El ponderado de cada oportunidad repartido por los hitos de su presupuesto, con IVA, en la fecha prevista de
    cada hito si se aceptara el día de la decisión prevista (o hoy, si no la tiene o ya pasó). Los hitos sin fecha
    (los de la obra) llevan fecha None. Es solo información: nunca se suma al saldo previsto."""
    from . import hitos
    from . import presupuestos as pres

    hoy = hoy or date.today()
    salida = []
    for o in oportunidades:
        p = o["presupuesto"]
        if not p or not o["ponderado"]:
            continue
        resultado, entrada = json.loads(p["resultado"]), json.loads(p["entrada"])
        decision = date.fromisoformat(o["decision_prevista"]) if o["decision_prevista"] else hoy
        aceptacion = max(decision, hoy)
        fases = resultado.get("fases") or [{"nombre": "Encargo completo", "pct": "1"}]
        plan = hitos.plan_al_aceptar(resultado, entrada.get("hitos"), aceptacion)
        tipo_iva = Decimal(p["iva_cent"]) / Decimal(p["base_cent"]) if p["base_cent"] else Decimal("0.21")
        for f, base, h in zip(fases, pres.repartir_por_fases(o["ponderado"], fases), plan):
            total = base + _redondear(Decimal(base) * tipo_iva)
            salida.append({"expediente_id": o["id"], "codigo": o["codigo"], "hito": f["nombre"],
                           "fecha": h["fecha_prevista"], "importe": total,
                           "concepto": f"{o['codigo']} · {f['nombre']} ({str(o['probabilidad']).replace('.', ',')} %)"})
    return salida


def probable_por_meses(con, filtro: str = "", params=(), *, hoy: date | None = None,
                       usuario: str | None = None) -> dict:
    """La línea «Probable (oportunidades)» de la previsión de tesorería: lo de `probable` en los mismos seis meses
    que la previsión, más lo que cae después y lo que no tiene fecha. Aparte: no entra en ningún saldo."""
    from . import tesoreria

    hoy = hoy or date.today()
    _, meses = tesoreria._periodos(hoy)
    lineas = probable(con, lista(con, filtro, params, hoy=hoy, usuario=usuario), hoy)
    filas = [{"desde": d, "hasta": h, "lineas": [x for x in lineas if x["fecha"] and d.isoformat() <= x["fecha"]
                                                  <= h.isoformat()]} for d, h in meses]
    for f in filas:
        f["importe"] = sum(x["importe"] for x in f["lineas"])
    despues = [x for x in lineas if x["fecha"] and x["fecha"] > meses[-1][1].isoformat()]
    sin_fecha = [x for x in lineas if not x["fecha"]]
    return {"meses": filas, "despues": sum(x["importe"] for x in despues),
            "sin_fecha": sum(x["importe"] for x in sin_fecha), "sin_fecha_lineas": sin_fecha,
            "total": sum(x["importe"] for x in lineas)}
