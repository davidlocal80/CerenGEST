"""Módulos activos de cada entidad (P24).

Cada entidad usa solo los módulos que necesita: una persona que lleva su economía personal no ve expedientes, obra,
nóminas ni modelos. Un módulo inactivo no sale en el menú ni en la ayuda y sus pantallas dan «no encontrado», para
todos los usuarios; los permisos de cada usuario siguen aplicándose dentro de lo activo.

- **Dónde se guarda:** `entidad_modulos` (una fila por módulo; sin fila, activo). Va en el compartimento de
  administración y en el paquete de los equipos limitados, para que todos los equipos escondan lo mismo.
- **Un solo filtro:** `usuarios.permisos` devuelve 0 en los módulos inactivos (permisos efectivos), y de ahí lo
  heredan el menú, Inicio, la agenda, los paneles, el buscador, Claude y «Preguntar a los datos». Las rutas, además,
  dan 404 (`web.permisos.existe`). La sincronización usa los permisos guardados, sin filtrar
  (`usuarios.permisos(..., efectivos=False)`): esconder un módulo no cambia las claves de nadie.
- **Quitar un módulo lo esconde; nunca borra sus datos.** Volver a activarlo lo enseña tal como estaba.
- **Revisión:** las entidades de una persona que vienen de antes de P24 tienen todos sus módulos hasta que la persona
  los revisa una vez (Configuración → Módulos); mientras, Inicio lo recuerda. Guardar la lista escribe todas las
  filas, también la de «configuracion», que es la marca de revisado.
"""

from __future__ import annotations

from .bd import ahora, transaccion
from .terceros import DatoInvalido

# Siempre activos: sin ellos no se puede administrar la entidad.
SIEMPRE = ("configuracion",)

# Lo que cada módulo necesita para funcionar (David, 25/11/2026: presupuestos arrastra expedientes).
DEPENDE = {
    "facturacion": ("contabilidad", "clientes"),
    "impuestos": ("contabilidad",),
    "personal": ("contabilidad",),
    "horas": ("expedientes",),
    "obra": ("expedientes",),
    "documentos": ("expedientes",),
    "honorarios": ("expedientes",),
    "expedientes": ("clientes",),
    # P25: lo gastado en un proyecto son los gastos de casa (economía personal)
    "proyectos": ("economia",),
}

# Módulos de partida de cada clase de entidad (pregunta 5 de P24, respuesta de David del 25/11/2026). La guía
# «Desde el móvil» no es un módulo: sale siempre, con los apartados de lo activo.
CLASES = {
    "estudio": "Estudio (todo)",
    "actividad": "Persona con actividad propia",
    "economia": "Solo economía personal",
    "organizarse": "Pareja o familia: organizarse",       # P25
}
_ACTIVIDAD = ("facturacion", "contabilidad", "impuestos", "bancos", "economia", "recibidas", "agenda",
              "honorarios", "expedientes", "clientes", "claude", "paneles", "configuracion", "proyectos")
_ECONOMIA = ("economia", "bancos", "recibidas", "agenda", "claude", "paneles", "configuracion", "proyectos")
# P25: una pareja o familia lleva sus cuentas comunes, su presupuesto, su agenda y sus proyectos; sin facturas ni
# modelos. Los proyectos vienen de partida también en la persona (David, 25/11/2026).
_ORGANIZARSE = ("economia", "bancos", "agenda", "paneles", "configuracion", "proyectos")


def _todos() -> tuple[str, ...]:
    from .usuarios import MODULOS

    return tuple(MODULOS)


def de_partida(clase: str) -> set[str]:
    """Módulos de partida de una clase de entidad («estudio», «actividad», «economia» u «organizarse»)."""
    if clase == "estudio":
        return set(_todos())
    if clase == "actividad":
        return set(_ACTIVIDAD)
    if clase == "economia":
        return set(_ECONOMIA)
    if clase == "organizarse":
        return set(_ORGANIZARSE)
    raise DatoInvalido("Elige qué vas a usar.", campo="clase")


def clase_de_partida(tipo: str | None) -> str:
    """La clase que se propone al crear según el tipo de entidad (la persona la cambia antes de crear)."""
    return {"persona_fisica": "actividad", "grupo": "organizarse"}.get(tipo or "", "estudio")


def activos(con) -> set[str]:
    """Módulos activos de la entidad (sin fila, activo)."""
    apagados = {f[0] for f in con.execute("SELECT modulo FROM entidad_modulos WHERE activo = 0")}
    return {m for m in _todos() if m not in apagados or m in SIEMPRE}


def activo(con, modulo: str) -> bool:
    if modulo in SIEMPRE:
        return True
    fila = con.execute("SELECT activo FROM entidad_modulos WHERE modulo = ?", (modulo,)).fetchone()
    return fila is None or bool(fila[0])


def revisados(con) -> bool:
    return con.execute("SELECT 1 FROM entidad_modulos WHERE modulo = 'configuracion'").fetchone() is not None


def por_revisar(con) -> bool:
    """La entidad de una persona que viene de antes de P24 y aún no ha revisado sus módulos."""
    from . import persona

    return persona.es_persona(con) and not revisados(con)


def resolver(antes: set[str], marcados: set[str]) -> tuple[set[str], list[str]]:
    """Aplica las dependencias a lo marcado. Devuelve (módulos finales, avisos en llano).

    - Si se quita un módulo que otro necesita, se quitan los dos (y se avisa).
    - Si se activa un módulo cuyo necesario estaba apagado, se activa también el necesario (y se avisa)."""
    from .usuarios import MODULOS

    final = set(marcados) | set(SIEMPRE)
    avisos: list[str] = []
    cambiado = True
    while cambiado:
        cambiado = False
        for modulo in sorted(final):
            for necesario in DEPENDE.get(modulo, ()):
                if necesario in final:
                    continue
                if necesario in antes:         # lo ha quitado la persona: se quita también el que lo necesita
                    final.discard(modulo)
                    avisos.append(f"«{MODULOS[modulo]}» necesita «{MODULOS[necesario]}»: se quitan los dos.")
                else:                          # lo ha activado: se activa también lo que necesita
                    final.add(necesario)
                    avisos.append(f"«{MODULOS[modulo]}» necesita «{MODULOS[necesario]}»: se activa también.")
                cambiado = True
                break
            if cambiado:
                break
    return final, avisos


def guardar(con, marcados, *, antes: set[str] | None = None) -> list[str]:
    """Deja activos los módulos marcados (con sus dependencias) y apagados los demás. Nunca borra datos.
    Devuelve los avisos de las dependencias."""
    marcados = set(marcados or ())
    desconocidos = marcados - set(_todos())
    if desconocidos:
        raise DatoInvalido("Módulo desconocido: " + ", ".join(sorted(desconocidos)) + ".")
    final, avisos = resolver(activos(con) if antes is None else antes, marcados)
    momento = ahora()
    with transaccion(con):
        for modulo in _todos():
            valor = 1 if modulo in final else 0
            con.execute("INSERT INTO entidad_modulos (modulo, activo, modificado) VALUES (?, ?, ?)"
                        " ON CONFLICT(modulo) DO UPDATE SET activo = excluded.activo, modificado = excluded.modificado"
                        " WHERE activo <> excluded.activo", (modulo, valor, momento))
    return avisos
