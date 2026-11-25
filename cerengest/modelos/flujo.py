"""Lista de modelos y flujo: borrador, autorizar, fichero, presentado y rectificar."""

from __future__ import annotations

import json
import re
from dataclasses import asdict
from datetime import date
from .. import operaciones as op
from ..bd import ahora, nuevo_id, transaccion, usuario_actual
from ..terceros import DatoInvalido
from .comun import Borrador, PERIODOS, vigente
from .modelo_111 import _borrador_111, _fichero_111
from .modelo_130 import _borrador_130, _fichero_130
from .modelo_184 import _borrador_184, _fichero_184
from .modelo_190 import _borrador_190, _fichero_190, _numero_declaracion
from .modelo_303 import _borrador_303, _fichero_303
from .modelo_347 import _borrador_347, _fichero_347
from .modelo_349 import _borrador_349, _fichero_349
from .modelo_390 import _borrador_390, _fichero_390


MODELOS = {
    "303": {"nombre": "IVA trimestral", "borrador": _borrador_303, "fichero": _fichero_303, "pago": "impuesto_303",
            "periodos": PERIODOS},
    "111": {"nombre": "Retenciones a profesionales", "borrador": _borrador_111, "fichero": _fichero_111,
            "pago": "impuesto_111", "periodos": PERIODOS},
    "349": {"nombre": "Operaciones intracomunitarias", "borrador": _borrador_349, "fichero": _fichero_349, "pago": None,
            "periodos": PERIODOS},
    "390": {"nombre": "IVA: resumen anual", "borrador": _borrador_390, "fichero": _fichero_390, "pago": None,
            "periodos": ("0A",)},
    "190": {"nombre": "Retenciones: resumen anual", "borrador": _borrador_190, "fichero": _fichero_190, "pago": None,
            "periodos": ("0A",)},
    "184": {"nombre": "Atribución de rentas (comunidad de bienes)", "borrador": _borrador_184, "fichero": _fichero_184,
            "pago": None, "periodos": ("0A",), "solo": "comunidad"},
    # P15: el 130 es de cada persona, en su entidad.
    "130": {"nombre": "Pago fraccionado del IRPF", "borrador": _borrador_130, "fichero": _fichero_130,
            "pago": "impuesto_130",
            "periodos": PERIODOS, "solo": "persona"},
    "347": {"nombre": "Operaciones con terceros", "borrador": _borrador_347,
            "fichero": _fichero_347, "pago": None, "periodos": ("0A",)},
}


# --- Flujo: borrador → autorizar → fichero → presentado --------------------------------------------

def _modelo(modelo: str):
    if modelo not in MODELOS:
        raise DatoInvalido("Modelo desconocido.")
    return MODELOS[modelo]


def modelos_de(con) -> dict:
    """Los modelos de esta entidad (P15): el 184 es de la comunidad y el 130, de cada persona. Una pareja o familia
    (P25) no tiene ninguno."""
    if op.es_grupo(con):
        return {}
    clase = "persona" if op.es_persona(con) else "comunidad"
    return {k: m for k, m in MODELOS.items() if m.get("solo", clase) == clase}


def _de_esta_entidad(con, modelo: str) -> None:
    solo = _modelo(modelo).get("solo")
    if solo and modelo not in modelos_de(con):
        raise DatoInvalido("El modelo 130 lo presenta cada socio: se prepara en la entidad de cada persona, no en "
                           "la comunidad." if solo == "persona" else
                           f"El modelo {modelo} es de la comunidad de bienes: se prepara en su entidad.")


def _periodo(modelo: str, ejercicio, periodo) -> tuple[int, str]:
    try:
        ejercicio = int(ejercicio)
    except (TypeError, ValueError) as exc:
        raise DatoInvalido("Ejercicio no válido.") from exc
    if periodo not in _modelo(modelo)["periodos"]:
        raise DatoInvalido("Periodo no válido.")
    return ejercicio, periodo


def borrador(con, modelo: str, ejercicio, periodo: str) -> Borrador:
    ejercicio, periodo = _periodo(modelo, ejercicio, periodo)
    _de_esta_entidad(con, modelo)
    b = _modelo(modelo)["borrador"](con, ejercicio, periodo)
    abierta = con.execute("SELECT * FROM presentaciones WHERE modelo = ? AND ejercicio = ? AND periodo = ?"
                          " AND estado = 'presentado' AND abierta = 1", (modelo, ejercicio, periodo)).fetchone()
    if abierta is not None:
        _como_rectificativa(b, abierta)
    return b


