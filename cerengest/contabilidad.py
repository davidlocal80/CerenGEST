"""Contabilidad de partida doble: asientos que solo se añaden.

Un asiento nunca se modifica ni se borra (lo impiden triggers en la base). Para
corregirlo se registra su asiento de anulación, con los importes invertidos, y
después el asiento correcto.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .bd import ahora, nuevo_id, transaccion, usuario_actual
from .terceros import DatoInvalido


@dataclass
class Linea:
    cuenta: str
    debe_cent: int = 0
    haber_cent: int = 0
    tercero_id: str | None = None
    expediente_id: str | None = None
    concepto: str | None = None


class AsientoDescuadrado(DatoInvalido):
    pass


def registrar_asiento(
    con,
    fecha: str,
    concepto: str,
    lineas: list[Linea],
    *,
    origen: str | None = "manual",
    origen_id: str | None = None,
    usuario_id: str | None = None,
    _anula_a: str | None = None,
) -> str:
    try:
        date.fromisoformat(fecha)
    except ValueError as exc:
        raise DatoInvalido("La fecha del asiento debe ser AAAA-MM-DD.") from exc
    if not concepto.strip():
        raise DatoInvalido("El asiento necesita un concepto.")
    if len(lineas) < 2:
        raise DatoInvalido("Un asiento necesita al menos dos líneas.")
    for ln in lineas:
        if not isinstance(ln.debe_cent, int) or not isinstance(ln.haber_cent, int):
            raise DatoInvalido("Los importes van en céntimos enteros.")
        if (ln.debe_cent == 0) == (ln.haber_cent == 0) or ln.debe_cent < 0 or ln.haber_cent < 0:
            raise DatoInvalido(f"Cuenta {ln.cuenta}: cada línea va solo al debe o solo al haber, con importe positivo.")
    debe = sum(ln.debe_cent for ln in lineas)
    haber = sum(ln.haber_cent for ln in lineas)
    if debe != haber:
        raise AsientoDescuadrado(
            f"El asiento no cuadra: debe {debe / 100:.2f} € y haber {haber / 100:.2f} €."
        )

    id_asiento = nuevo_id()
    with transaccion(con):
        for ln in lineas:
            fila = con.execute("SELECT activa FROM cuentas WHERE codigo = ?", (ln.cuenta,)).fetchone()
            if fila is None:
                raise DatoInvalido(f"La cuenta {ln.cuenta} no existe en el plan de cuentas.")
            if not fila["activa"]:
                raise DatoInvalido(f"La cuenta {ln.cuenta} está desactivada.")
        if ejercicio_cerrado(con, fecha):
            raise DatoInvalido(f"El ejercicio {fecha[:4]} está cerrado.")
        bloqueo = modelo_presentado(con, fecha, [ln.cuenta for ln in lineas])
        if bloqueo:
            raise DatoInvalido(
                f"El modelo {bloqueo['modelo']} de {bloqueo['periodo']} {bloqueo['ejercicio']} ya está presentado"
                f" y este asiento cambiaría lo declarado (cuentas {bloqueo['cuentas'].replace('|', ', ')}). "
                "Apúntalo con fecha del periodo abierto o prepara una declaración complementaria.")
        con.execute(
            "INSERT INTO asientos (id, fecha, concepto, anula_a, origen, origen_id, usuario_id, creado)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (id_asiento, fecha, concepto.strip(), _anula_a, origen, origen_id, usuario_id or usuario_actual.get(),
             ahora()),
        )
        con.executemany(
            "INSERT INTO apuntes (id, asiento_id, linea, cuenta, debe_cent, haber_cent,"
            " tercero_id, expediente_id, concepto) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (nuevo_id(), id_asiento, i, ln.cuenta, ln.debe_cent, ln.haber_cent,
                 ln.tercero_id, ln.expediente_id, ln.concepto)
                for i, ln in enumerate(lineas, start=1)
            ],
        )
    return id_asiento


def anular_asiento(con, id_asiento: str, fecha: str, motivo: str, usuario_id: str | None = None) -> str:
    """Registra el asiento inverso. Un asiento solo puede anularse una vez."""
    original = con.execute("SELECT * FROM asientos WHERE id = ?", (id_asiento,)).fetchone()
    if original is None:
        raise DatoInvalido("No existe ese asiento.")
    if original["anula_a"]:
        raise DatoInvalido("No se puede anular un asiento de anulación: registra el asiento correcto.")
    if con.execute("SELECT 1 FROM asientos WHERE anula_a = ?", (id_asiento,)).fetchone():
        raise DatoInvalido("Ese asiento ya está anulado.")
    apuntes = con.execute(
        "SELECT * FROM apuntes WHERE asiento_id = ? ORDER BY linea", (id_asiento,)
    ).fetchall()
    lineas = [
        Linea(a["cuenta"], a["haber_cent"], a["debe_cent"], a["tercero_id"], a["expediente_id"], a["concepto"])
        for a in apuntes
    ]
    return registrar_asiento(
        con, fecha, f"Anulación: {original['concepto']} — {motivo}", lineas,
        origen="anulacion", origen_id=id_asiento, usuario_id=usuario_id, _anula_a=id_asiento,
    )


def modelo_presentado(con, fecha: str, cuentas: list[str]):
    """El modelo ya presentado cuyo periodo incluye la fecha y que se basa en alguna de esas cuentas.

    Lo usado para un modelo presentado no se toca: ni asientos nuevos con esa fecha en esas cuentas,
    ni anulaciones (deshacer). Las correcciones van al periodo abierto o, si hay que corregir ese
    periodo, se abre a propósito para rectificar (modelos.abrir_rectificacion) y se presenta la
    rectificativa, que lo vuelve a cerrar.
    """
    try:
        filas = con.execute("SELECT modelo, ejercicio, periodo, cuentas FROM presentaciones"
                            " WHERE estado = 'presentado' AND cuentas <> '' AND abierta = 0 AND desde <= ? AND hasta >= ?",
                            (fecha, fecha)).fetchall()
    except Exception:          # bases anteriores a la fase 8 (migraciones en curso)
        return None
    for f in filas:
        prefijos = f["cuentas"].split("|")
        if any(c.startswith(p) for c in cuentas for p in prefijos):
            return f
    return None


def ejercicio_cerrado(con, fecha: str) -> bool:
    """Un año está bloqueado si está cerrado él o cualquier año posterior (los cierres van en orden)."""
    return con.execute("SELECT 1 FROM ejercicios WHERE estado = 'cerrado' AND anio >= ?",
                       (int(fecha[:4]),)).fetchone() is not None


def cerrar_ejercicio(con, anio: int) -> None:
    """Solo bloquea el año (sin asientos de cierre). El cierre completo está en `ejercicios.cerrar`."""
    with transaccion(con):
        con.execute(
            "INSERT INTO ejercicios (anio, estado, modificado) VALUES (?, 'cerrado', ?)"
            " ON CONFLICT(anio) DO UPDATE SET estado = 'cerrado', modificado = excluded.modificado",
            (anio, ahora()),
        )


def saldo(con, cuenta: str, hasta: str | None = None, expediente_id: str | None = None) -> int:
    """Saldo deudor (debe − haber) en céntimos. Incluye subcuentas (prefijo)."""
    sql = """SELECT COALESCE(SUM(ap.debe_cent - ap.haber_cent), 0)
             FROM apuntes ap JOIN asientos a ON a.id = ap.asiento_id
             WHERE ap.cuenta LIKE ?"""
    params: list = [f"{cuenta}%"]
    if hasta:
        sql += " AND a.fecha <= ?"
        params.append(hasta)
    if expediente_id:
        sql += " AND ap.expediente_id = ?"
        params.append(expediente_id)
    return con.execute(sql, params).fetchone()[0]


def a_centimos(texto: str) -> int:
    """Convierte «1.234,56» o «1234.56» en 123456 céntimos, sin coma flotante."""
    from decimal import InvalidOperation

    from .expedientes import leer_numero

    try:
        importe = leer_numero(str(texto)) * 100
    except InvalidOperation as exc:
        raise DatoInvalido(f"«{texto}» no es un importe válido.") from exc
    if importe != importe.to_integral_value():
        raise DatoInvalido(f"El importe {texto} tiene más de dos decimales.")
    return int(importe)
