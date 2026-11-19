"""Presupuestos de un expediente: versiones, estados, aceptación e hitos de facturación.

- Un expediente puede tener varias versiones (v1, v2...). Solo un borrador se puede
  recalcular; una vez enviado, el cálculo queda congelado (se hace otra versión).
- Estados: borrador → enviado → aceptado / rechazado. Al aceptar uno, los demás
  borradores o enviados del expediente pasan a «sustituido», el expediente pasa a
  «encargo» y se crean los hitos de facturación según las fases del tipo.
- Un enviado sin respuesta pasado su plazo de validez se muestra como caducado.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from . import calculadora as calc
from . import categorias
from .bd import ahora, nuevo_id, transaccion
from .terceros import DatoInvalido

ESTADOS = ("borrador", "enviado", "aceptado", "rechazado", "sustituido")
ACTIVOS = ("borrador", "enviado")


def _obtener(con, id_presupuesto):
    p = con.execute("SELECT * FROM presupuestos WHERE id = ?", (id_presupuesto,)).fetchone()
    if p is None:
        raise DatoInvalido("No existe ese presupuesto.")
    return p


def _calcular(con, entrada: calc.Entrada, fecha: str):
    cfg = calc.cargar_config(con, int(fecha[:4]))
    return calc.calcular(cfg, entrada)


def _importes(r: calc.Resultado) -> dict:
    return dict(horas_total=float(r.total_horas), base_cent=calc.centimos(r.base), iva_cent=calc.centimos(r.iva),
                suplidos_cent=calc.centimos(r.suplidos), total_cent=calc.centimos(r.total))


def crear(con, id_expediente: str, entrada: calc.Entrada, *, fecha: str | None = None,
          responsable_id: str | None = None, validez_dias: int = 30, notas: str | None = None) -> str:
    if not con.execute("SELECT 1 FROM expedientes WHERE id = ?", (id_expediente,)).fetchone():
        raise DatoInvalido("No existe ese expediente.")
    fecha = fecha or date.today().isoformat()
    r = _calcular(con, entrada, fecha)
    id_p = nuevo_id()
    with transaccion(con):
        version = con.execute(
            "SELECT COALESCE(MAX(version), 0) + 1 FROM presupuestos WHERE expediente_id = ?", (id_expediente,)
        ).fetchone()[0]
        con.execute(
            """INSERT INTO presupuestos (id, expediente_id, version, fecha, estado, validez_dias, responsable_id,
                   entrada, resultado, horas_total, base_cent, iva_cent, suplidos_cent, total_cent, notas,
                   creado, modificado)
               VALUES (:id, :exp, :version, :fecha, 'borrador', :validez, :resp, :entrada, :resultado,
                   :horas_total, :base_cent, :iva_cent, :suplidos_cent, :total_cent, :notas, :ahora, :ahora)""",
            dict(id=id_p, exp=id_expediente, version=version, fecha=fecha, validez=validez_dias,
                 resp=responsable_id, entrada=entrada.a_json(), resultado=json.dumps(r.a_dict(), ensure_ascii=False),
                 notas=notas, ahora=ahora(), **_importes(r)),
        )
        # El tipo de encargo del expediente se toma del primer presupuesto si no lo tenía.
        con.execute("UPDATE expedientes SET tipo_encargo = ?, modificado = ? WHERE id = ? AND tipo_encargo IS NULL",
                    (entrada.tipo, ahora(), id_expediente))
        con.execute("UPDATE expedientes SET categoria = ?, modificado = ? WHERE id = ? AND categoria IS NULL",
                    (categorias.de_tipo(entrada.tipo), ahora(), id_expediente))
    return id_p


def recalcular(con, id_presupuesto: str, entrada: calc.Entrada, notas: str | None = None) -> None:
    p = _obtener(con, id_presupuesto)
    if p["estado"] != "borrador":
        raise DatoInvalido("Solo se puede modificar un borrador. Para cambiar uno enviado, crea una nueva versión.")
    r = _calcular(con, entrada, p["fecha"])
    with transaccion(con):
        con.execute(
            """UPDATE presupuestos SET entrada = :entrada, resultado = :resultado, horas_total = :horas_total,
                   base_cent = :base_cent, iva_cent = :iva_cent, suplidos_cent = :suplidos_cent,
                   total_cent = :total_cent, notas = COALESCE(:notas, notas), modificado = :ahora WHERE id = :id""",
            dict(id=id_presupuesto, entrada=entrada.a_json(), resultado=json.dumps(r.a_dict(), ensure_ascii=False),
                 notas=notas, ahora=ahora(), **_importes(r)),
        )


def nueva_version(con, id_presupuesto: str) -> str:
    """Copia el presupuesto como nuevo borrador (para cambiar uno ya enviado)."""
    p = _obtener(con, id_presupuesto)
    return crear(con, p["expediente_id"], calc.Entrada.desde_json(p["entrada"]),
                 responsable_id=p["responsable_id"], validez_dias=p["validez_dias"], notas=p["notas"])


def borrar(con, id_presupuesto: str) -> str:
    """Elimina un presupuesto en borrador. Los documentos generados se quedan en el expediente, sin
    enlazar a él. Devuelve el expediente."""
    p = _obtener(con, id_presupuesto)
    if p["estado"] != "borrador":
        raise DatoInvalido("Solo se puede eliminar un borrador: los enviados quedan como historia.")
    with transaccion(con):
        con.execute("UPDATE documentos SET presupuesto_id = NULL WHERE presupuesto_id = ?", (id_presupuesto,))
        con.execute("DELETE FROM presupuestos WHERE id = ?", (id_presupuesto,))
    return p["expediente_id"]


def enviar(con, id_presupuesto: str, fecha: str | None = None) -> None:
    p = _obtener(con, id_presupuesto)
    if p["estado"] != "borrador":
        raise DatoInvalido("Solo se envía un borrador.")
    with transaccion(con):
        con.execute("UPDATE presupuestos SET estado = 'enviado', fecha_envio = ?, modificado = ? WHERE id = ?",
                    (fecha or date.today().isoformat(), ahora(), id_presupuesto))


def aceptar(con, id_presupuesto: str, fecha: str | None = None) -> None:
    p = _obtener(con, id_presupuesto)
    if p["estado"] not in ACTIVOS:
        raise DatoInvalido(f"No se puede aceptar un presupuesto {p['estado']}.")
    fecha = fecha or date.today().isoformat()
    resultado = json.loads(p["resultado"])
    with transaccion(con):
        con.execute(
            "UPDATE presupuestos SET estado = 'aceptado', fecha_respuesta = ?, fecha_envio = COALESCE(fecha_envio, ?),"
            " modificado = ? WHERE id = ?", (fecha, fecha, ahora(), id_presupuesto))
        con.execute(
            "UPDATE presupuestos SET estado = 'sustituido', modificado = ? WHERE expediente_id = ? AND id <> ?"
            " AND estado IN ('borrador', 'enviado')", (ahora(), p["expediente_id"], id_presupuesto))
        con.execute(
            "UPDATE expedientes SET estado = 'encargo', importe_cent = ?, fecha_encargo = COALESCE(fecha_encargo, ?),"
            " fecha_fin = NULL, modificado = ? WHERE id = ?",
            (p["total_cent"], fecha, ahora(), p["expediente_id"]))
        # Hitos: los anteriores pendientes se anulan; el último hito absorbe el redondeo.
        con.execute("UPDATE hitos_facturacion SET estado = 'anulado' WHERE expediente_id = ? AND estado = 'pendiente'",
                    (p["expediente_id"],))
        fases = resultado.get("fases") or [{"nombre": "Encargo completo", "pct": "1"}]
        from . import hitos as hitos_mod

        entrada = json.loads(p["entrada"])
        plan = hitos_mod.plan_al_aceptar(resultado, entrada.get("hitos"), date.fromisoformat(fecha))
        for i, (f, importe, h) in enumerate(zip(fases, repartir_por_fases(p["base_cent"], fases), plan), start=1):
            con.execute(
                "INSERT INTO hitos_facturacion (id, expediente_id, presupuesto_id, orden, nombre, pct, importe_cent,"
                " depende_estudio, semanas, fecha_prevista, horas) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (nuevo_id(), p["expediente_id"], id_presupuesto, i, f["nombre"], str(Decimal(str(f["pct"]))), importe,
                 int(h["estudio"]), float(h["semanas"]) if h["semanas"] is not None else None, h["fecha_prevista"],
                 float(h["horas"])))
        from .carga_trabajo import proponer_al_aceptar

        proponer_al_aceptar(con, id_presupuesto)      # responsable y entrega (la del próximo hito), si no los tiene
        from .seguimiento import copiar_pasos

        copiar_pasos(con, p["expediente_id"])         # P9: la lista de pasos de su tipo de encargo


def repartir_por_fases(base_cent: int, fases: list[dict]) -> list[int]:
    """Importe de cada fase (pct en tanto por uno), redondeado al céntimo; la última absorbe el redondeo."""
    importes, repartido = [], 0
    for i, f in enumerate(fases, start=1):
        if i == len(fases):
            importe = base_cent - repartido
        else:
            importe = int((Decimal(base_cent) * Decimal(str(f["pct"]))).quantize(Decimal(1), rounding=ROUND_HALF_UP))
        importes.append(importe)
        repartido += importe
    return importes


def rechazar(con, id_presupuesto: str, fecha: str | None = None, motivo: str | None = None) -> None:
    p = _obtener(con, id_presupuesto)
    if p["estado"] not in ACTIVOS:
        raise DatoInvalido(f"No se puede rechazar un presupuesto {p['estado']}.")
    with transaccion(con):
        con.execute(
            "UPDATE presupuestos SET estado = 'rechazado', fecha_respuesta = ?, notas = TRIM(COALESCE(notas, '') || ?),"
            " modificado = ? WHERE id = ?",
            (fecha or date.today().isoformat(), f"\nRechazo: {motivo}" if motivo else "", ahora(), id_presupuesto))
        quedan = con.execute(
            "SELECT count(*) FROM presupuestos WHERE expediente_id = ? AND estado IN ('borrador', 'enviado', 'aceptado')",
            (p["expediente_id"],)).fetchone()[0]
        if not quedan:
            con.execute("UPDATE expedientes SET estado = 'rechazado', modificado = ? WHERE id = ? AND estado = 'presupuesto'",
                        (ahora(), p["expediente_id"]))


def caducado(p, hoy: date | None = None) -> bool:
    if p["estado"] != "enviado" or not p["fecha_envio"]:
        return False
    return date.fromisoformat(p["fecha_envio"]) + timedelta(days=p["validez_dias"]) < (hoy or date.today())


def pendientes_respuesta(con, dias: int = 15, hoy: date | None = None):
    """Enviados hace más de `dias` sin respuesta: para llamar o escribir al cliente."""
    limite = ((hoy or date.today()) - timedelta(days=dias)).isoformat()
    return con.execute(
        """SELECT p.*, e.codigo, e.titulo, t.nombre AS cliente, t.telefono, t.email
           FROM presupuestos p JOIN expedientes e ON e.id = p.expediente_id
           LEFT JOIN terceros t ON t.id = e.cliente_id
           WHERE p.estado = 'enviado' AND p.fecha_envio <= ? ORDER BY p.fecha_envio""", (limite,)).fetchall()


def de_expediente(con, id_expediente: str):
    return con.execute("SELECT * FROM presupuestos WHERE expediente_id = ? ORDER BY version DESC",
                       (id_expediente,)).fetchall()


def estadisticas(con, desde: str | None = None) -> dict[str, list[dict]]:
    """Tasa de aceptación y precios por procedencia y por tipo de encargo.

    Cuenta el último presupuesto decidido (aceptado o rechazado) de cada expediente.
    """
    filtro = "AND p.fecha >= ?" if desde else ""
    params = [desde] if desde else []
    base = f"""
        WITH ultimo AS (
            SELECT p.*, ROW_NUMBER() OVER (PARTITION BY p.expediente_id ORDER BY p.version DESC) AS n
            FROM presupuestos p WHERE p.estado IN ('aceptado', 'rechazado') {filtro}
        )
        SELECT {{campo}} AS clave, count(*) AS presupuestos,
               SUM(u.estado = 'aceptado') AS aceptados,
               ROUND(100.0 * SUM(u.estado = 'aceptado') / count(*), 1) AS pct_aceptacion,
               CAST(AVG(CASE WHEN u.estado = 'aceptado' THEN u.base_cent END) AS INTEGER) AS base_media_cent,
               ROUND(SUM(u.base_cent) / NULLIF(SUM(u.horas_total), 0) / 100.0, 2) AS euros_hora
        FROM ultimo u JOIN expedientes e ON e.id = u.expediente_id
        WHERE u.n = 1 GROUP BY clave ORDER BY presupuestos DESC"""
    return {
        "procedencia": [dict(f) for f in con.execute(base.format(campo="COALESCE(e.procedencia, 'Sin indicar')"), params)],
        "tipo": [dict(f) for f in con.execute(base.format(campo="COALESCE(json_extract(u.entrada, '$.tipo'), '—')"), params)],
    }


def fijar_documento_enviado(con, id_presupuesto: str, id_documento: str) -> None:
    """Anota cuál es el documento que de verdad se envió al cliente (PDF generado o adjuntado)."""
    p = _obtener(con, id_presupuesto)
    d = con.execute("SELECT expediente_id FROM documentos WHERE id = ?", (id_documento,)).fetchone()
    if d is None or d["expediente_id"] != p["expediente_id"]:
        raise DatoInvalido("Ese documento no es de este expediente.")
    with transaccion(con):
        con.execute("UPDATE presupuestos SET documento_enviado_id = ?, modificado = ? WHERE id = ?",
                    (id_documento, ahora(), id_presupuesto))


def documento_enviado(con, p):
    if not p["documento_enviado_id"]:
        return None
    return con.execute("SELECT * FROM documentos WHERE id = ?", (p["documento_enviado_id"],)).fetchone()