def _como_rectificativa(b: Borrador, anterior) -> None:
    """El borrador corrige una declaración presentada: rectificativa (303), complementaria (111) o sustitutiva."""
    d = json.loads(anterior["datos"])
    b.rectificativa = {"id": anterior["id"], "justificante": anterior["justificante"],
                       "numero": d["opciones"].get("numero") or "", "motivo": anterior["motivo_rectificacion"] or ""}
    c, previo = b.casillas, d["casillas"]
    if c == previo and b.registros == d["registros"]:
        b._c("error", "No hay nada que rectificar: los datos son los mismos que los presentados. Corrige lo que haga "
                      "falta o cancela la rectificación.")
        b.titulo = f"{b.titulo} · abierto para rectificar"
        return
    if b.modelo == "303":
        c["70"] = max(previo["71"], 0)                      # lo ya ingresado con la declaración anterior
        c["71"] = c["69"] - c["70"]
        b.tipos_declaracion = ([("U", "Domiciliar el pago de la diferencia"), ("I", "Ingreso de la diferencia")]
                               if c["71"] > 0 else [])
        if c["71"] <= 0:
            b._c("error", "La rectificación no sale a ingresar: las que salen a devolver o a compensar aún no están "
                          "disponibles en CerenGEST (consúltalo con la asesoría).")
        b.secciones[-1]["filas"] = [f for f in b.secciones[-1]["filas"] if f[0] != "71"] + [
            ("70", "Resultados a ingresar de autoliquidaciones anteriores del periodo", c["70"]),
            ("71", "Resultado de la rectificativa", c["71"])]
    elif b.modelo == "111":
        c["29"] = previo["30"]
        c["30"] = c["28"] - c["29"]
        b.tipos_declaracion = ([("U", "Domiciliar el pago de la diferencia"), ("I", "Ingreso de la diferencia")]
                               if c["30"] > 0 else [])
        if c["30"] <= 0:
            b._c("error", "La complementaria no sale a ingresar: si sobran retenciones declaradas, consúltalo con la asesoría.")
        b.secciones[-1]["filas"] = [("28", "Suma de retenciones e ingresos a cuenta", c["28"]),
                                    ("29", "Resultado de anteriores declaraciones", c["29"]),
                                    ("30", "Resultado a ingresar", c["30"])]
    elif b.modelo == "130":
        # complementaria: solo cuando sale a ingresar más que la presentada
        c["18"] = max(previo["19"], 0)
        c["19"] = c["17"] - c["18"]
        b.tipos_declaracion = [("U", "Domiciliar el pago de la diferencia"), ("I", "Ingreso de la diferencia")] \
            if c["19"] > 0 else []
        if c["19"] <= 0:
            b._c("error", "La complementaria no sale a ingresar: si lo presentado era de más, se pide la rectificación "
                          "en la sede de la AEAT (consúltalo con la asesoría).")
        for seccion in b.secciones:
            seccion["filas"] = [(k, t, c[k]) if k in ("18", "19") else (k, t, v) for k, t, v in seccion["filas"]]
    nombre = {"303": "rectificativa", "111": "complementaria", "130": "complementaria"}.get(b.modelo, "sustitutiva")
    b.titulo = f"{b.titulo} · {nombre} de la {anterior['justificante']}"
    b._c("aviso", f"Es una declaración {nombre}: corrige la presentada el {anterior['presentado_en']} "
                  f"(justificante {anterior['justificante']}). Motivo: {b.rectificativa['motivo'] or '—'}.")


def abrir_rectificacion(con, id_p: str, motivo: str, usuario: str | None = None) -> None:
    """Abre a propósito una declaración presentada para corregirla: su periodo deja de estar bloqueado."""
    p = obtener(con, id_p)
    if p["estado"] != "presentado":
        raise DatoInvalido("Solo se rectifica una declaración presentada.")
    if json.loads(p["datos"]).get("anterior"):
        raise DatoInvalido("Se presentó fuera de CerenGEST: rectifícala en la sede de la AEAT y, si cambia lo "
                           "pendiente de compensar, anótalo en el 303 siguiente.")
    if p["abierta"]:
        raise DatoInvalido("Ya está abierta para rectificar.")
    if not (motivo or "").strip():
        raise DatoInvalido("Escribe el motivo de la rectificación (queda anotado).")
    with transaccion(con):
        con.execute("UPDATE presentaciones SET abierta = 1, motivo_rectificacion = ? WHERE id = ?",
                    (motivo.strip(), id_p))


