"""Autorización de la web por módulo, cerrada por defecto (P2).

Cada *endpoint* pertenece a un módulo (`usuarios.MODULOS`), resuelto por el prefijo más largo de
`MODULO_DE_PREFIJO`. Ver (`GET`) exige nivel 1 y cambiar (cualquier otro método), nivel 2. **Un endpoint sin módulo
declarado da 403**: quien añada una ruta está obligado a decidir su módulo (lo comprueba una prueba).

Fuera de la comprobación: lo estático, la entrada y la salida, «¿Quién eres?», Inicio (enseña solo lo permitido) y
la API de la extensión (usa su propia clave). Lo marcado en `SOLO_SOCIOS` exige además el perfil de socio.
"""

from __future__ import annotations

import html
import re
from urllib.parse import urlsplit

from .. import usuarios as us

LIBRES = ("static", "entrar", "entrar_nuevo", "salir", "quien", "inicio", "api_aeat_", "mi_contrasena")

# Administrar usuarios, copias, exportaciones y claves: solo socios.
SOLO_SOCIOS = ("usuario", "copia", "exportar", "clave_de_recuperacion", "actividad", "expediente_acceso")

MODULO_DE_PREFIJO = {
    # expedientes
    "expediente": "expedientes",
    "historial": "expedientes",        # el historial de cada ficha comprueba además el módulo de lo que enseña
    # clientes
    "tercero": "clientes",
    # honorarios
    "presupuesto": "honorarios",
    "pem_": "honorarios",
    "proforma": "honorarios",
    "costes_obras": "honorarios",
    # horas
    "horas": "horas",
    # documentos
    "documento": "documentos",
    # contabilidad
    "contabilidad": "contabilidad",
    "asiento": "contabilidad",
    "bancos": "contabilidad",
    "recibido": "contabilidad",
    "internacional": "contabilidad",
    "vivienda": "contabilidad",
    # impuestos
    "modelo": "impuestos",
    # configuración
    "contabilidad_bolsas": "configuracion",
    "calculadora": "configuracion",
    "categorias": "configuracion",
    "tecnico": "configuracion",
    "equipo": "configuracion",
    "este_equipo": "configuracion",
    "estudio": "configuracion",
    "usuario": "configuracion",
    "actividad": "configuracion",
    "copia": "configuracion",
    "exportar": "configuracion",
    "clave_de_recuperacion": "configuracion",
}


def libre(endpoint: str | None) -> bool:
    e = endpoint or ""
    return any(e == p or (p.endswith("_") and e.startswith(p)) for p in LIBRES)


def modulo_de(endpoint: str | None) -> str | None:
    endpoint = endpoint or ""
    mejor, largo = None, 0
    for prefijo, modulo in MODULO_DE_PREFIJO.items():
        if endpoint.startswith(prefijo) and len(prefijo) > largo:
            mejor, largo = modulo, len(prefijo)
    return mejor


def solo_socios(endpoint: str | None) -> bool:
    return (endpoint or "").startswith(SOLO_SOCIOS)


def nivel_exigido(metodo: str) -> int:
    return 1 if metodo in ("GET", "HEAD") else 2


def permitido(con, usuario: str | None, endpoint: str | None, metodo: str) -> bool:
    if libre(endpoint):
        return True
    modulo = modulo_de(endpoint)
    if modulo is None or usuario is None:
        return False
    if solo_socios(endpoint) and not us.es_socio(con, usuario):
        return False
    return us.permiso(con, usuario, modulo) >= nivel_exigido(metodo)


# --- Formularios que no se pueden enviar -------------------------------------------------------------
# Quien solo tiene consulta ve los datos pero no los formularios de cambio: en cada `<form method="post">` cuyo
# destino no le está permitido se envuelve el contenido en `<fieldset disabled class="consulta">` (casillas
# deshabilitadas y botones ocultos por CSS). Lo decide el destino de cada formulario, así una pantalla con partes
# de varios módulos (la ficha del expediente) deja enviar solo las suyas. El servidor lo vuelve a comprobar.

_FORM = re.compile(r"(<form\b[^>]*>)(.*?)(</form>)", re.S | re.I)
_ATRIBUTO = re.compile(r'\b(method|action)\s*=\s*"([^"]*)"', re.I)


def desactivar_formularios(cuerpo: str, ruta_actual: str, resolver, puede_enviar) -> str:
    """`resolver(ruta) -> endpoint | None`; `puede_enviar(endpoint) -> bool`."""

    def sustituir(m: re.Match) -> str:
        apertura, contenido, cierre = m.groups()
        atributos = {k.lower(): html.unescape(v) for k, v in _ATRIBUTO.findall(apertura)}
        if atributos.get("method", "get").lower() != "post":
            return m.group(0)
        ruta = urlsplit(atributos.get("action") or ruta_actual).path or ruta_actual
        if puede_enviar(resolver(ruta)):
            return m.group(0)
        return f'{apertura}<fieldset disabled class="consulta">{contenido}</fieldset>{cierre}'

    return _FORM.sub(sustituir, cuerpo)
