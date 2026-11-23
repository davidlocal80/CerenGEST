"""Bienes de inversión y amortizaciones."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from ..bd import ahora, nuevo_id, transaccion
from ..contabilidad import Linea, ejercicio_cerrado
from ..terceros import DatoInvalido
from .bolsas import _participacion
from .calculo import _eur, _r
from .comun import _fecha
from .. import limites
from .tipos import CLASES_BIEN

D = Decimal


def _insertar_bien(con, id_op, nombre, cuenta, fecha, coste, pct: str | None = None,
                   escaso: bool | None = None) -> None:
    """Da de alta el bien. Sin pct/escaso, se deciden por el coste (los aranceles de un bien heredan los suyos)."""
    del_anio = limites.de_fecha(fecha)
    escaso = coste <= del_anio.escaso_valor_cent if escaso is None else bool(escaso)
    con.execute("INSERT INTO bienes (id, operacion_id, nombre, cuenta, fecha_alta, valor_cent, pct_anual,"
                " escaso_valor, creado) VALUES (?,?,?,?,?,?,?,?,?)",
                (nuevo_id(), id_op, nombre, cuenta, fecha, coste,
                 pct or ("100" if escaso else del_anio.amortizacion(cuenta)), int(escaso), ahora()))



# --- Bienes de inversión y amortizaciones -----------------------------------------------------------

def _amortizaciones(con):
    for o in con.execute("SELECT datos FROM operaciones WHERE tipo = 'amortizacion' AND estado = 'activa'"):
        yield json.loads(o["datos"])


def amortizado(con, id_bien: str, hasta_anio: int | None = None) -> int:
    """Lo ya amortizado de un bien (en amortizaciones activas), opcionalmente hasta un año incluido."""
    total = 0
    for d in _amortizaciones(con):
        if hasta_anio is None or int(d["anio"]) <= hasta_anio:
            total += int(d.get("bienes", {}).get(id_bien, 0))
    return total


def bienes(con, *, todos: bool = False) -> list[dict]:
    sql = "SELECT * FROM bienes" + ("" if todos else " WHERE estado <> 'anulado'") + " ORDER BY fecha_alta, nombre"
    lista = []
    for b in con.execute(sql).fetchall():
        hecho = amortizado(con, b["id"])
        lista.append({**dict(b), "clase": CLASES_BIEN.get(b["cuenta"], (b["cuenta"],))[0],
                      "maximo": limites.de_fecha(b["fecha_alta"]).amortizacion(b["cuenta"]),
                      "amortizado": hecho, "queda": b["valor_cent"] - hecho})
    return lista


def cuota_amortizacion(bien, anio: int, ya: int) -> int:
    """Amortización de un año, por los días que se ha tenido el bien; nunca más de lo que queda."""
    if bien["estado"] == "anulado":
        return 0
    alta = date.fromisoformat(bien["fecha_alta"])
    inicio, fin = max(alta, date(anio, 1, 1)), date(anio, 12, 31)
    if bien["fecha_baja"]:
        fin = min(fin, date.fromisoformat(bien["fecha_baja"]))
    if fin < inicio:
        return 0
    queda = bien["valor_cent"] - ya
    if bien["escaso_valor"]:
        return queda if alta.year == anio else 0
    dias_anio = (date(anio, 12, 31) - date(anio, 1, 1)).days + 1
    dias = (fin - inicio).days + 1
    cuota = _r(D(bien["valor_cent"]) * D(bien["pct_anual"].replace(",", ".")) / 100 * dias / dias_anio)
    return max(0, min(cuota, queda))


def plan_amortizacion(con, anio: int) -> dict:
    """Lo que se amortizaría en un año: bien a bien, el asiento y los avisos."""
    hecha = con.execute("SELECT id FROM operaciones WHERE tipo = 'amortizacion' AND referencia = ? AND estado = 'activa'",
                        (str(anio),)).fetchone()
    filas, por_cuenta, avisos = [], {}, []
    escaso_anio = 0
    for b in con.execute("SELECT * FROM bienes WHERE estado <> 'anulado' ORDER BY fecha_alta").fetchall():
        ya = amortizado(con, b["id"], anio - 1)
        cuota = cuota_amortizacion(b, anio, ya)
        if b["escaso_valor"] and b["fecha_alta"][:4] == str(anio):
            escaso_anio += b["valor_cent"]
        if cuota:
            filas.append({"bien": b, "antes": ya, "cuota": cuota, "queda": b["valor_cent"] - ya - cuota})
            acumulada = CLASES_BIEN.get(b["cuenta"], ("", "281"))[1]
            por_cuenta[acumulada] = por_cuenta.get(acumulada, 0) + cuota
    tope = limites.del_anio(anio).escaso_valor_total_anual_cent
    if escaso_anio > tope:
        avisos.append(f"Los bienes de escaso valor de {anio} suman {_eur(escaso_anio)} €, más del límite de "
                      f"{limites.euros(tope)} €: pasa alguno a amortización normal.")
    total = sum(por_cuenta.values())
    lineas = ([Linea("681", debe_cent=total)] + [Linea(c, haber_cent=v) for c, v in sorted(por_cuenta.items())]
              if total else [])
    return {"anio": anio, "filas": filas, "total": total, "lineas": lineas, "avisos": avisos,
            "apuntada": hecha["id"] if hecha else None}


def cambiar_bien(con, id_bien: str, *, nombre: str | None = None, fecha_alta: str | None = None,
                 pct_anual=None, escaso_valor: bool | None = None) -> None:
    """Cambia el nombre o cómo se amortiza un bien (esto último, solo si aún no tiene amortizaciones)."""
    b = con.execute("SELECT * FROM bienes WHERE id = ?", (id_bien,)).fetchone()
    if b is None:
        raise DatoInvalido("Ese bien no existe.")
    cambios: dict = {}
    if nombre is not None:
        if not nombre.strip():
            raise DatoInvalido("El nombre no puede quedar vacío.")
        cambios["nombre"] = nombre.strip()
    if fecha_alta is not None:
        cambios["fecha_alta"] = _fecha({"fecha": fecha_alta})
    del_anio = limites.de_fecha(cambios.get("fecha_alta") or b["fecha_alta"])
    maximo = del_anio.amortizacion(b["cuenta"])
    escaso = b["escaso_valor"] if escaso_valor is None else int(escaso_valor)
    if escaso and b["valor_cent"] > del_anio.escaso_valor_cent:
        raise DatoInvalido(f"Solo los bienes de hasta {limites.euros(del_anio.escaso_valor_cent)} € (sin IVA) son "
                           "de escaso valor.")
    cambios["escaso_valor"] = escaso
    if escaso:
        cambios["pct_anual"] = "100"
    else:
        pct = _participacion(pct_anual) if pct_anual not in (None, "") else (
            maximo if b["escaso_valor"] else b["pct_anual"])
        if D(pct) > D(maximo):
            raise DatoInvalido(f"En estimación directa simplificada el máximo para este bien es el {maximo} % anual.")
        cambios["pct_anual"] = pct
    amortizacion_cambia = any(str(cambios[k]) != str(b[k]) for k in ("fecha_alta", "escaso_valor", "pct_anual")
                              if k in cambios)
    if amortizacion_cambia and amortizado(con, id_bien):
        raise DatoInvalido("Ya tiene amortizaciones apuntadas: para cambiar cómo se amortiza, deshazlas antes.")
    with transaccion(con):
        con.execute(f"UPDATE bienes SET {', '.join(k + ' = ?' for k in cambios)} WHERE id = ?",
                    (*cambios.values(), id_bien))


def baja_bien(con, id_bien: str, fecha: str) -> None:
    """El bien se vende, se tira o se pierde: deja de amortizarse desde esa fecha."""
    b = con.execute("SELECT * FROM bienes WHERE id = ?", (id_bien,)).fetchone()
    if b is None or b["estado"] != "activo":
        raise DatoInvalido("Ese bien no está activo.")
    fecha = _fecha({"fecha": fecha})
    if fecha < b["fecha_alta"]:
        raise DatoInvalido("La baja no puede ser anterior al alta.")
    if ejercicio_cerrado(con, fecha):
        raise DatoInvalido(f"El ejercicio {fecha[:4]} está cerrado: reábrelo para dar de baja el bien en esa fecha.")
    with transaccion(con):
        con.execute("UPDATE bienes SET estado = 'baja', fecha_baja = ? WHERE id = ?", (fecha, id_bien))