def cancelar_rectificacion(con, id_p: str) -> None:
    """Vuelve a cerrar la declaración presentada sin rectificarla (si no ha cambiado nada)."""
    p = obtener(con, id_p)
    if not p["abierta"]:
        raise DatoInvalido("No está abierta para rectificar.")
    actual = _modelo(p["modelo"])["borrador"](con, p["ejercicio"], p["periodo"])
    if p["modelo"] == "130":       # la presentada no llevaba la casilla 18 de la complementaria: se compara igual
        actual.casillas = {**actual.casillas, "18": json.loads(p["datos"])["casillas"].get("18", 0)}
        actual.casillas["19"] = actual.casillas["17"] - actual.casillas["18"]
    if actual.casillas != json.loads(p["datos"])["casillas"] or actual.registros != json.loads(p["datos"])["registros"]:
        raise DatoInvalido("Los datos ya no son los presentados: presenta la rectificativa o deshaz los cambios.")
    with transaccion(con):
        con.execute("UPDATE presentaciones SET abierta = 0 WHERE id = ?", (id_p,))
        con.execute("UPDATE presentaciones SET estado = 'sustituido' WHERE rectifica_a = ? AND estado = 'autorizado'",
                    (id_p,))




def autorizar(con, modelo: str, ejercicio, periodo: str, tipo: str, iban: str | None = None,
              usuario: str | None = None) -> str:
    b = borrador(con, modelo, ejercicio, periodo)
    if b.errores():
        raise DatoInvalido("No se puede autorizar: " + " ".join(b.errores()))
    if tipo not in [k for k, _ in b.tipos_declaracion]:
        raise DatoInvalido("Elige cómo se paga o qué se hace con el resultado.")
    iban = re.sub(r"\s", "", iban or "").upper() or None
    if tipo in ("U", "D") and not (iban and re.fullmatch(r"[A-Z]{2}\d{2}[0-9A-Z]{10,30}", iban)):
        raise DatoInvalido("Para domiciliar o pedir la devolución hace falta el IBAN de la cuenta.")
    previa = vigente(con, modelo, b.ejercicio, b.periodo)
    if previa and previa["estado"] == "presentado" and not previa["abierta"]:
        raise DatoInvalido("Ese modelo ya está presentado. Para corregirlo, ábrelo para rectificar.")
    if b.rectificativa and b.casillas == json.loads(previa["datos"])["casillas"] \
            and b.registros == json.loads(previa["datos"])["registros"]:
        raise DatoInvalido("No hay nada que rectificar: los datos son los mismos que los presentados.")
    opciones = {"tipo": tipo, "iban": iban if tipo in ("U", "D") else None}
    if modelo in ("349", "190", "184", "347"):    # número identificativo de la declaración (13 cifras)
        opciones["numero"] = _numero_declaracion(con, modelo, b.ejercicio)
    if modelo == "390" and not b.identificacion.get("iae"):
        raise DatoInvalido("Falta el epígrafe del IAE.")
    datos = {**asdict(b), "opciones": opciones, "huella": b.huella()}
    id_p = nuevo_id()
    with transaccion(con):
        con.execute("UPDATE presentaciones SET estado = 'sustituido' WHERE modelo = ? AND ejercicio = ? AND periodo = ?"
                    " AND estado = 'autorizado'", (modelo, b.ejercicio, b.periodo))
        con.execute("INSERT INTO presentaciones (id, modelo, ejercicio, periodo, desde, hasta, cuentas, estado, datos,"
                    " huella, autorizado_por, autorizado_en, rectifica_a) VALUES (?,?,?,?,?,?,?,'autorizado',?,?,?,?,?)",
                    (id_p, modelo, b.ejercicio, b.periodo, b.desde, b.hasta, b.cuentas,
                     json.dumps(datos, ensure_ascii=False), b.huella(), usuario or usuario_actual.get(), ahora(),
                     b.rectificativa.get("id")))
    return id_p


def obtener(con, id_p: str):
    p = con.execute("SELECT * FROM presentaciones WHERE id = ?", (id_p,)).fetchone()
    if p is None:
        raise DatoInvalido("No existe esa presentación.")
    return p


def ha_cambiado(con, p) -> bool:
    """Los datos de la contabilidad ya no son los que se autorizaron."""
    return borrador(con, p["modelo"], p["ejercicio"], p["periodo"]).huella() != p["huella"]


