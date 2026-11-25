"""Común a las operaciones: trimestres, pendientes, el Plan y la lectura de bancos, expedientes y terceros."""

from __future__ import annotations

import json
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import date
from ..contabilidad import Linea
from ..terceros import DatoInvalido
from .bolsas import _bolsa
from .tipos import TIPOS_A_PAGAR


# P23: True mientras `expedicion` expide, rectifica o anula. Solo entonces se apunta un número de las series que
# numera el programa y se deshace el apunte de una factura expedida.
NUMERA_EL_PROGRAMA: ContextVar[bool] = ContextVar("numera_el_programa", default=False)


def numero_a_mano(con, numero: str | None, que: str) -> None:
    """Un número de las series que numera el programa no se apunta a mano: se expide (P23)."""
    if NUMERA_EL_PROGRAMA.get():
        return
    from ..expedicion import reservado

    if reservado(con, numero):
        raise DatoInvalido(f"La {numero} es de las que numera CerenGEST: {que} se expide desde Facturas emitidas, "
                           "no se apunta a mano.", campo="numero")


def es_expedida(con, id_op: str) -> str | None:
    """La referencia de la factura expedida cuyo apunte es esta operación (None si no lo es)."""
    try:
        fila = con.execute("SELECT referencia FROM facturas_expedidas WHERE operacion_id = ?", (id_op,)).fetchone()
    except Exception:            # bases anteriores a M78 (migraciones en curso)
        return None
    return fila[0] if fila else None


def pendiente_compensar(con, trimestre: str) -> int:
    """Casilla 110 del 303: lo que quedó a compensar (4709) de los 303 de trimestres anteriores.

    Cuenta por el trimestre declarado, no por la fecha: el 303 del 1T se presenta en abril y su
    «a compensar» queda con fecha del 2T. Se suman también los saldos de 4709 anteriores que no
    vienen de un 303 (saldos iniciales, migración).
    """
    desde, _ = trimestre_fechas(trimestre)
    # P7: si el último 303 presentado antes se presentó fuera de CerenGEST, manda lo que se declaró a compensar.
    anterior = con.execute(
        """SELECT datos FROM presentaciones WHERE modelo = '303' AND estado = 'presentado'
           AND (ejercicio || '-' || periodo) < ? ORDER BY ejercicio DESC, periodo DESC LIMIT 1""",
        (trimestre,)).fetchone()
    if anterior is not None:
        datos = json.loads(anterior["datos"])
        if datos.get("anterior"):
            return int(datos["casillas"].get("87") or 0)
    de_303 = con.execute(
        """SELECT COALESCE(SUM(ap.debe_cent - ap.haber_cent), 0) FROM apuntes ap JOIN asientos a ON a.id = ap.asiento_id
           JOIN operaciones o ON o.asiento_id IN (a.id, a.anula_a)
           WHERE ap.cuenta = '4709' AND o.tipo = 'impuesto_303' AND o.referencia < ?""", (trimestre,)).fetchone()[0]
    otros = con.execute(
        """SELECT COALESCE(SUM(ap.debe_cent - ap.haber_cent), 0) FROM apuntes ap JOIN asientos a ON a.id = ap.asiento_id
           WHERE ap.cuenta = '4709' AND a.fecha < ? AND NOT EXISTS (SELECT 1 FROM operaciones o
             WHERE o.tipo = 'impuesto_303' AND o.asiento_id IN (a.id, a.anula_a))""", (desde,)).fetchone()[0]
    return max(de_303 + otros, 0)


def _dia_antes(fecha: str) -> str:
    from datetime import timedelta

    return (date.fromisoformat(fecha) - timedelta(days=1)).isoformat()


from ..fechas import trimestre_fechas  # noqa: E402 (se usa desde aquí en todo el programa)


def trimestres_recientes(hoy: date | None = None, n: int = 6) -> list[str]:
    hoy = hoy or date.today()
    a, t = hoy.year, (hoy.month - 1) // 3 + 1
    lista = []
    for _ in range(n):
        lista.append(f"{a}-{t}T")
        a, t = (a, t - 1) if t > 1 else (a - 1, 4)
    return lista


def _movimiento(con, cuentas: list[str], desde: str, hasta: str, *, sin_liquidaciones: bool = False) -> int:
    """Debe − haber de unas cuentas (exactas) entre dos fechas.

    Con `sin_liquidaciones`, sin contar los pagos del 303 y del 111 (ni sus anulaciones): el pago del
    trimestre anterior cae dentro de este y no debe restar en lo que se liquida ahora.
    """
    huecos = ",".join("?" for _ in cuentas)
    filtro = ""
    if sin_liquidaciones:
        filtro = """ AND NOT EXISTS (SELECT 1 FROM operaciones o WHERE o.tipo IN ('impuesto_303', 'impuesto_111')
                                       AND o.asiento_id IN (a.id, a.anula_a))"""
    return con.execute(
        f"""SELECT COALESCE(SUM(ap.debe_cent - ap.haber_cent), 0) FROM apuntes ap JOIN asientos a ON a.id = ap.asiento_id
            WHERE ap.cuenta IN ({huecos}) AND a.fecha BETWEEN ? AND ?{filtro}""", (*cuentas, desde, hasta)).fetchone()[0]


