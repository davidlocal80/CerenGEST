"""Fase 8: modelos de la AEAT. Borrador → autorizar → fichero → presentado.

1. Borrador: CerenGEST calcula las casillas con la contabilidad y lo enseña como el impreso, con
   comprobaciones (errores que impiden autorizar y avisos que conviene mirar).
2. Autorizar: un socio lo revisa y lo autoriza. Se guarda una copia fija (casillas, registros y
   opciones) con su huella. El fichero solo sale de esa copia; si después cambian los datos, la
   huella ya no coincide y hay que volver a autorizar.
3. Fichero: con el diseño de registro de la AEAT de cada modelo, para importarlo en el formulario
   de la sede (303, 111) o presentarlo por TGVI online (349).
4. Presentado: se anota el justificante y la fecha; se apunta el pago (o la compensación) y, desde
   ese momento, las cuentas del modelo quedan bloqueadas en su periodo (contabilidad.modelo_presentado).

Diseños de registro usados (sede de la AEAT, «Diseños de registro»):
- 303: DR303e26v101.xlsx (ejercicio 2026 y siguientes, versión 1.01).
- 111: dr111e16v18.xls (versión 1.8).
- 130: DR130e15v12.xls (versión 1.2, P15).
- 349: Orden HAC/174/2020, anexo (ejercicio 2020 y siguientes).
"""

from __future__ import annotations


import hashlib
import json
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP

from .. import operaciones as op
from ..bd import ahora, nuevo_id, transaccion, usuario_actual
from ..terceros import DatoInvalido

from .comun import (  # noqa: F401
    Borrador, PERIODOS, VERSION_PROGRAMA, _avisos_trimestre, _cabecera, _cierre, _comprobar_largo, _dentro,
    _identificacion, _meta, an, diseno, nif9, num, pagina, sn, texto_aeat, vigente,
)
from .modelo_303 import (  # noqa: F401
    _borrador_303, _fichero_303,
)
from .modelo_111 import (  # noqa: F401
    _borrador_111, _fichero_111,
)
from .modelo_349 import (  # noqa: F401
    _borrador_349, _fichero_349,
)
from .modelo_390 import (  # noqa: F401
    _POR_TIPO_DED, _POR_TIPO_DEV, _borrador_390, _fichero_390,
)
from .modelo_347 import (  # noqa: F401
    _borrador_347, _fichero_347, obligado_347, operaciones_347,
)
from .modelo_190 import (  # noqa: F401
    _borrador_190, _fichero_190, _numero_declaracion, _provincia, _sustitutiva,
)
from .modelo_130 import (  # noqa: F401
    _borrador_130, _fichero_130,
)
from .modelo_184 import (  # noqa: F401
    INGRESOS_DE_LA_ACTIVIDAD, _borrador_184, _fichero_184, _pct184,
    _signo, atribucion, datos_130, rendimiento_fiscal,
)
from .flujo import (  # noqa: F401
    MODELOS, _como_rectificativa, _modelo, _periodo, _primer_banco, abrir_rectificacion, autorizar, borrador,
    cancelar_rectificacion, fichero, ha_cambiado, modelos_de, obtener, registrar_anterior, registrar_presentacion,
    resumen,
)
