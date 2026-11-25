"""Contabilidad para no contables: operaciones guiadas y «bolsas».

Nadie escribe asientos. Se elige qué ha pasado (factura emitida, cobro, gasto,
traspaso...), se rellena un formulario corto y CerenGEST:
  1. desglosa base, IVA y retención,
  2. genera el asiento de partida doble (contabilidad.registrar_asiento),
  3. lo enseña como «entra / sale» en cada bolsa, con palabras llanas.

Una bolsa es una o varias cuentas del PGC con un nombre llano y sus palabras
(un banco: entra / sale; los clientes: nos deben / nos pagan; Hacienda: a pagar /
a nuestro favor...). Cada cuenta pertenece a la bolsa con el prefijo más largo.

Las operaciones no se modifican: «deshacer» registra el asiento inverso y después
se apunta bien. Nota: el IVA se devenga al cobrar un anticipo de honorarios, así
que cobrar una proforma exige emitir la factura (Factura emitida + Cobro); la
«provisión de fondos» de aquí es solo para tasas y suplidos, que no llevan IVA.
"""

from __future__ import annotations


import json
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from ..bd import ahora, nuevo_id, transaccion, usuario_actual
from ..contabilidad import Linea, ejercicio_cerrado, a_centimos, anular_asiento, registrar_asiento
from ..terceros import DatoInvalido

D = Decimal

from .calculo import (  # noqa: F401
    _eur, _importe, _linea_iva, _p, _pct, _r, desglose_desde_total, leer_lineas_iva,
)
from .bolsas import (  # noqa: F401
    BOLSAS_INICIALES, CLASES, CUENTAS_NUEVAS, FRASES_OTRAS, PALABRAS, TIPO_GRUPO, TIPO_PERSONA, _bolsa, _codigo_bolsa,
    _cuenta_aportaciones_nueva, _cuenta_de, _cuenta_resultado_nueva, _nueva_subcuenta, _participacion,
    bolsa_de_cuenta, bolsas, cambiar_bolsa, cuenta_resultado, cuentas_aportaciones_socios, es_grupo, es_persona,
    frases_otras, nuevo_banco, nuevo_socio, participaciones, sembrar, separar_cuentas_socios,
)
from .tipos import (  # noqa: F401
    APARTADOS_184, CLASES_BIEN, CONCEPTO, CUENTAS_184, Campo, FECHA, GRUPOS_GASTO,
    JUSTIFICANTES, MANUTENCION, OTROS_184,
    OTROS_TIPOS, REPRESENTACION, SIN_REGULARIZACION, TIPOS, TIPOS_A_PAGAR, TIPOS_CIERRE, TIPOS_CON_OPCIONES, TIPOS_GASTO,
    TIPOS_INTERNACIONALES, TIPOS_OTROS, TIPOS_PERSONAL, TRATAMIENTOS, Tratamiento, VEHICULO, _AFECTACION, _CLASIFICAR, _INVERSION, _MONEDA,
    _MONEDAS, TIPOS_GASTO_PERSONA, apartado_184, tipos_gasto, tratamiento,
)
from .comun import (  # noqa: F401
    Plan, _banco, _dia_antes, _expediente, _fecha, _movimiento, _tercero, pendiente_compensar, pendiente_de,
    pendientes, trimestre_fechas, trimestres_recientes,
)
from .preparar_ingresos import (  # noqa: F401
    _PrepararIngresos,
)
from .preparar_gastos import (  # noqa: F401
    _PrepararGastos, _coste_gastos, _exceso_manutencion, _exceso_representacion,
)
from .preparar_socios_impuestos import (  # noqa: F401
    _PrepararSociosImpuestos,
)
from .preparar_otras import (  # noqa: F401
    PLAZOS, _PrepararOtras, facturas_a_favor, prestamos_vivos,
)
from .preparar_personal import (  # noqa: F401
    _PrepararPersonal,
)
from .preparar_persona import (  # noqa: F401
    CUENTA_PAGO_130, _PrepararPersona,
)
from .preparar import (  # noqa: F401
    _Preparar, preparar,
)
from .guardar import (  # noqa: F401
    _guardar, _sustituir_proforma, apuntar, deshacer, siguiente_factura,
)
from .consultas import (  # noqa: F401
    _fila, _nombres_cuentas, abrir_mas_opciones, asi_queda, cobrado_socio, iva_trimestre, movimientos, saldos,
)
from .iva import (  # noqa: F401
    CASILLAS_303, _CASILLAS_DEDUCIBLE, _CASILLAS_DEVENGADO, _orden_pct, iva_por_tipos, libro_registro,
    rellenar_iva_lineas, resumen_anual_iva,
)
from .bienes import (  # noqa: F401
    _amortizaciones, _insertar_bien, amortizado, baja_bien, bienes, cambiar_bien, cuota_amortizacion,
    plan_amortizacion,
)
from .amortizaciones import (  # noqa: F401
    apuntar_amortizaciones,
)