def pendiente_de(con, op) -> int:
    """Lo que queda por cobrar (factura) o por pagar (gasto) de una operación."""
    hecho = con.execute("SELECT COALESCE(SUM(importe_cent), 0) FROM operaciones WHERE vinculo_id = ? AND estado = 'activa'",
                        (op["id"],)).fetchone()[0]
    # P10: el saldo a favor de una factura (pendiente negativo) que se aplica a otra o se devuelve
    usado = con.execute("SELECT COALESCE(SUM(importe_cent), 0) FROM operaciones WHERE estado = 'activa'"
                        " AND tipo IN ('aplicar_saldo_favor', 'devolver_saldo_favor')"
                        " AND json_extract(datos, '$.origen') = ?", (op["id"],)).fetchone()[0]
    return op["importe_cent"] - hecho + usado


def pendientes(con, tipo: str):
    """Facturas emitidas por cobrar (tipo factura_emitida) o gastos por pagar (gasto_factura: también
    las compras internacionales)."""
    tipos = TIPOS_A_PAGAR if tipo == "gasto_factura" else (tipo,)
    filas = con.execute(
        f"""SELECT o.*, t.nombre AS tercero, e.codigo AS expediente FROM operaciones o
           LEFT JOIN terceros t ON t.id = o.tercero_id LEFT JOIN expedientes e ON e.id = o.expediente_id
           WHERE o.tipo IN ({', '.join('?' for _ in tipos)}) AND o.pendiente = 1 AND o.estado = 'activa'
           ORDER BY o.fecha""", tipos).fetchall()
    return [(f, p) for f in filas if (p := pendiente_de(con, f)) > 0]


@dataclass
class Plan:
    tipo: str
    fecha: str
    concepto: str
    importe_cent: int
    lineas: list[Linea]
    expediente_id: str | None = None
    tercero_id: str | None = None
    referencia: str | None = None
    vinculo_id: str | None = None
    pendiente: bool = False
    grupo: str | None = None
    detalle: list[tuple[str, int]] = field(default_factory=list)   # base, IVA, retención... para enseñar
    iva: list[dict] = field(default_factory=list)       # líneas de IVA por tipo (libros registro, 303, 390)
    bien: dict | None = None                            # bien de inversión que se da de alta
    datos_extra: dict = field(default_factory=dict)     # se guardan junto a lo escrito en el formulario
    avisos: list[str] = field(default_factory=list)     # se enseñan antes de apuntar (no impiden apuntar)
    prestamo: dict | None = None                        # préstamo recibido que se da de alta (P7)
    baja_bien: str | None = None                        # bien que se vende o se da de baja (P7)
    ambito: str = "actividad"                           # «actividad» o «personal» (persona física, P15)


def _fecha(datos) -> str:
    f = (datos.get("fecha") or "").strip() or date.today().isoformat()
    try:
        date.fromisoformat(f)
    except ValueError as exc:
        raise DatoInvalido("La fecha debe ser AAAA-MM-DD.") from exc
    return f


def _banco(con, codigo: str | None, etiqueta: str, clases=("banco",)):
    if not codigo:
        raise DatoInvalido(f"Falta: {etiqueta}.")
    b = _bolsa(con, codigo)
    if b["clase"] not in clases:
        raise DatoInvalido(f"{etiqueta}: elige un banco{' o un socio' if 'socio' in clases else ''}.")
    return b


def _expediente(con, id_e: str | None, obligatorio: bool = False):
    if not id_e:
        if obligatorio:
            raise DatoInvalido("Elige el expediente.")
        return None
    e = con.execute("SELECT id, codigo, titulo, cliente_id FROM expedientes WHERE id = ?", (id_e,)).fetchone()
    if e is None:
        raise DatoInvalido("Ese expediente no existe.")
    return e


def _tercero(con, id_t: str | None, obligatorio: bool, etiqueta: str):
    if not id_t:
        if obligatorio:
            raise DatoInvalido(f"Elige el {etiqueta}.")
        return None
    if not con.execute("SELECT 1 FROM terceros WHERE id = ?", (id_t,)).fetchone():
        raise DatoInvalido(f"Ese {etiqueta} no existe.")
    return id_t
