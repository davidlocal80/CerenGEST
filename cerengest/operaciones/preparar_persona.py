"""Operaciones propias de la entidad de una persona física (P15): sus tipos y cómo se prepara cada una.

Solo se ofrecen en la entidad de una persona (`persona.tipos_operacion`).
"""

from __future__ import annotations

from ..contabilidad import Linea
from ..economia_fiscal import TRATAMIENTOS as _FISCALES
from ..terceros import DatoInvalido
from .bolsas import _cuenta_de, es_grupo
from .calculo import D, _eur, _importe, _pct, _r
from .comun import Plan, _banco, _movimiento, trimestre_fechas
from .tipos import FECHA, TIPOS, Campo

# tratamiento en la renta de un ingreso personal → cómo se llama (para el desplegable)
_TRATAMIENTOS = {clave: nombre for clave, (nombre, _) in _FISCALES.items()}
CUENTA_PAGO_130 = "4732"      # pagos fraccionados del IRPF: aparte de la 473 (retenciones soportadas)
CUENTA_PERSONAL = "550"       # titular de la explotación: por aquí pasa todo lo personal
CUENTA_COMPARTIDOS = "552"    # lo que me deben de gastos compartidos
CUENTA_COMUNIDAD = "5521"     # P24: lo que me debe la comunidad (o le debo), por movimientos que son de la otra
# P25: cada entidad vinculada tiene su cuenta (la 5521 y sus subcuentas, `imputaciones.cuenta_de`); en el formulario
# se elige con cuál (las opciones las pone `persona.tipos_operacion`).
_VINCULO = Campo("vinculo", "Con qué entidad", "lista", True, defecto="", opciones={"": "La única vinculada"})
# P25: un gasto o un ingreso de casa puede ser de un proyecto (y de una de sus partidas); las opciones las pone
# `persona.tipos_operacion` y sin proyectos abiertos el campo no sale.
_PROYECTO = Campo("proyecto", "Proyecto", "lista", True, defecto="", opciones={"": "Ninguno"})
# P25: la inversión de un movimiento (obligatoria al meter o sacar dinero; en un ingreso, de cuál sale)
_INVERSION = Campo("inversion", "Inversión", "lista", defecto="", opciones={"": "Elige…"})
_DE_LA_INVERSION = Campo("inversion", "De qué inversión", "lista", True, defecto="", opciones={"": "Ninguna"})
CUENTA_INVERSIONES = "250"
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
                      ayuda="en un gasto compartido: 50 si vais a medias"), _PROYECTO]),
    "ingreso_personal": dict(
        nombre="Ingreso personal (sin factura)", grupo=GRUPO_PERSONAL,
        ayuda="Dinero que entra y no es de tu actividad: lo que cobras de la comunidad a cuenta, dividendos e "
              "intereses, un premio, la venta de un objeto, una donación… CerenGEST propone cómo va en la renta "
              "según la categoría; lo decides tú. El efectivo que ingresas en el banco no es un ingreso: es un "
              "traspaso entre cuentas propias.",
        campos=[FECHA, Campo("categoria", "Categoría", "categoria_ingreso"),
                Campo("importe", "Importe que entra", "importe", ayuda="lo que llega al banco o a la caja"),
                Campo("banco", "Dónde entra", "banco"), Campo("concepto", "Concepto", "texto", True),
                Campo("tratamiento", "En la renta", "lista", True, defecto="",
                      opciones={"": "Lo que propone la categoría", **_TRATAMIENTOS}),
                Campo("retencion", "Retención que te han practicado", "importe", True,
                      ayuda="dividendos e intereses: lo retenido, que no llega al banco"),
                Campo("coste", "Lo que te costó (venta de un objeto)", "importe", True), _PROYECTO,
                _DE_LA_INVERSION]),
    # P25: inversiones (el programa apunta; no recomienda nada)
    "inversion_aporta": dict(
        nombre="Meto dinero en una inversión", grupo=GRUPO_PERSONAL,
        ayuda="Dinero que pasa del banco a una inversión (un depósito, un fondo, acciones, un plan de pensiones…). No "
              "es un gasto: sigue siendo tuyo, invertido.",
        campos=[FECHA, _INVERSION, Campo("importe", "Importe", "importe"), Campo("banco", "De dónde sale", "banco"),
                Campo("concepto", "Concepto", "texto", True)]),
    "inversion_retira": dict(
        nombre="Saco dinero de una inversión", grupo=GRUPO_PERSONAL,
        ayuda="Vendes o rescatas una parte o toda una inversión. La ganancia o la pérdida la dice el banco en la "
              "información de la venta: escríbela tal cual (CerenGEST no la calcula).",
        campos=[FECHA, _INVERSION, Campo("importe", "Lo que entra en el banco", "importe"),
                Campo("banco", "Dónde entra", "banco"),
                Campo("ganancia", "Ganancia (según el banco)", "importe", True),
                Campo("perdida", "Pérdida (según el banco)", "importe", True),
                Campo("retencion", "Retención que te han practicado", "importe", True),
                Campo("concepto", "Concepto", "texto", True)]),
    # P24: un movimiento de mi banco que es de la comunidad (o uno de la comunidad que es mío, al confirmarlo)
    "es_de_la_comunidad": dict(
        nombre="Es de otra entidad vinculada", grupo="Bancos",
        ayuda="Un pago o un cobro de tu cuenta que es de la comunidad, de la pareja o de la familia con la que estás "
              "vinculada (también lo que metes en su cuenta común): queda como lo que te debe (o le debes).",
        campos=[FECHA, Campo("importe", "Importe", "importe"),
                Campo("sentido", "Sale o entra", "lista", opciones={"sale": "Sale de mi cuenta", "entra": "Entra"}),
                Campo("banco", "Banco", "banco"), _VINCULO, Campo("concepto", "Concepto", "texto", True)]),
    "de_la_comunidad": dict(
        nombre="Movimiento de otra entidad vinculada que es mío", grupo=GRUPO_PERSONAL,
        ayuda="La comunidad, la pareja o la familia pagó o cobró algo tuyo: queda como lo que le debes (o te debe).",
        campos=[FECHA, Campo("importe", "Importe", "importe"),
                Campo("sentido", "En la otra entidad", "lista",
                      opciones={"sale": "Pagó algo mío", "entra": "Cobró algo mío"}),
                _VINCULO, Campo("concepto", "Concepto", "texto", True)]),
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
        # P25: en una pareja o familia lo puede pagar un miembro de su bolsillo (queda en su cuenta)
        banco = _banco(con, d.get("banco"), "De dónde sale", ("banco", "socio") if es_grupo(con) else ("banco",))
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
                    ambito="personal", datos_extra={"mi_parte_cent": mia, "resto_cent": resto,
                                                    **_PrepararPersona._proyecto(con, d)})

    @staticmethod
    def ingreso_personal(con, fecha, concepto, d) -> Plan:
        """Entra dinero que no es de la actividad. Va a la cuenta del titular, no a los ingresos: lo que haya que
        declarar lo recoge el resumen para la renta según el tratamiento elegido (`economia_fiscal`)."""
        from .. import economia

        categoria = economia.categoria(con, d.get("categoria"), "ingreso")
        importe = _importe(d.get("importe"), "El importe")
        banco = _banco(con, d.get("banco"), "Dónde entra", ("banco", "socio") if es_grupo(con) else ("banco",))
        tratamiento = (d.get("tratamiento") or "").strip() or categoria["tratamiento"]
        if tratamiento not in _FISCALES:
            raise DatoInvalido("Elige cómo va en la renta.", campo="tratamiento")
        retencion = _importe(d.get("retencion"), "La retención", opcional=True) or 0
        coste = _importe(d.get("coste"), "Lo que te costó", opcional=True) or 0
        if retencion and tratamiento != "capital_mobiliario":
            raise DatoInvalido("La retención solo se anota en dividendos e intereses.", campo="retencion")
        if coste and tratamiento != "venta_objeto":
            raise DatoInvalido("Lo que te costó solo se anota en la venta de un objeto.", campo="coste")
        detalle = [("Entra", importe)]
        if retencion:
            detalle += [("Retención practicada", retencion), ("Importe íntegro", importe + retencion)]
        if tratamiento == "venta_objeto":
            detalle += [("Te costó", coste), ("Ganancia" if importe >= coste else "Pérdida", importe - coste)]
        avisos = [] if tratamiento == "ninguno" else [f"{_FISCALES[tratamiento][0]}: {_FISCALES[tratamiento][1]}"]
        return Plan("ingreso_personal", fecha, concepto or categoria["nombre"], importe,
                    [Linea(_cuenta_de(banco), debe_cent=importe), Linea(CUENTA_PERSONAL, haber_cent=importe)],
                    detalle=detalle, ambito="personal", avisos=avisos,
                    datos_extra={"tratamiento": tratamiento, "integro_cent": importe + retencion,
                                 "retencion_cent": retencion, "coste_cent": coste,
                                 **_PrepararPersona._proyecto(con, d), **_PrepararPersona._de_inversion(con, d)})

    @staticmethod
    def _de_inversion(con, d) -> dict:
        if "inversion" not in d:
            return {}
        from .. import inversiones

        return {"inversion": inversiones.leer(con, d.get("inversion"), obligatoria=False)}

    @staticmethod
    def inversion_aporta(con, fecha, concepto, d) -> Plan:
        from .. import inversiones

        id_i = inversiones.leer(con, d.get("inversion"), obligatoria=True)
        nombre = inversiones.obtener(con, id_i)["nombre"]
        importe = _importe(d.get("importe"), "El importe")
        banco = _banco(con, d.get("banco"), "De dónde sale", ("banco", "socio") if es_grupo(con) else ("banco",))
        return Plan("inversion_aporta", fecha, concepto or f"Aportación a {nombre}", importe,
                    [Linea(CUENTA_INVERSIONES, debe_cent=importe), Linea(_cuenta_de(banco), haber_cent=importe)],
                    detalle=[("Invertido", importe)], ambito="personal",
                    datos_extra={"inversion": id_i, "invertido_cent": importe})

    @staticmethod
    def inversion_retira(con, fecha, concepto, d) -> Plan:
        from .. import inversiones

        id_i = inversiones.leer(con, d.get("inversion"), obligatoria=True)
        nombre = inversiones.obtener(con, id_i)["nombre"]
        importe = _importe(d.get("importe"), "Lo que entra en el banco")
        banco = _banco(con, d.get("banco"), "Dónde entra", ("banco", "socio") if es_grupo(con) else ("banco",))
        ganancia = _importe(d.get("ganancia"), "La ganancia", opcional=True) or 0
        perdida = _importe(d.get("perdida"), "La pérdida", opcional=True) or 0
        if ganancia and perdida:
            raise DatoInvalido("O ganancia o pérdida: no las dos.", campo="perdida")
        retencion = _importe(d.get("retencion"), "La retención", opcional=True) or 0
        resultado = ganancia - perdida
        # Lo que sale de lo invertido (al coste): lo que entra, más lo retenido, menos la ganancia
        invertido = importe + retencion - resultado
        queda = inversiones.resumen(con, id_i)["invertido"]
        if invertido <= 0:
            raise DatoInvalido("Con esa ganancia no saldría nada de lo invertido: revisa los importes.",
                               campo="ganancia")
        avisos = []
        if invertido > queda:
            avisos.append(f"Sacas {_eur(invertido)} € de lo invertido y en «{nombre}» solo constan {_eur(queda)} € "
                          "aportados: revisa la ganancia o apunta antes lo que falte por aportar.")
        lineas = [Linea(_cuenta_de(banco), debe_cent=importe), Linea(CUENTA_INVERSIONES, haber_cent=invertido)]
        neto = importe - invertido                        # = ganancia − retención: lo que gana (o pierde) lo personal
        if neto > 0:
            lineas.append(Linea(CUENTA_PERSONAL, haber_cent=neto))
        elif neto < 0:
            lineas.append(Linea(CUENTA_PERSONAL, debe_cent=-neto))
        detalle = [("Entra en el banco", importe), ("Sale de lo invertido", invertido)]
        if retencion:
            detalle.append(("Retención practicada", retencion))
        detalle.append(("Ganancia" if resultado >= 0 else "Pérdida", abs(resultado)))
        return Plan("inversion_retira", fecha, concepto or f"Retirada de {nombre}", importe, lineas, detalle=detalle,
                    ambito="personal", avisos=avisos,
                    datos_extra={"inversion": id_i, "invertido_cent": invertido, "ganancia_cent": resultado,
                                 "retencion_cent": retencion})

    @staticmethod
    def _proyecto(con, d) -> dict:
        """P25: {"proyecto", "partida"} del campo «Proyecto» («proyecto» o «proyecto|partida»); vacío si no lleva."""
        if not (d.get("proyecto") or "").strip():
            return {"proyecto": None, "partida": None} if "proyecto" in d else {}
        from .. import proyectos

        return proyectos.leer_destino(con, d.get("proyecto"))

    @staticmethod
    def _con_quien(con, d) -> tuple[str, str]:
        """(cuenta, nombre) de la entidad vinculada del movimiento (P25: cada una con su cuenta). Sin vínculos, la 5521
        y «la comunidad», como en P24; con uno solo, ese; con varios, hay que elegir."""
        from .. import imputaciones as imp

        activos = imp.vinculos(con, "socio")
        id_v = (d.get("vinculo") or "").strip()
        if id_v:
            v = next((x for x in activos if x["id"] == id_v), None)
            if v is None:
                raise DatoInvalido("Esa entidad ya no está vinculada.", campo="vinculo")
        elif len(activos) == 1:
            v = activos[0]
        elif not activos:
            return CUENTA_COMUNIDAD, "la comunidad"
        else:
            raise DatoInvalido("Elige con qué entidad vinculada.", campo="vinculo")
        return imp.cuenta_de(v), v["nombre"]

    @staticmethod
    def es_de_la_comunidad(con, fecha, concepto, d) -> Plan:
        importe = _importe(d.get("importe"), "El importe")
        banco = _banco(con, d.get("banco"), "Banco")
        sale = (d.get("sentido") or "sale") == "sale"
        cuenta, quien = _PrepararPersona._con_quien(con, d)
        lineas = ([Linea(cuenta, debe_cent=importe), Linea(_cuenta_de(banco), haber_cent=importe)] if sale
                  else [Linea(_cuenta_de(banco), debe_cent=importe), Linea(cuenta, haber_cent=importe)])
        return Plan("es_de_la_comunidad", fecha, concepto or f"Es de {quien}", importe, lineas,
                    detalle=[(f"Me debe {quien}" if sale else f"Le debo a {quien}", importe)])

    @staticmethod
    def de_la_comunidad(con, fecha, concepto, d) -> Plan:
        importe = _importe(d.get("importe"), "El importe")
        pago = (d.get("sentido") or "sale") == "sale"      # la otra entidad pagó algo mío: le debo
        cuenta, quien = _PrepararPersona._con_quien(con, d)
        lineas = ([Linea(CUENTA_PERSONAL, debe_cent=importe), Linea(cuenta, haber_cent=importe)] if pago
                  else [Linea(cuenta, debe_cent=importe), Linea(CUENTA_PERSONAL, haber_cent=importe)])
        return Plan("de_la_comunidad", fecha, concepto or f"Movimiento de {quien}", importe, lineas,
                    ambito="personal", detalle=[(f"Le debo a {quien}" if pago else f"Me debe {quien}", importe)])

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