def fichero(con, id_p: str) -> tuple[str, bytes]:
    """El fichero para la sede, hecho solo con la copia autorizada."""
    p = obtener(con, id_p)
    if p["estado"] == "sustituido":
        raise DatoInvalido("Esa autorización se ha sustituido por otra más reciente.")
    if p["estado"] == "autorizado" and ha_cambiado(con, p):
        raise DatoInvalido("Los datos han cambiado desde que se autorizó: revisa el borrador y vuelve a autorizarlo.")
    if _modelo(p["modelo"])["fichero"] is None:
        raise DatoInvalido(f"El modelo {p['modelo']} no tiene fichero: sus casillas se copian en el formulario de la "
                           "sede de la AEAT.")
    texto = _modelo(p["modelo"])["fichero"](json.loads(p["datos"]))
    return f"{p['modelo']}_{p['ejercicio']}_{p['periodo']}.txt", texto.encode("latin-1")


def registrar_presentacion(con, id_p: str, justificante: str, fecha: str, banco: str | None = None,
                           usuario: str | None = None) -> str | None:
    """Anota que está presentado: apunta el pago o la compensación y bloquea el periodo."""
    p = obtener(con, id_p)
    if p["estado"] != "autorizado":
        raise DatoInvalido("Solo se registra la presentación de un modelo autorizado.")
    if ha_cambiado(con, p):
        raise DatoInvalido("Los datos han cambiado desde que se autorizó: vuelve a autorizarlo antes de presentarlo.")
    justificante = re.sub(r"\s", "", justificante or "")
    if not re.fullmatch(r"\d{13}", justificante):
        raise DatoInvalido("El número de justificante de la AEAT tiene 13 cifras.")
    try:
        date.fromisoformat(fecha)
    except (TypeError, ValueError) as exc:
        raise DatoInvalido("Fecha de presentación no válida.") from exc
    if fecha <= p["hasta"]:
        raise DatoInvalido("La fecha de presentación es anterior al final del periodo declarado.")
    d = json.loads(p["datos"])
    pago = _modelo(p["modelo"])["pago"]
    id_op = None
    rect = d.get("rectificativa") or {}
    with transaccion(con):
        if rect:
            # Rectificativa o complementaria: se paga la diferencia; la anterior queda sustituida y el periodo
            # se vuelve a cerrar con esta.
            if pago:
                datos_pago = {"fecha": fecha, "trimestre": f"{p['ejercicio']}-{p['periodo']}",
                              "banco": banco or _primer_banco(con), "rectificativa": "1"}
                if pago == "impuesto_130":
                    datos_pago["importe"] = op._eur(d["casillas"]["19"])
                id_op = op.apuntar(con, pago, datos_pago, usuario)
            con.execute("UPDATE presentaciones SET estado = 'sustituido', abierta = 0 WHERE id = ?", (rect["id"],))
            con.execute("UPDATE presentaciones SET estado = 'presentado', justificante = ?, presentado_en = ?,"
                        " operacion_id = ? WHERE id = ?", (justificante, fecha, id_op, id_p))
            return id_op
        if pago == "impuesto_303" and any(v for k, v in d["casillas"].items() if k in ("27", "45")):
            datos_pago = {"fecha": fecha, "trimestre": f"{p['ejercicio']}-{p['periodo']}",
                          "banco": banco or _primer_banco(con), "compensar": op._eur(d["casillas"]["78"]),
                          "negativo": "devolver" if d["opciones"]["tipo"] == "D" else "compensar"}
            plan = op.preparar(con, "impuesto_303", datos_pago)
            if plan.importe_cent != max(d["casillas"]["71"], 0):
                raise DatoInvalido(f"El pago calculado con las cuentas ({op._eur(plan.importe_cent)} €) no coincide con "
                                   f"la casilla 71 ({op._eur(d['casillas']['71'])} €): revisa los asientos manuales de IVA.")
            id_op = op.apuntar(con, "impuesto_303", datos_pago, usuario)
        elif pago == "impuesto_111" and d["casillas"]["28"]:
            id_op = op.apuntar(con, "impuesto_111", {"fecha": fecha, "trimestre": f"{p['ejercicio']}-{p['periodo']}",
                                                     "banco": banco or _primer_banco(con)}, usuario)
        elif pago == "impuesto_130" and d["casillas"]["19"] > 0:
            id_op = op.apuntar(con, "impuesto_130", {"fecha": fecha, "trimestre": f"{p['ejercicio']}-{p['periodo']}",
                                                     "banco": banco or _primer_banco(con),
                                                     "importe": op._eur(d["casillas"]["19"])}, usuario)
        con.execute("UPDATE presentaciones SET estado = 'presentado', justificante = ?, presentado_en = ?,"
                    " operacion_id = ? WHERE id = ?", (justificante, fecha, id_op, id_p))
    return id_op


