"""Operaciones propias de la entidad de una persona física (P15): sus tipos y cómo se prepara cada una.

Solo se ofrecen en la entidad de una persona (`persona.tipos_operacion`).
"""

from __future__ import annotations

from ..contabilidad import Linea
from ..terceros import DatoInvalido
from .bolsas import _cuenta_de
from .calculo import D, _eur, _importe, _pct, _r
from .comun import Plan, _banco, _movimiento, trimestre_fechas
from .tipos import FECHA, TIPOS, Campo

CUENTA_PAGO_130 = "4732"      # pagos fraccionados del IRPF: aparte de la 473 (retenciones soportadas)
CUENTA_PERSONAL = "550"       # titular de la explotación: por aquí pasa todo lo personal
CUENTA_COMPARTIDOS = "552"    # lo que me deben de gastos compartidos
GRUPO_PERSONAL = "Economía personal"

TIPOS.update({
    "impuesto_130": dict(
        nombre="Pago fraccionado del IRPF (modelo 130)", grupo="Impuestos",
        ayuda="Lo que ingresas con el 130 de un trimestre. Es un pago a cuenta de tu renta: no es un gasto de la "
              "actividad.",
        campos=[FECHA, Campo("trimestre", "Trimestre", "trimestre"),
                Campo("importe", "Importe ingresado", "importe"), Campo("banco", "De dónde sale", "banco")]),
    "gasto_personal": dict(
        nombre="Gasto personal", grupo=GRUPO_PERSONAL,
        ayuda="Un gasto de casa, no de la actividad: no lleva IVA que deducir ni va a ningún modelo. Si es "
              "compartido, escribe tu parte: el resto queda como lo que te deben.",
        campos=[FECHA, Campo("categoria", "Categoría", "categoria_gasto"),
                Campo("importe", "Importe pagado", "importe"), Campo("banco", "De dónde sale", "banco"),
                Campo("concepto", "Concepto", "texto", True, ayuda="si no, el nombre de la categoría"),
                Campo("mi_parte_pct", "Mi parte %", "pct", True, defecto="100",
                      ayuda="en un gasto compartido: 50 si vais a medias")]),
    "gasto_compartido_cobro": dict(
        nombre="Me pagan su parte de un gasto compartido", grupo=GRUPO_PERSONAL,
        ayuda="Quien comparte gastos contigo te devuelve lo que adelantaste. No es un ingreso: baja lo que te deben.",
        campos=[FECHA, Campo("importe", "Importe", "importe"), Campo("banco", "Dónde entra", "banco"),
                Campo("concepto", "Concepto", "texto", True)]),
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

    # --- Economía personal: ámbito «personal», siempre por la cuenta del titular ---

    @staticmethod
    def gasto_personal(con, fecha, concepto, d) -> Plan:
        from .. import economia

        categoria = economia.categoria(con, d.get("categoria"), "gasto")
        importe = _importe(d.get("importe"), "El importe")
        banco = _banco(con, d.get("banco"), "De dónde sale")
        parte = _pct(d.get("mi_parte_pct") if (d.get("mi_parte_pct") or "").strip() else "100", "Mi parte")
        if not parte > 0:            # `_pct` devuelve el tanto por uno y ya comprueba que no pase de 100
            raise DatoInvalido("Tu parte va de más de 0 a 100 %.", campo="mi_parte_pct")
        mia = _r(D(importe) * parte)
        resto = importe - mia
        lineas = [Linea(CUENTA_PERSONAL, debe_cent=mia)]
        detalle = [("Mi gasto", mia)]
        if resto:
            lineas.append(Linea(CUENTA_COMPARTIDOS, debe_cent=resto))
            detalle.append(("Me lo deben", resto))
        lineas.append(Linea(_cuenta_de(banco), haber_cent=importe))
        return Plan("gasto_personal", fecha, concepto or categoria["nombre"], importe, lineas, detalle=detalle,
                    ambito="personal", datos_extra={"mi_parte_cent": mia, "resto_cent": resto})

    @staticmethod
    def gasto_compartido_cobro(con, fecha, concepto, d) -> Plan:
        importe = _importe(d.get("importe"), "El importe")
        banco = _banco(con, d.get("banco"), "Dónde entra")
        me_deben = _movimiento(con, [CUENTA_COMPARTIDOS], "0000-01-01", fecha)
        avisos = []
        if importe > me_deben:
            avisos.append(f"Solo te deben {_eur(max(me_deben, 0))} € de gastos compartidos: con este cobro pasarías "
                          "a deber tú la diferencia.")
        return Plan("gasto_compartido_cobro", fecha, concepto or "Me pagan su parte de los gastos compartidos",
                    importe, [Linea(_cuenta_de(banco), debe_cent=importe), Linea(CUENTA_COMPARTIDOS, haber_cent=importe)],
                    detalle=[("Me debían", me_deben), ("Me pagan", importe)], ambito="personal", avisos=avisos)
