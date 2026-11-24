"""Operaciones propias de la entidad de una persona física (P15): sus tipos y cómo se prepara cada una.

Solo se ofrecen en la entidad de una persona (`persona.tipos_operacion`).
"""

from __future__ import annotations

from ..contabilidad import Linea
from ..terceros import DatoInvalido
from .bolsas import _cuenta_de
from .calculo import _importe
from .comun import Plan, _banco, trimestre_fechas
from .tipos import FECHA, TIPOS, Campo

CUENTA_PAGO_130 = "4732"      # pagos fraccionados del IRPF: aparte de la 473 (retenciones soportadas)

TIPOS.update({
    "impuesto_130": dict(
        nombre="Pago fraccionado del IRPF (modelo 130)", grupo="Impuestos",
        ayuda="Lo que ingresas con el 130 de un trimestre. Es un pago a cuenta de tu renta: no es un gasto de la "
              "actividad.",
        campos=[FECHA, Campo("trimestre", "Trimestre", "trimestre"),
                Campo("importe", "Importe ingresado", "importe"), Campo("banco", "De dónde sale", "banco")]),
})


class _PrepararPersona:

    @staticmethod
    def impuesto_130(con, fecha, concepto, d) -> Plan:
        trimestre = (d.get("trimestre") or "").strip()
        trimestre_fechas(trimestre)                       # comprueba que es AAAA-nT
        referencia = trimestre
        ya = con.execute("SELECT count(*) FROM operaciones WHERE tipo = 'impuesto_130' AND estado = 'activa'"
                         " AND (referencia = ? OR referencia LIKE ?)", (trimestre, f"{trimestre}-C%")).fetchone()[0]
        if d.get("rectificativa"):
            referencia = f"{trimestre}-C{ya + 1}"          # complementaria: se ingresa la diferencia
        elif ya:
            raise DatoInvalido(f"El pago del modelo 130 de {trimestre} ya está apuntado.")
        importe = _importe(d.get("importe"), "El importe")
        banco = _banco(con, d.get("banco"), "De dónde sale")
        return Plan("impuesto_130", fecha, f"Pago fraccionado del IRPF {trimestre} (modelo 130)", importe,
                    [Linea(CUENTA_PAGO_130, debe_cent=importe), Linea(_cuenta_de(banco), haber_cent=importe)],
                    referencia=referencia, detalle=[("Pago a cuenta de la renta", importe)])