def registrar_anterior(con, modelo: str, ejercicio, periodo: str, justificante: str, fecha: str, resultado: str,
                       a_compensar: str | None = None, usuario: str | None = None) -> str:
    """P7: un modelo presentado fuera de CerenGEST (los de 2025 y los de 2026 hasta la puesta en marcha).

    Queda como «presentado»: bloquea sus cuentas en ese periodo y, en el 303, lo que quedó a compensar alimenta
    el 303 siguiente y el 390. No genera fichero ni asiento de pago (ya están en la contabilidad migrada).
    """
    ejercicio, periodo = _periodo(modelo, ejercicio, periodo)
    _de_esta_entidad(con, modelo)
    previa = vigente(con, modelo, ejercicio, periodo)
    if previa is not None and previa["estado"] == "presentado":
        raise DatoInvalido("Ese modelo ya está registrado como presentado.")
    justificante = re.sub(r"\s", "", justificante or "")
    if not re.fullmatch(r"\d{13}", justificante):
        raise DatoInvalido("El número de justificante de la AEAT tiene 13 cifras.", campo="justificante")
    b = _modelo(modelo)["borrador"](con, ejercicio, periodo)
    try:
        date.fromisoformat(fecha)
    except (TypeError, ValueError) as exc:
        raise DatoInvalido("Fecha de presentación no válida.", campo="fecha") from exc
    if fecha <= b.hasta:
        raise DatoInvalido("La fecha de presentación es anterior al final del periodo declarado.", campo="fecha")
    from ..contabilidad import a_centimos

    importe = a_centimos(resultado or "0")
    compensar = a_centimos(a_compensar or "0") if modelo == "303" else 0
    if compensar < 0:
        raise DatoInvalido("Lo pendiente de compensar no puede ser negativo.", campo="a_compensar")
    filas = [("", "Resultado de la declaración", importe)]
    if modelo == "303":
        filas.append(("87", "Cuotas a compensar pendientes para periodos posteriores", compensar))
    datos = {**asdict(b), "anterior": True, "casillas": {"resultado": importe, "87": compensar},
             "registros": [], "comprobaciones": [],
             "secciones": [{"titulo": "Presentado fuera de CerenGEST", "filas": filas}],
             "opciones": {"tipo": "C" if compensar else ("I" if importe > 0 else "N")}}
    id_p = nuevo_id()
    with transaccion(con):
        con.execute("UPDATE presentaciones SET estado = 'sustituido' WHERE modelo = ? AND ejercicio = ? AND periodo = ?"
                    " AND estado = 'autorizado'", (modelo, ejercicio, periodo))
        con.execute("INSERT INTO presentaciones (id, modelo, ejercicio, periodo, desde, hasta, cuentas, estado, datos,"
                    " huella, autorizado_por, autorizado_en, justificante, presentado_en, notas)"
                    " VALUES (?,?,?,?,?,?,?,'presentado',?,?,?,?,?,?,?)",
                    (id_p, modelo, ejercicio, periodo, b.desde, b.hasta, b.cuentas, json.dumps(datos, ensure_ascii=False),
                     "anterior", usuario or usuario_actual.get(), ahora(), justificante, fecha,
                     "Presentado fuera de CerenGEST"))
    return id_p


def _primer_banco(con) -> str:
    b = op.bolsas(con, "banco")
    if not b:
        raise DatoInvalido("No hay ningún banco dado de alta.")
    return b[0]["codigo"]


def resumen(con, ejercicio: int) -> list[dict]:
    """Estado de cada modelo y trimestre del año, para la pantalla de modelos."""
    filas = []
    for modelo, m in modelos_de(con).items():
        for periodo in m["periodos"]:
            p = vigente(con, modelo, ejercicio, periodo)
            estado = "sin preparar"
            if p is not None:
                estado = p["estado"]
                if estado == "autorizado" and ha_cambiado(con, p):
                    estado = "cambiado"
                elif estado == "presentado" and p["abierta"]:
                    estado = "rectificando"
            filas.append({"modelo": modelo, "nombre": m["nombre"], "periodo": periodo, "estado": estado,
                          "presentacion": p})
    return filas
