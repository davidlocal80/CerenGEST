"""P22: la entrada para Claude.

Una persona le pide algo a Claude con sus palabras («apunta la visita de hoy a la obra de…») y CerenGEST lo recibe
como una **propuesta** que esa persona revisa y confirma en pantalla. Claude prepara; la persona decide.

Reglas (las de `docs/plan/P22_entrada_claude.md`):

- Todo lo que escribe Claude va a `claude_propuestas` y no cambia nada del estudio. Confirmar es cosa de una persona,
  en pantalla, con la función de siempre y con sus permisos: aquí no hay ninguna herramienta que confirme.
- La entrada es de este equipo y está **apagada de partida**. La enciende un socio en «Este equipo»; lo que proponga
  Claude consta como pedido por él. La clave con la que llama el puente está en el almacén de credenciales de
  Windows (nunca en la base ni en la configuración de Claude); en la base solo queda su huella.
- Lo que Claude puede leer es poco y está tasado, y cada lectura queda anotada en `claude_lecturas`.
- La lista de herramientas es cerrada (`claude_herramientas.HERRAMIENTAS`): nada de facturas, contabilidad,
  impuestos, usuarios, claves, copias, sincronización, configuración ni borrados.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

from . import usuarios as us
from .bd import ahora, nuevo_id, transaccion
from .claude_herramientas import CABECERA, NOMBRE_CLAVE, NOMBRE_EQUIPO, SERVICIO_CLAVE  # noqa: F401 (se usan fuera)
from .terceros import DatoInvalido

META = "claude_entrada"                 # en metadatos; es de este equipo: no se sincroniza

AVISO = ("Al encenderla, Claude (la aplicación de escritorio o Claude Code de este ordenador) podrá leer el código, "
         "el título y el nombre del cliente de tus expedientes abiertos, los tipos de trabajo de las horas y los "
         "hitos por facturar del expediente que le nombres, y dejar propuestas que tú confirmas en pantalla. "
         "Lo que le dictes y lo que lea sale de este ordenador: va al servicio de Claude. No puede confirmar nada "
         "ni tocar facturas, contabilidad, impuestos, usuarios, claves, copias ni configuración. Lo que proponga "
         "constará como pedido por ti.")


class EntradaApagada(Exception):
    """La entrada no está encendida en este equipo (o quien la encendió ya no puede usarla)."""


class HerramientaDesconocida(Exception):
    """Se ha pedido algo que no está en la lista cerrada de herramientas."""


# --- La clave y el identificador de este equipo (almacén de credenciales de Windows) -----------------------------------

def _leer(nombre: str) -> str | None:
    import keyring

    return keyring.get_password(SERVICIO_CLAVE, nombre)


def _guardar(nombre: str, valor: str) -> None:
    import keyring

    keyring.set_password(SERVICIO_CLAVE, nombre, valor)


def clave_del_equipo() -> str | None:
    """La clave de la entrada en este equipo. La lee también el puente (`claude_puente`)."""
    return _leer(NOMBRE_CLAVE)


def id_equipo() -> str | None:
    return _leer(NOMBRE_EQUIPO)


def _huella(clave: str) -> str:
    return hashlib.sha256(clave.encode("utf-8")).hexdigest()


# --- Encendida o apagada ------------------------------------------------------------------------------------------------

def _meta(con) -> dict:
    fila = con.execute("SELECT valor FROM metadatos WHERE clave = ?", (META,)).fetchone()
    try:
        datos = json.loads(fila[0]) if fila else {}
    except ValueError:
        return {}
    return datos if isinstance(datos, dict) else {}


def estado(con) -> dict:
    """Cómo está la entrada en este equipo. Solo lee.

    Está encendida si un socio la encendió aquí (la huella guardada es la de la clave de este equipo: una base
    copiada a otro ordenador llega apagada) y ese socio sigue pudiendo usarla."""
    datos = _meta(con)
    usuario, huella = datos.get("usuario"), datos.get("huella")
    clave = clave_del_equipo() if huella else None
    encendida = bool(usuario and clave and secrets.compare_digest(_huella(clave), huella) and id_equipo()
                     and puede_usarla(con, usuario))
    fila = us.obtener(con, usuario) if usuario else None
    return {"encendida": encendida, "usuario": usuario if encendida else None,
            "nombre": fila["nombre"] if fila and encendida else None, "desde": datos.get("desde") if encendida else None,
            # Encendida en su día, pero ya no vale: otra clave en este equipo, base traída de otro o socio de baja.
            "caducada": bool(usuario) and not encendida}


def puede_usarla(con, usuario: str | None) -> bool:
    """Primera versión (decisión de David, 23/11/2026): solo socios, con el módulo «Claude» en edición."""
    return us.es_socio(con, usuario) and us.puede(con, usuario, "claude", 2)


def encender(con, usuario: str | None) -> None:
    """La enciende `usuario` en este equipo: desde ahora, lo que proponga Claude consta como pedido por él."""
    if not puede_usarla(con, usuario):
        raise DatoInvalido("La entrada para Claude solo la puede encender un socio.")
    clave = clave_del_equipo()
    if not clave:
        clave = secrets.token_urlsafe(32)
        _guardar(NOMBRE_CLAVE, clave)
    if not id_equipo():
        _guardar(NOMBRE_EQUIPO, secrets.token_hex(8))
    _fijar(con, {"usuario": usuario, "desde": ahora(), "huella": _huella(clave)})


def apagar(con) -> None:
    with transaccion(con):
        con.execute("DELETE FROM metadatos WHERE clave = ?", (META,))


def cambiar_clave(con, usuario: str | None) -> None:
    """Clave nueva para este equipo (la anterior deja de valer al momento). El puente la lee solo del almacén."""
    if not estado(con)["encendida"]:
        raise DatoInvalido("La entrada para Claude está apagada: no hay clave que cambiar.")
    if not puede_usarla(con, usuario):
        raise DatoInvalido("La clave de la entrada para Claude solo la puede cambiar un socio.")
    clave = secrets.token_urlsafe(32)
    _guardar(NOMBRE_CLAVE, clave)
    _fijar(con, {**_meta(con), "huella": _huella(clave)})


def _fijar(con, datos: dict) -> None:
    with transaccion(con):
        con.execute("INSERT INTO metadatos (clave, valor) VALUES (?, ?)"
                    " ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor",
                    (META, json.dumps(datos, ensure_ascii=False)))


def clave_valida(con, recibida: str | None) -> bool:
    """La clave que trae una llamada es la de este equipo (y la entrada está encendida)."""
    clave = clave_del_equipo()
    return bool(recibida and clave and estado(con)["encendida"]
                and secrets.compare_digest(clave.encode("utf-8"), recibida.encode("utf-8")))


# --- Llamadas -----------------------------------------------------------------------------------------------------------

def llamar(con, herramienta: str, argumentos: dict | None, **entorno) -> dict:
    """Atiende una llamada del puente: una de las herramientas de la lista cerrada, a nombre de quien encendió la
    entrada. Lanza `EntradaApagada`, `HerramientaDesconocida` o `DatoInvalido` (con un mensaje para Claude)."""
    e = estado(con)
    if not e["encendida"]:
        raise EntradaApagada()
    funcion = _HERRAMIENTAS.get(herramienta)
    if funcion is None:
        raise HerramientaDesconocida(herramienta)
    if not isinstance(argumentos, dict):
        raise DatoInvalido("Los datos de la llamada no se entienden.")
    return funcion(con, e["usuario"], argumentos, **entorno)


# nombre de la herramienta → función(con, usuario, argumentos, **entorno) → dict. Se rellena más abajo.
_HERRAMIENTAS: dict = {}

MAX_TEXTO = 4000                        # caracteres de cualquier texto que llegue de Claude


def _texto(argumentos: dict, campo: str, *, obligatorio: bool = False, maximo: int = MAX_TEXTO) -> str:
    valor = argumentos.get(campo)
    if valor is None:
        valor = ""
    if not isinstance(valor, str):
        raise DatoInvalido(f"«{campo}» tiene que ser un texto.")
    valor = valor.strip()
    if obligatorio and not valor:
        raise DatoInvalido(f"Falta «{campo}».")
    if len(valor) > maximo:
        raise DatoInvalido(f"«{campo}» es demasiado largo (máximo {maximo} caracteres).")
    return valor


def _sin_sobras(argumentos: dict, *admitidos: str) -> None:
    sobran = sorted(set(argumentos) - set(admitidos))
    if sobran:
        raise DatoInvalido(f"Esta herramienta no admite: {', '.join(sobran)}.")


def _exigir_modulo(con, usuario: str, modulo: str, nivel: int = 1) -> None:
    if not us.puede(con, usuario, modulo, nivel):
        raise DatoInvalido(f"Quien encendió la entrada no tiene acceso a «{us.MODULOS[modulo]}» en CerenGEST.")


# --- Lo que Claude puede leer: poco, tasado y anotado -------------------------------------------------------------------
# Regla 5 de la fase: el código, el título y el nombre del cliente de los expedientes abiertos que ve ese usuario,
# los tipos de trabajo de las horas y los hitos por facturar del expediente que se nombre. Nada más.

ESTADOS_ABIERTOS = {"presupuesto": "presupuesto (sin aceptar todavía)", "encargo": "encargo en curso"}


def _anotar_lectura(con, usuario: str, consulta: str, detalle: str | None, filas: int) -> None:
    with transaccion(con):
        con.execute("INSERT INTO claude_lecturas (id, momento, usuario, consulta, detalle, filas) VALUES (?,?,?,?,?,?)",
                    (nuevo_id(), ahora(), usuario, consulta, detalle or None, filas))


def _abiertos(con, usuario: str) -> list:
    """Los expedientes abiertos que ve ese usuario (los mismos que le ofrecen las pantallas de horas y agenda)."""
    sql, params = us.filtro_expedientes(con, usuario)
    return con.execute(
        "SELECT e.id, e.codigo, e.titulo, e.estado, t.nombre AS cliente FROM expedientes e"
        " LEFT JOIN terceros t ON t.id = e.cliente_id WHERE e.estado IN ('presupuesto', 'encargo')" + sql
        + " ORDER BY e.codigo DESC", params).fetchall()


def _expediente(con, usuario: str, codigo: str):
    """El expediente abierto con ese código, si ese usuario lo ve. El mensaje es el mismo exista o no: no se
    confirma a Claude lo que la persona no ve."""
    codigo = (codigo or "").strip()
    iguales = [e for e in _abiertos(con, usuario) if e["codigo"].upper() == codigo.upper()] if codigo else []
    if len(iguales) != 1:
        raise DatoInvalido(f"«{codigo}» no es el código de uno de los expedientes abiertos de esta persona. "
                           "Consulta «expedientes_abiertos».")
    return iguales[0]


def _leer_expedientes(con, usuario: str, argumentos: dict, **_entorno) -> dict:
    _sin_sobras(argumentos, "buscar")
    _exigir_modulo(con, usuario, "expedientes")
    buscar = _texto(argumentos, "buscar", maximo=80).lower()
    con_cliente = us.puede(con, usuario, "clientes", 1)       # solo el nombre, y solo si esa persona ve los clientes
    filas = []
    for e in _abiertos(con, usuario):
        cliente = (e["cliente"] or "") if con_cliente else ""
        if buscar and buscar not in f"{e['codigo']} {e['titulo']} {cliente}".lower():
            continue
        filas.append({"codigo": e["codigo"], "titulo": e["titulo"], "cliente": cliente,
                      "estado": ESTADOS_ABIERTOS[e["estado"]]})
    _anotar_lectura(con, usuario, "expedientes_abiertos", buscar, len(filas))
    return {"expedientes": filas}


def _leer_tipos_de_trabajo(con, usuario: str, argumentos: dict, **_entorno) -> dict:
    from . import horas

    _sin_sobras(argumentos)
    _exigir_modulo(con, usuario, "horas")
    actividades = [{"codigo": a["codigo"], "nombre": a["descripcion"]} for a in con.execute(
        "SELECT codigo, descripcion FROM actividades WHERE activo = 1 ORDER BY codigo")]
    tipos = [{"codigo": t, "nombre": horas.ETIQUETAS_TIPO[t]} for t in horas.TIPOS_EXPEDIENTE]
    _anotar_lectura(con, usuario, "tipos_de_trabajo", None, len(tipos) + len(actividades))
    return {"tipos_en_un_expediente": tipos, "actividades_sin_expediente": actividades}


def _hitos_pendientes(con, id_expediente: str) -> list:
    """Los mismos que ofrece la pantalla de la proforma, en su orden."""
    return con.execute("SELECT * FROM hitos_facturacion WHERE expediente_id = ? AND estado = 'pendiente'"
                       " ORDER BY orden", (id_expediente,)).fetchall()


def _leer_hitos(con, usuario: str, argumentos: dict, **_entorno) -> dict:
    _sin_sobras(argumentos, "expediente")
    _exigir_modulo(con, usuario, "honorarios")
    codigo = _texto(argumentos, "expediente", obligatorio=True, maximo=40)
    try:
        e = _expediente(con, usuario, codigo)
    except DatoInvalido:
        _anotar_lectura(con, usuario, "hitos_por_facturar", codigo, 0)
        raise
    # Sin importes: no hacen falta para elegir el hito, y los pone CerenGEST en la propuesta.
    hitos = [{"numero": n, "nombre": h["nombre"], "porcentaje": f"{h['pct'] * 100:g} %"}
             for n, h in enumerate(_hitos_pendientes(con, e["id"]), start=1)]
    _anotar_lectura(con, usuario, "hitos_por_facturar", e["codigo"], len(hitos))
    return {"expediente": e["codigo"], "hitos_por_facturar": hitos}


_HERRAMIENTAS.update(expedientes_abiertos=_leer_expedientes, tipos_de_trabajo=_leer_tipos_de_trabajo,
                     hitos_por_facturar=_leer_hitos)


def lecturas(con, limite: int = 100) -> list:
    """Lo que ha leído Claude en este estudio, de lo más reciente a lo más antiguo."""
    return con.execute("SELECT l.*, u.nombre AS nombre_usuario FROM claude_lecturas l"
                       " LEFT JOIN usuarios u ON u.id = l.usuario ORDER BY l.momento DESC LIMIT ?", (limite,)).fetchall()


# --- Las propuestas: lista cerrada de cinco -----------------------------------------------------------------------------
# Cada acción dice qué módulo hace falta, qué campos se enseñan (los mismos que se apuntarán) y cómo se prepara la
# propuesta con lo que manda Claude. Preparar solo comprueba y guarda la propuesta: no toca nada más.

MAX_PENDIENTES = 50                     # sin revisar a la vez: una conversación desbocada no llena la bandeja
CLASES_DIARIO = ("visita", "incidencia", "nota")    # las órdenes y asistencias (libro de órdenes) se escriben a mano
CLASES_AGENDA = {"reunion": "Reunión", "visita": "Visita", "llamada": "Llamada", "tarea": "Tarea",
                 "recordatorio": "Recordatorio", "formacion": "Formación", "otro": "Otro"}
_HORA = re.compile(r"([01]\d|2[0-3]):[0-5]\d")


@dataclass(frozen=True)
class Campo:
    """Un dato de la propuesta, tal como se enseña y se corrige en la bandeja."""
    nombre: str
    etiqueta: str
    clase: str = "texto"                # texto, area, fecha, hora, numero, opcion
    opciones: tuple = ()                # (valor, etiqueta) de una «opcion»
    obligatorio: bool = False
    ayuda: str = ""


@dataclass(frozen=True)
class Accion:
    codigo: str
    nombre: str                         # «Entrada del diario de obra»
    modulo: str                         # el que hace falta, en edición, para proponerla, verla y confirmarla
    herramienta: str                    # el nombre con el que la ve Claude
    expediente: str                     # «si», «no» u «opcional»
    campos: tuple
    preparar: Callable                  # (con, usuario, argumentos) → (datos, id del expediente o None)


def _fecha(argumentos: dict, campo: str, *, hoy_si_falta: bool = False, obligatoria: bool = False) -> str:
    texto = _texto(argumentos, campo, maximo=10)
    if not texto:
        if obligatoria:
            raise DatoInvalido(f"Falta «{campo}» (AAAA-MM-DD).")
        return date.today().isoformat() if hoy_si_falta else ""
    try:
        return date.fromisoformat(texto).isoformat()
    except ValueError as exc:
        raise DatoInvalido(f"«{campo}» no es una fecha (AAAA-MM-DD): «{texto}».") from exc


def _opcion(argumentos: dict, campo: str, validas, por_defecto: str) -> str:
    valor = _texto(argumentos, campo, maximo=40) or por_defecto
    if valor not in validas:
        raise DatoInvalido(f"«{campo}» tiene que ser uno de: {', '.join(validas)}.")
    return valor


def _hora(argumentos: dict, campo: str) -> str:
    texto = _texto(argumentos, campo, maximo=5)
    if texto and not _HORA.fullmatch(texto):
        raise DatoInvalido(f"«{campo}» no es una hora (HH:MM): «{texto}».")
    return texto


def _horas(valor) -> str:
    """Las horas de un parte, como se escriben en la pantalla («2,5»). Admite 2.5, «2,5» y «2:30»."""
    if isinstance(valor, bool) or not isinstance(valor, (int, float, str)) or valor == "":
        raise DatoInvalido("Faltan las «horas» (por ejemplo 2,5).")
    texto = str(valor).strip().lower().removesuffix("horas").removesuffix("h").strip()
    try:
        if m := re.fullmatch(r"(\d{1,2}):([0-5]\d)", texto):
            h = (Decimal(m[1]) + Decimal(m[2]) / Decimal(60)).quantize(Decimal("0.01"))
        else:
            h = Decimal(texto.replace(",", "."))
    except InvalidOperation as exc:
        raise DatoInvalido(f"«{valor}» no son unas horas (por ejemplo 2,5 o 2:30).") from exc
    if not h.is_finite() or not 0 < h <= 24:
        raise DatoInvalido("Las horas tienen que estar entre 0 y 24.")
    return format(h.normalize(), "f").replace(".", ",")


def _preparar_diario(con, usuario: str, a: dict):
    _sin_sobras(a, "expediente", "clase", "texto", "fecha", "asistentes", "proxima_visita")
    e = _expediente(con, usuario, _texto(a, "expediente", obligatorio=True, maximo=40))
    return {"clase": _opcion(a, "clase", CLASES_DIARIO, "visita"), "fecha": _fecha(a, "fecha", hoy_si_falta=True),
            "texto": _texto(a, "texto", obligatorio=True), "asistentes": _texto(a, "asistentes", maximo=300),
            "proxima_visita": _fecha(a, "proxima_visita")}, e["id"]


def _preparar_horas(con, usuario: str, a: dict):
    from . import horas

    _sin_sobras(a, "fecha", "horas", "expediente", "actividad", "tipo", "nota")
    persona = us.persona_de(con, usuario)
    if persona is None:
        raise DatoInvalido("Quien encendió la entrada no está ligado a ninguna persona del estudio: no se le pueden "
                           "proponer horas. Se liga en CerenGEST, en Usuarios y permisos.")
    fecha = _fecha(a, "fecha", hoy_si_falta=True)
    if fecha > date.today().isoformat():
        raise DatoInvalido("No se pueden apuntar horas de días futuros.")
    codigo, actividad = _texto(a, "expediente", maximo=40), _texto(a, "actividad", maximo=40).upper()
    if bool(codigo) == bool(actividad):
        raise DatoInvalido("Las horas van a un «expediente» o a una «actividad» (gestión, comercial, formación…): "
                           "uno de los dos, no ambos.")
    datos = {"fecha": fecha, "horas": _horas(a.get("horas")), "nota": _texto(a, "nota", maximo=300),
             "persona_id": persona["id"]}
    if codigo:
        e = _expediente(con, usuario, codigo)
        return {**datos, "destino": f"e:{e['id']}", "tipo": _opcion(a, "tipo", horas.TIPOS_EXPEDIENTE, "TECNICO")}, e["id"]
    if not con.execute("SELECT 1 FROM actividades WHERE codigo = ? AND activo = 1", (actividad,)).fetchone():
        raise DatoInvalido(f"«{actividad}» no es una actividad. Consulta «tipos_de_trabajo».")
    if _texto(a, "tipo", maximo=40):
        raise DatoInvalido("El «tipo» solo vale para las horas de un expediente; en una actividad no se pone.")
    return {**datos, "destino": f"a:{actividad}", "tipo": "GESTION"}, None


def _preparar_nota(con, usuario: str, a: dict):
    from . import notas

    _sin_sobras(a, "expediente", "clase", "texto", "fecha")
    e = _expediente(con, usuario, _texto(a, "expediente", obligatorio=True, maximo=40))
    return {"clase": _opcion(a, "clase", notas.CLASES, "nota"), "fecha": _fecha(a, "fecha", hoy_si_falta=True),
            "texto": _texto(a, "texto", obligatorio=True)}, e["id"]


def _preparar_proforma(con, usuario: str, a: dict):
    """El hito lo elige Claude; el concepto, la base, el IVA y la retención los pone CerenGEST, como el formulario
    de la proforma cuando se abre desde ese hito."""
    _sin_sobras(a, "expediente", "hito", "notas")
    e = _expediente(con, usuario, _texto(a, "expediente", obligatorio=True, maximo=40))
    pendientes = _hitos_pendientes(con, e["id"])
    numero = a.get("hito")
    if isinstance(numero, bool) or not isinstance(numero, int) or not 1 <= numero <= len(pendientes):
        raise DatoInvalido("«hito» es el número del hito en la lista de «hitos_por_facturar» de ese expediente"
                           + (f" (del 1 al {len(pendientes)})." if pendientes else ": no tiene ninguno por facturar."))
    return datos_de_proforma(con, e["id"], pendientes[numero - 1]["id"], _texto(a, "notas", maximo=500)), e["id"]


def datos_de_proforma(con, id_expediente: str, id_hito: str, notas: str = "") -> dict:
    """Lo que propone el formulario de la proforma abierto desde ese hito, con los importes como se escriben."""
    from . import proformas
    from .documentos import euros

    de_hito = proformas.propuesta_de_hito(con, id_hito)
    return {"hito_id": id_hito, "fecha": date.today().isoformat(), "concepto": de_hito["concepto"],
            "base": euros(Decimal(de_hito["base_cent"]) / 100)[:-2], "iva_pct": f"{de_hito['iva_pct']:f}",
            "ret_pct": str(proformas.retencion_propuesta(con, id_expediente)), "pedido": "", "notas": notas}


def _preparar_agenda(con, usuario: str, a: dict):
    _sin_sobras(a, "titulo", "fecha", "clase", "hora_inicio", "hora_fin", "lugar", "nota", "expediente", "aviso_dias")
    codigo = _texto(a, "expediente", maximo=40)
    aviso = a.get("aviso_dias", 0)
    if isinstance(aviso, bool) or not isinstance(aviso, int) or not 0 <= aviso <= 365:
        raise DatoInvalido("«aviso_dias» es un número de días, de 0 a 365.")
    inicio, fin = _hora(a, "hora_inicio"), _hora(a, "hora_fin")
    if fin and not inicio:
        raise DatoInvalido("Con «hora_fin» hace falta también «hora_inicio».")
    return {"clase": _opcion(a, "clase", CLASES_AGENDA, "recordatorio"),
            "titulo": _texto(a, "titulo", obligatorio=True, maximo=200), "fecha": _fecha(a, "fecha", obligatoria=True),
            "hora_inicio": inicio, "hora_fin": fin, "lugar": _texto(a, "lugar", maximo=200),
            "nota": _texto(a, "nota"), "aviso_dias": str(aviso), "visibilidad": "estudio"}, \
        (_expediente(con, usuario, codigo)["id"] if codigo else None)


def _preparar_tarea(con, usuario: str, a: dict):
    """P18: una tarea del tablero para quien encendió la entrada (su persona del estudio, si la tiene)."""
    _sin_sobras(a, "titulo", "detalle", "expediente", "dia_previsto", "vence", "horas_previstas", "prioridad")
    codigo = _texto(a, "expediente", maximo=40)
    horas_p = a.get("horas_previstas")
    persona = us.persona_de(con, usuario)
    return {"titulo": _texto(a, "titulo", obligatorio=True, maximo=200), "detalle": _texto(a, "detalle"),
            "dia_previsto": _fecha(a, "dia_previsto"), "vence": _fecha(a, "vence"),
            "horas_previstas": _horas(horas_p) if horas_p not in (None, "") else "",
            "prioridad": _opcion(a, "prioridad", ("alta", "normal", "baja"), "normal"),
            "persona_id": persona["id"] if persona else ""},         (_expediente(con, usuario, codigo)["id"] if codigo else None)


def _acciones() -> dict:
    from . import agenda_anotaciones, horas, notas, obra

    fecha = Campo("fecha", "Fecha", "fecha", obligatorio=True)
    return {a.codigo: a for a in (
        Accion("diario_obra", "Entrada del diario de obra", "obra", "proponer_entrada_diario_obra", "si", (
            Campo("clase", "Qué es", "opcion", tuple((c, obra.CLASES[c]) for c in CLASES_DIARIO), obligatorio=True),
            fecha, Campo("texto", "Lo que ha pasado", "area", obligatorio=True),
            Campo("asistentes", "Asistentes"), Campo("proxima_visita", "Próxima visita", "fecha")), _preparar_diario),
        Accion("parte_horas", "Parte de horas", "horas", "proponer_parte_horas", "opcional", (
            fecha, Campo("horas", "Horas", "numero", obligatorio=True),
            Campo("tipo", "Tipo de trabajo", "opcion", tuple(horas.ETIQUETAS_TIPO.items()), obligatorio=True,
                  ayuda="En una actividad sin expediente es siempre «Gestión»."),
            Campo("nota", "Nota")), _preparar_horas),
        Accion("nota_expediente", "Nota en el bloc del expediente", "expedientes", "proponer_nota_expediente", "si", (
            Campo("clase", "Qué es", "opcion", tuple(notas.CLASES.items()), obligatorio=True), fecha,
            Campo("texto", "Texto", "area", obligatorio=True)), _preparar_nota),
        Accion("proforma_hito", "Proforma de un hito", "honorarios", "proponer_proforma_de_hito", "si", (
            fecha, Campo("concepto", "Concepto", "area", obligatorio=True),
            Campo("base", "Base imponible (€)", "numero", obligatorio=True),
            Campo("iva_pct", "IVA (%)", "numero", obligatorio=True), Campo("ret_pct", "Retención de IRPF (%)", "numero"),
            Campo("pedido", "Número de pedido del cliente"), Campo("notas", "Notas", "area")), _preparar_proforma),
        Accion("anotacion_agenda", "Anotación en la agenda", "agenda", "proponer_anotacion_agenda", "opcional", (
            Campo("clase", "Qué es", "opcion", tuple(CLASES_AGENDA.items()), obligatorio=True),
            Campo("titulo", "Título", obligatorio=True), fecha, Campo("hora_inicio", "Hora de inicio", "hora"),
            Campo("hora_fin", "Hora de fin", "hora"), Campo("lugar", "Lugar"), Campo("nota", "Nota", "area"),
            Campo("aviso_dias", "Avisar antes (días)", "numero"),
            Campo("visibilidad", "Quién la ve", "opcion", tuple(agenda_anotaciones.VISIBILIDADES.items()),
                  obligatorio=True)), _preparar_agenda),
        Accion("tarea", "Tarea del tablero", "obra", "proponer_tarea", "opcional", (
            Campo("titulo", "Qué hay que hacer", obligatorio=True), Campo("detalle", "Detalle", "area"),
            Campo("dia_previsto", "Día previsto", "fecha"), Campo("vence", "Vence", "fecha"),
            Campo("horas_previstas", "Horas previstas", "numero"),
            Campo("prioridad", "Prioridad", "opcion", (("alta", "Alta"), ("normal", "Normal"), ("baja", "Baja")),
                  obligatorio=True)), _preparar_tarea),
    )}


ACCIONES: dict[str, Accion] = _acciones()

AVISO_PROPUESTA = ("No está apuntado. Es una propuesta pendiente: la persona tiene que revisarla y confirmarla en "
                   "CerenGEST (Gestión → Propuestas de Claude). Díselo.")


def pendientes(con) -> int:
    return con.execute("SELECT count(*) FROM claude_propuestas WHERE estado = 'pendiente'").fetchone()[0]


def proponer(con, usuario: str, codigo: str, argumentos: dict) -> dict:
    """Deja una propuesta en la bandeja. No apunta nada: eso lo hace una persona al confirmarla en pantalla."""
    accion = ACCIONES[codigo]
    if not us.puede(con, usuario, accion.modulo, 2):
        raise DatoInvalido(f"Quien encendió la entrada no puede apuntar en «{us.MODULOS[accion.modulo]}» en CerenGEST.")
    peticion = _texto(argumentos, "peticion", maximo=500)
    de_documento = argumentos.get("de_documento", False)
    if not isinstance(de_documento, bool):
        raise DatoInvalido("«de_documento» es verdadero o falso.")
    propios = {k: v for k, v in argumentos.items() if k not in ("peticion", "de_documento")}
    datos, id_expediente = accion.preparar(con, usuario, propios)
    texto = json.dumps(datos, ensure_ascii=False, sort_keys=True)
    if pendientes(con) >= MAX_PENDIENTES:
        raise DatoInvalido(f"Hay {MAX_PENDIENTES} propuestas sin revisar en CerenGEST: no se admiten más hasta que la "
                           "persona confirme o descarte las que tiene.")
    if con.execute("SELECT 1 FROM claude_propuestas WHERE estado = 'pendiente' AND accion = ? AND datos = ?"
                   " AND COALESCE(expediente_id, '') = ?", (codigo, texto, id_expediente or "")).fetchone():
        raise DatoInvalido("Esa misma propuesta ya está en la bandeja, pendiente de confirmar: no se repite.")
    with transaccion(con):
        con.execute(
            "INSERT INTO claude_propuestas (id, accion, modulo, expediente_id, datos, peticion, de_documento, estado,"
            " pedido_por, preparado_por, equipo, creado) VALUES (?, ?, ?, ?, ?, ?, ?, 'pendiente', ?, 'Claude', ?, ?)",
            (nuevo_id(), codigo, accion.modulo, id_expediente, texto, peticion or None, int(de_documento), usuario,
             id_equipo() or "", ahora()))
    return {"estado": "pendiente de confirmar", "propuesta": accion.nombre, "aviso": AVISO_PROPUESTA,
            "pendientes_en_la_bandeja": pendientes(con)}


def _herramienta_de(codigo: str):
    def atender(con, usuario: str, argumentos: dict, **_entorno) -> dict:
        return proponer(con, usuario, codigo, argumentos)

    return atender


_HERRAMIENTAS.update({a.herramienta: _herramienta_de(a.codigo) for a in ACCIONES.values()})
