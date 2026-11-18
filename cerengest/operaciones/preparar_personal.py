"""Preparar las operaciones de personal (P13): nómina del mes, pago de nóminas y pago de la Seguridad Social.

La nómina se escribe a mano (sus importes) o llega calculada por CerenGEST (P13B, `nominas_calculo`), con todo el
detalle en `datos.calculo` para el recibo de salarios y el fichero CRA. Asiento: sueldos (640) y Seguridad Social a
cargo de la empresa (642) contra la Seguridad Social (476, la del trabajador y la de la empresa), la retención de
IRPF (4751, entra en el 111 y en el 190 como rendimientos del trabajo) y lo que se le debe (465, el líquido).
"""

from __future__ import annotations

import json
import re

from ..contabilidad import Linea, saldo
from ..terceros import DatoInvalido
from .bolsas import _cuenta_de
from .calculo import _eur, _importe
from .comun import Plan, _banco, pendiente_de


def _empleado(con, id_e: str | None):
    e = con.execute("""SELECT e.*, p.nombre FROM empleados e JOIN personas_equipo p ON p.id = e.persona_id
                       WHERE e.id = ?""", (id_e or "",)).fetchone()
    if e is None:
        raise DatoInvalido("Elige la persona.", campo="empleado")
    return e


class _PrepararPersonal:
    @staticmethod
    def nomina(con, fecha, concepto, d) -> Plan:
        e = _empleado(con, d.get("empleado"))
        mes = (d.get("mes") or fecha[:7]).strip()
        if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", mes):
            raise DatoInvalido("Escribe el mes de la nómina (AAAA-MM).", campo="mes")
        if mes < e["fecha_alta"][:7] or (e["fecha_baja"] and mes > e["fecha_baja"][:7]):
            raise DatoInvalido(f"{e['nombre']} no estaba de alta en {mes}.", campo="mes")
        if con.execute("SELECT 1 FROM operaciones WHERE tipo = 'nomina' AND estado = 'activa'"
                       " AND json_extract(datos, '$.empleado') = ? AND json_extract(datos, '$.mes') = ?",
                       (e["id"], mes)).fetchone():
            raise DatoInvalido(f"La nómina de {mes} de {e['nombre']} ya está apuntada.", campo="mes")
        calculo = d.get("calculo")
        if isinstance(calculo, str) and calculo.strip():
            try:
                calculo = json.loads(calculo)
            except ValueError as exc:
                raise DatoInvalido("El cálculo de la nómina no se puede leer: vuelve a calcularla.") from exc
        if calculo:
            if calculo.get("empleado") != e["id"] or calculo.get("mes") != mes:
                raise DatoInvalido("El cálculo es de otra persona u otro mes: vuelve a calcularla.", campo="mes")
            bruto, ss_trabajador = int(calculo["bruto_cent"]), int(calculo["ss_trabajador_cent"])
            irpf, ss_empresa = int(calculo["irpf_cent"]), int(calculo["ss_empresa_cent"])
            tributable = int(calculo.get("tributable_cent", bruto))
        else:
            bruto = _importe(d.get("bruto"), "El bruto")
            ss_trabajador = _importe(d.get("ss_trabajador"), "La Seguridad Social del trabajador", opcional=True)
            irpf = _importe(d.get("irpf"), "La retención de IRPF", opcional=True)
            ss_empresa = _importe(d.get("ss_empresa"), "La Seguridad Social de la empresa", opcional=True)
            tributable = bruto
        liquido = bruto - ss_trabajador - irpf
        if liquido < 0:
            raise DatoInvalido("La Seguridad Social y la retención no pueden pasar del bruto.", campo="bruto")
        lineas = [Linea("640", debe_cent=bruto)] if bruto else []
        if ss_empresa:
            lineas.append(Linea("642", debe_cent=ss_empresa))
        if ss_trabajador + ss_empresa:
            lineas.append(Linea("476", haber_cent=ss_trabajador + ss_empresa))
        if irpf:
            lineas.append(Linea("4751", haber_cent=irpf))
        if liquido:
            lineas.append(Linea("465", haber_cent=liquido))
        return Plan("nomina", fecha, concepto or f"Nómina de {mes} · {e['nombre']}", liquido, lineas,
                    referencia=mes, pendiente=liquido > 0,
                    detalle=[("Bruto", bruto), ("Seguridad Social del trabajador", -ss_trabajador),
                             ("Retención de IRPF (al 111)", -irpf), ("Líquido a pagar", liquido),
                             ("Seguridad Social de la empresa (gasto)", ss_empresa),
                             ("Coste total para CEREN", bruto + ss_empresa)],
                    datos_extra={"empleado": e["id"], "mes": mes, "bruto_cent": bruto, "ss_trabajador_cent": ss_trabajador,
                                 "irpf_cent": irpf, "ss_empresa_cent": ss_empresa, "tributable_cent": tributable,
                                 **({"calculo": calculo} if calculo else {})})

    @staticmethod
    def pago_nomina(con, fecha, concepto, d) -> Plan:
        n = con.execute("SELECT * FROM operaciones WHERE id = ? AND tipo = 'nomina' AND estado = 'activa'",
                        (d.get("nomina") or "",)).fetchone()
        if n is None:
            raise DatoInvalido("Elige la nómina que se paga.", campo="nomina")
        pendiente = pendiente_de(con, n)
        if pendiente <= 0:
            raise DatoInvalido("Esa nómina ya está pagada.", campo="nomina")
        importe = _importe(d.get("importe"), "El importe", opcional=True) or pendiente
        if importe > pendiente:
            raise DatoInvalido(f"Solo quedan {_eur(pendiente)} € por pagar de esa nómina.", campo="importe")
        b = _banco(con, d.get("banco"), "De dónde sale")
        return Plan("pago_nomina", fecha, concepto or f"Pago: {n['concepto']}", importe,
                    [Linea("465", debe_cent=importe), Linea(_cuenta_de(b), haber_cent=importe)],
                    referencia=n["referencia"], vinculo_id=n["id"],
                    detalle=[("Pendiente antes", pendiente), ("Pagado", importe), ("Queda", pendiente - importe)])

    @staticmethod
    def pago_seguridad_social(con, fecha, concepto, d) -> Plan:
        debido = -saldo(con, "476")
        importe = _importe(d.get("importe"), "El importe", opcional=True) or debido
        if importe <= 0:
            raise DatoInvalido("No hay Seguridad Social pendiente de pagar.", campo="importe")
        b = _banco(con, d.get("banco"), "De dónde sale")
        mes = (d.get("mes") or "").strip()
        return Plan("pago_seguridad_social", fecha, concepto or f"Seguridad Social{(' de ' + mes) if mes else ''}",
                    importe, [Linea("476", debe_cent=importe), Linea(_cuenta_de(b), haber_cent=importe)],
                    referencia=mes or None,
                    detalle=[("Pendiente con la Seguridad Social", debido), ("Pagado", importe),
                             ("Queda", debido - importe)])
