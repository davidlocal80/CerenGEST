"""Hitos de facturación con plazo y horas (P3C, tarea 4).

- Cada hito **depende del estudio** (provisión de fondos, básico, ejecución, entrega del trabajo) o no (dirección de
  obra, liquidación, recepción: van al ritmo de la obra). De partida se decide por el nombre y se puede cambiar.
- Los que dependen del estudio llevan **semanas** (desde la aceptación o desde el hito anterior) y, al aceptar el
  presupuesto, una **fecha prevista**. Los demás se facturan cuando ocurran, sin fecha.
- Las **horas** del presupuesto se reparten entre los hitos: las de documentación entre los que dependen del estudio
  y llevan trabajo (no la provisión de fondos), según su porcentaje; las de dirección de obra, entre los demás.
"""

from __future__ import annotations

import unicodedata
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from .bd import nuevo_id, transaccion
from .terceros import DatoInvalido

D = Decimal
CERO = D(0)
_DE_OBRA = ("direccion de obra", "liquidacion", "recepcion", "final de obra", "certificado final")
_SIN_TRABAJO = ("provision de fondos", "aceptacion del encargo", "anticipo", "firma del encargo", "firma del contrato")


def _plano(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode()
    return " ".join(t.lower().split())


def depende_del_estudio(nombre: str) -> bool:
    """De partida, por el nombre: lo que va al ritmo de la obra no depende del estudio."""
    return not any(p in _plano(nombre) for p in _DE_OBRA)


def lleva_trabajo(nombre: str) -> bool:
    """La provisión de fondos (o aceptación del encargo) se cobra al empezar: no lleva horas propias."""
    return not any(p in _plano(nombre) for p in _SIN_TRABAJO)


def _r2(x: Decimal) -> Decimal:
    return x.quantize(D("0.01"), rounding=ROUND_HALF_UP)


def repartir(hitos: list[dict], horas_documentacion: Decimal, horas_direccion: Decimal) -> list[Decimal]:
    """Horas de cada hito. `hitos`: [{nombre, pct, estudio}]."""
    def reparto(indices, horas):
        total = sum((D(str(hitos[i]["pct"])) for i in indices), CERO)
        return {i: _r2(horas * D(str(hitos[i]["pct"])) / total) for i in indices} if total else {}

    trabajo = [i for i, h in enumerate(hitos) if h["estudio"] and lleva_trabajo(h["nombre"])]
    obra = [i for i, h in enumerate(hitos) if not h["estudio"]]
    resultado = {}
    resultado.update(reparto(trabajo or [i for i, h in enumerate(hitos) if h["estudio"]] or list(range(len(hitos))),
                             horas_documentacion))
    for i, h in reparto(obra or (trabajo or list(range(len(hitos)))), horas_direccion).items():
        resultado[i] = resultado.get(i, CERO) + h
    return [resultado.get(i, CERO) for i in range(len(hitos))]


def fechas(hitos: list[dict], aceptacion: date) -> list[date | None]:
    """Fecha prevista de los hitos que dependen del estudio: semanas acumuladas desde la aceptación.

    Sin semanas no hay fecha (salvo la provisión de fondos, que se cobra al aceptar)."""
    actual, resultado = aceptacion, []
    for h in hitos:
        semanas = h.get("semanas")
        if not h["estudio"] or (semanas is None and lleva_trabajo(h["nombre"])):
            resultado.append(None)
            continue
        actual = actual + timedelta(weeks=float(semanas or 0))
        resultado.append(actual)
    return resultado


def plan_al_aceptar(resultado: dict, entrada_hitos: list[dict] | None, aceptacion: date) -> list[dict]:
    """Hitos que crea un presupuesto aceptado: nombre, pct, estudio, semanas, fecha prevista y horas."""
    datos = {(h["nombre"] or "").strip(): h for h in (entrada_hitos or [])}
    fases = resultado.get("fases") or [{"nombre": "Encargo completo", "pct": "1"}]
    hitos = []
    for f in fases:
        h = datos.get(f["nombre"], {})
        hitos.append({"nombre": f["nombre"], "pct": D(str(f["pct"])),
                      "estudio": h.get("estudio", depende_del_estudio(f["nombre"])),
                      "semanas": D(str(h["semanas"])) if h.get("semanas") not in (None, "") else None})
    direccion = sum((D(str(l["horas_finales"])) for l in resultado.get("lineas", []) if str(l.get("orden")) == "DO"),
                    CERO)
    total = D(str(resultado.get("total_horas") or 0))
    for h, horas, fecha in zip(hitos, repartir(hitos, total - direccion, direccion), fechas(hitos, aceptacion)):
        h["horas"], h["fecha_prevista"] = horas, (fecha.isoformat() if fecha else None)
    return hitos


# --- En el expediente: corregir los hitos pendientes ---------------------------------------------

def editar(con, id_expediente: str, filas: list[dict]) -> list[str]:
    """Cambia los hitos pendientes (nombre, %, importe, fecha prevista, depende del estudio), añade y quita.

    `filas`: [{id (None = nuevo), nombre, pct, importe_cent, fecha_prevista, estudio, quitar}]. Los facturados no se
    tocan. Devuelve avisos (no bloquean): la suma no coincide con la base del presupuesto aceptado."""
    from .bd import ahora

    actuales = {h["id"]: h for h in con.execute(
        "SELECT * FROM hitos_facturacion WHERE expediente_id = ? AND estado <> 'anulado'", (id_expediente,))}
    presupuesto = con.execute("SELECT id, base_cent FROM presupuestos WHERE expediente_id = ? AND estado = 'aceptado'"
                              " ORDER BY version DESC LIMIT 1", (id_expediente,)).fetchone()
    with transaccion(con):
        orden = max([h["orden"] for h in actuales.values()] or [0])
        for f in filas:
            h = actuales.get(f.get("id") or "")
            if h is not None and h["estado"] != "pendiente":
                continue
            if f.get("quitar"):
                if h is not None:
                    con.execute("UPDATE hitos_facturacion SET estado = 'anulado' WHERE id = ?", (h["id"],))
                continue
            nombre = (f.get("nombre") or "").strip()
            if not nombre:
                raise DatoInvalido("Cada hito lleva un nombre.", campo="hitos")
            if f.get("importe_cent") is None or f["importe_cent"] < 0:
                raise DatoInvalido(f"«{nombre}»: escribe el importe.", campo="hitos")
            if f.get("fecha_prevista"):
                try:
                    date.fromisoformat(f["fecha_prevista"])
                except ValueError as exc:
                    raise DatoInvalido(f"«{nombre}»: la fecha no es válida.", campo="hitos") from exc
            pct = str(f["pct"]) if f.get("pct") is not None else "0"
            if h is None:
                if presupuesto is None:
                    raise DatoInvalido("Para añadir hitos hace falta un presupuesto aceptado.", campo="hitos")
                orden += 1
                con.execute("""INSERT INTO hitos_facturacion (id, expediente_id, presupuesto_id, orden, nombre, pct,
                               importe_cent, depende_estudio, fecha_prevista) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                            (nuevo_id(), id_expediente, presupuesto["id"] if presupuesto else None, orden, nombre, pct,
                             f["importe_cent"], int(bool(f.get("estudio"))), f.get("fecha_prevista") or None))
            else:
                con.execute("""UPDATE hitos_facturacion SET nombre = ?, pct = ?, importe_cent = ?, depende_estudio = ?,
                               fecha_prevista = ? WHERE id = ?""",
                            (nombre, pct, f["importe_cent"], int(bool(f.get("estudio"))),
                             f.get("fecha_prevista") or None, h["id"]))
        con.execute("UPDATE expedientes SET modificado = ? WHERE id = ?", (ahora(), id_expediente))
    avisos = []
    if presupuesto:
        suma = con.execute("SELECT COALESCE(SUM(importe_cent), 0) FROM hitos_facturacion WHERE expediente_id = ?"
                           " AND estado <> 'anulado'", (id_expediente,)).fetchone()[0]
        if suma != presupuesto["base_cent"]:
            avisos.append(f"Los hitos suman {suma / 100:.2f} € y la base del presupuesto aceptado es "
                          f"{presupuesto['base_cent'] / 100:.2f} €.".replace(".", ","))
    return avisos


def cambiar_fecha(con, id_hito: str, fecha: str | None) -> None:
    """P17: fecha prevista de un hito pendiente (vacía = sin fecha)."""
    from .bd import ahora

    h = con.execute("SELECT * FROM hitos_facturacion WHERE id = ?", (id_hito or "",)).fetchone()
    if h is None:
        raise DatoInvalido("Ese hito no existe.")
    if h["estado"] != "pendiente":
        raise DatoInvalido("Ese hito ya no está pendiente: su fecha no se cambia.")
    valor = (fecha or "").strip() or None
    if valor:
        try:
            valor = date.fromisoformat(valor).isoformat()
        except ValueError as exc:
            raise DatoInvalido("Escribe una fecha válida.", campo="fecha") from exc
    with transaccion(con):
        con.execute("UPDATE hitos_facturacion SET fecha_prevista = ? WHERE id = ?", (valor, id_hito))
        con.execute("UPDATE expedientes SET modificado = ? WHERE id = ?", (ahora(), h["expediente_id"]))


def proxima_entrega(con, id_expediente: str) -> str | None:
    """Fecha prevista del próximo hito pendiente que depende del estudio y lleva trabajo."""
    for h in con.execute("SELECT * FROM hitos_facturacion WHERE expediente_id = ? AND estado = 'pendiente'"
                         " AND depende_estudio = 1 AND fecha_prevista IS NOT NULL ORDER BY orden", (id_expediente,)):
        if lleva_trabajo(h["nombre"]) or (h["horas"] or 0) > 0:
            return h["fecha_prevista"]
    return None


# --- Cobros esperados (P3C, tarea 6) -------------------------------------------------------------

def cobros_esperados(con, hoy: date | None = None, meses: int = 6) -> dict:
    """Hitos pendientes de cobrar agrupados por mes de su fecha prevista (la escrita o, si no, el fin previsto de la
    planificación). Los atrasados cuentan en el mes actual. Los que no tienen fecha (los de la obra) van aparte.

    Es una estimación: importes del hito (base) con el IVA del presupuesto aceptado."""
    from . import carga_trabajo

    hoy = hoy or date.today()
    fines = {x.id: x.fin for x in carga_trabajo.plan(con, hoy).encargos if x.expediente_id}
    primero = date(hoy.year, hoy.month, 1)
    claves = []
    for i in range(meses):
        m = (primero.month - 1 + i) % 12 + 1
        claves.append(f"{primero.year + (primero.month - 1 + i) // 12}-{m:02d}")
    por_mes = {k: {"mes": k, "lineas": [], "base_cent": 0, "iva_cent": 0, "total_cent": 0} for k in claves}
    sin_fecha = {"lineas": [], "base_cent": 0, "iva_cent": 0, "total_cent": 0}
    filas = con.execute(
        """SELECT h.*, e.codigo, e.titulo, t.nombre AS cliente, p.base_cent AS p_base, p.iva_cent AS p_iva
           FROM hitos_facturacion h JOIN expedientes e ON e.id = h.expediente_id
           LEFT JOIN terceros t ON t.id = e.cliente_id
           LEFT JOIN presupuestos p ON p.id = h.presupuesto_id
           WHERE h.estado = 'pendiente' AND e.estado = 'encargo' ORDER BY h.fecha_prevista, e.codigo, h.orden""")
    for h in filas:
        tipo_iva = D(h["p_iva"]) / D(h["p_base"]) if h["p_base"] else D("0.21")
        iva = int((D(h["importe_cent"]) * tipo_iva).quantize(D(1), rounding=ROUND_HALF_UP))
        fecha = h["fecha_prevista"] or (fines[h["id"]].isoformat() if fines.get(h["id"]) else None)
        linea = {"id": h["id"], "expediente_id": h["expediente_id"], "codigo": h["codigo"], "titulo": h["titulo"],
                 "cliente": h["cliente"], "hito": h["nombre"], "fecha": fecha, "base_cent": h["importe_cent"],
                 "iva_cent": iva, "total_cent": h["importe_cent"] + iva,
                 "estimada": not h["fecha_prevista"] and fecha is not None,
                 "atrasado": fecha is not None and fecha < hoy.isoformat()}
        if fecha is None:
            destino = sin_fecha
        else:
            clave = max(fecha[:7], claves[0])
            if clave not in por_mes:
                continue                      # más allá del horizonte
            destino = por_mes[clave]
        destino["lineas"].append(linea)
        for k in ("base_cent", "iva_cent", "total_cent"):
            destino[k] += linea[k]
    for m in por_mes.values():
        m["lineas"].sort(key=lambda x: (x["fecha"], x["codigo"]))
    return {"meses": list(por_mes.values()), "sin_fecha": sin_fecha}

