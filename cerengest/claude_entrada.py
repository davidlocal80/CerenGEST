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


# --- La bandeja: ver, corregir, confirmar y descartar -------------------------------------------------------------------
# Confirmar es lo único que apunta algo, y lo hace una persona en pantalla: con la función de la pantalla de siempre,
# sus mismas comprobaciones y los permisos de quien confirma. Nada de esto es alcanzable desde la entrada del puente.

ESTADOS = {"pendiente": "Pendientes", "confirmada": "Confirmadas", "descartada": "Descartadas"}
DIAS_AVISO = 7                          # las propuestas no caducan; se avisa de las que llevan más sin revisar
EQUIPO_DEMO = "demo"                    # las propuestas de ejemplo de la demo: se confirman en cualquier equipo
NO_EXISTE = "Esa propuesta no existe."


def _ve(con, usuario: str | None, p) -> bool:
    """Una propuesta la ve quien tiene su módulo y, si es de un expediente, ve ese expediente."""
    return us.puede(con, usuario, p["modulo"], 1) and (p["expediente_id"] is None
                                                      or us.ve_expediente(con, usuario, p["expediente_id"]))


def _titulo(accion: Accion, d: dict) -> str:
    """Una línea para la lista, con lo propuesto."""
    def corto(texto: str) -> str:
        texto = " ".join((texto or "").split())
        return texto if len(texto) <= 90 else texto[:89] + "…"

    etiquetas = {c.nombre: dict(c.opciones) for c in accion.campos if c.clase == "opcion"}
    if accion.codigo in ("diario_obra", "nota_expediente"):
        return f"{etiquetas['clase'].get(d['clase'], d['clase'])}: {corto(d['texto'])}"
    if accion.codigo == "parte_horas":
        return f"{d['horas']} h" + (f" · {corto(d['nota'])}" if d.get("nota") else "")
    if accion.codigo == "proforma_hito":
        return f"{d['base']} € + IVA · {corto(d['concepto'])}"
    return f"{etiquetas['clase'].get(d['clase'], d['clase'])}: {corto(d['titulo'])}"


def _vista(con, p, hoy: date | None = None) -> dict:
    accion = ACCIONES[p["accion"]]
    datos = json.loads(p["datos"])
    apuntado = json.loads(p["apuntado"]) if p["apuntado"] else None
    e = con.execute("SELECT codigo, titulo FROM expedientes WHERE id = ?", (p["expediente_id"],)).fetchone() \
        if p["expediente_id"] else None
    nombres = dict(con.execute("SELECT id, nombre FROM usuarios WHERE id IN (?, ?)",
                               (p["pedido_por"], p["resuelto_por"] or "")).fetchall())
    dias = ((hoy or date.today()) - date.fromisoformat(p["creado"][:10])).days
    return {**dict(p), "accion_nombre": accion.nombre, "modulo_nombre": us.MODULOS[p["modulo"]], "datos": datos,
            "apuntado": apuntado, "titulo": _titulo(accion, apuntado or datos),
            "expediente": f"{e['codigo']} · {e['titulo']}" if e else "",
            "pedido_por_nombre": nombres.get(p["pedido_por"], p["pedido_por"]),
            "resuelto_por_nombre": nombres.get(p["resuelto_por"], p["resuelto_por"]),
            "dias": dias, "vieja": p["estado"] == "pendiente" and dias > DIAS_AVISO,
            # Solo se confirma en el equipo donde se pidió: en los demás se ve (así no se apunta dos veces).
            "aqui": bool(p["equipo"]) and (p["equipo"] == id_equipo() or _de_la_demo(con, p))}


def _de_la_demo(con, p) -> bool:
    """Una propuesta de ejemplo, en la entidad de demostración (para probar la bandeja sin conectar a Claude)."""
    return p["equipo"] == EQUIPO_DEMO and con.execute(
        "SELECT 1 FROM metadatos WHERE clave = 'id' AND valor = ?", (EQUIPO_DEMO,)).fetchone() is not None


def proponer_ejemplos(con, usuario: str = "david") -> None:
    """Dos propuestas pendientes para la demo: una visita de obra y la proforma de un hito."""
    def id_de(codigo):
        fila = con.execute("SELECT id FROM expedientes WHERE codigo = ?", (codigo,)).fetchone()
        return fila[0] if fila else None

    ejemplos = []
    if e1 := id_de("E26_001"):
        ejemplos.append(("diario_obra", e1, "apunta la visita de hoy a la obra de Ogíjares: se ha hormigonado el forjado",
                         {"clase": "visita", "fecha": date.today().isoformat(), "asistentes": "",
                          "texto": "Visita de obra. Se ha hormigonado el forjado de planta primera; el encargado "
                                   "confirma el desencofrado para dentro de tres semanas.", "proxima_visita": ""}))
    if e4 := id_de("E26_004"):
        hitos = _hitos_pendientes(con, e4)
        if len(hitos) > 1:
            ejemplos.append(("proforma_hito", e4, "prepara la proforma del proyecto básico de la vivienda de La Granja",
                             datos_de_proforma(con, e4, hitos[1]["id"])))
    with transaccion(con):
        for accion, id_e, peticion, datos in ejemplos:
            con.execute(
                "INSERT INTO claude_propuestas (id, accion, modulo, expediente_id, datos, peticion, pedido_por, equipo,"
                " creado) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (nuevo_id(), accion, ACCIONES[accion].modulo, id_e, json.dumps(datos, ensure_ascii=False, sort_keys=True),
                 peticion, usuario, EQUIPO_DEMO, ahora()))


def lista(con, usuario: str | None, estado: str = "pendiente") -> list[dict]:
    if estado not in ESTADOS:
        estado = "pendiente"
    orden = "creado" if estado == "pendiente" else "resuelto DESC"
    filas = con.execute(f"SELECT * FROM claude_propuestas WHERE estado = ? ORDER BY {orden} LIMIT 300", (estado,))
    return [_vista(con, p) for p in filas.fetchall() if _ve(con, usuario, p)]


def resumen(con, usuario: str | None) -> dict:
    """Para el aviso de Inicio: cuántas esperan (de las que ve ese usuario) y cuántas llevan más de siete días."""
    vistas = lista(con, usuario) if us.puede(con, usuario, "claude", 1) else []
    return {"pendientes": len(vistas), "viejas": sum(1 for p in vistas if p["vieja"])}


def obtener(con, id_propuesta: str, usuario: str | None) -> dict:
    p = con.execute("SELECT * FROM claude_propuestas WHERE id = ?", (id_propuesta,)).fetchone()
    if p is None or not _ve(con, usuario, p):
        raise DatoInvalido(NO_EXISTE)       # el mismo mensaje exista o no: lo que no se ve, no existe
    return _vista(con, p)


def opciones_de_destino(con, usuario: str | None, p: dict) -> dict:
    """Lo que se puede elegir al corregir: los expedientes abiertos que ve quien confirma (y el propuesto) y, para
    las horas, las actividades."""
    abiertos = [(e["id"], f"{e['codigo']} · {e['titulo']}") for e in _abiertos(con, usuario)]
    for id_e in (p["expediente_id"], (p["apuntado"] or {}).get("expediente_id")):      # aunque ya no esté abierto
        if id_e and id_e not in dict(abiertos):
            e = con.execute("SELECT codigo, titulo FROM expedientes WHERE id = ?", (id_e,)).fetchone()
            abiertos.insert(0, (id_e, f"{e['codigo']} · {e['titulo']}" if e else id_e))
    actividades = [(a["codigo"], a["descripcion"]) for a in con.execute(
        "SELECT codigo, descripcion FROM actividades WHERE activo = 1 ORDER BY codigo")] \
        if p["accion"] == "parte_horas" else []
    return {"expedientes": abiertos, "actividades": actividades, "clase": ACCIONES[p["accion"]].expediente}


def _pendiente_y_de_aqui(con, id_propuesta: str, usuario: str | None) -> dict:
    p = obtener(con, id_propuesta, usuario)
    if p["estado"] != "pendiente":
        raise DatoInvalido("Esa propuesta ya está confirmada o descartada.")
    if not p["aqui"]:
        raise DatoInvalido("Esta propuesta se pidió en otro equipo: se confirma o se descarta allí.")
    return p


def _resolver(con, p: dict, usuario: str, estado: str, **mas) -> None:
    columnas = {"estado": estado, "resuelto_por": usuario, "resuelto": ahora(), **mas}
    con.execute(f"UPDATE claude_propuestas SET {', '.join(f'{c} = ?' for c in columnas)} WHERE id = ?",
                [*columnas.values(), p["id"]])


def descartar(con, id_propuesta: str, usuario: str | None) -> None:
    """No se apunta nada y la propuesta queda, descartada, con quién lo hizo (no se borra)."""
    p = _pendiente_y_de_aqui(con, id_propuesta, usuario)
    if not us.puede(con, usuario, p["modulo"], 2):
        raise DatoInvalido(f"No tienes permiso para apuntar en «{p['modulo_nombre']}»: no puedes descartarla.")
    with transaccion(con):
        _resolver(con, p, usuario, "descartada")


def _corregido(accion: Accion, datos: dict, cambios: dict | None) -> dict:
    """Los datos que se van a apuntar: los propuestos, con lo que la persona haya corregido en el formulario."""
    final = dict(datos)
    for campo in accion.campos:
        if cambios is not None and campo.nombre in cambios:
            final[campo.nombre] = str(cambios[campo.nombre] or "").strip()
        if campo.clase == "opcion" and final.get(campo.nombre) not in dict(campo.opciones):
            raise DatoInvalido(f"Elige «{campo.etiqueta}».", campo=campo.nombre)
    return final


def _numero(texto: str, campo: str, etiqueta: str) -> Decimal:
    try:
        return Decimal((texto or "0").replace("%", "").strip().replace(",", ".") or "0")
    except InvalidOperation as exc:
        raise DatoInvalido(f"«{etiqueta}» no es un número.", campo=campo) from exc


def _apuntar_diario(con, usuario, d, id_expediente, entorno):
    from . import obra, visitas_movil

    comunes = dict(texto=d["texto"], fecha=d["fecha"], asistentes=d["asistentes"], proxima_visita=d["proxima_visita"])
    nombres = [n for n in entorno.get("adjuntos") or () if n]
    if nombres:
        # Fotos y notas de voz de «Entrada/Visitas», elegidas por la persona al confirmar: como «Visitas desde el
        # móvil». Claude no las ve ni las elige.
        if d["clase"] != "visita":
            raise DatoInvalido("Las fotos y notas de voz de la entrada solo se adjuntan a una visita.", campo="clase")
        hecho = visitas_movil.recoger(con, id_expediente, entorno.get("carpeta_documentos"),
                                      entorno.get("carpeta_recibidos"), nombres, **comunes)
        return "obra_diario", hecho["entrada"], [f"«{n}» está en el diario, pero no se ha podido apartar de la carpeta "
                                                 "de entrada: quítalo a mano." for n in hecho["sin_mover"]]
    return "obra_diario", obra.anotar(con, id_expediente, clase=d["clase"],
                                      carpeta_expedientes=entorno.get("carpeta_documentos"), **comunes), []


def _apuntar_horas(con, usuario, d, id_expediente, entorno):
    from . import horas

    # Como la pantalla de horas: quien solo ve sus expedientes solo apunta sus propias horas.
    propia = us.persona_de(con, usuario)
    if us.expedientes_visibles(con, usuario) is not None and (propia is None or propia["id"] != d["persona_id"]):
        raise DatoInvalido("Estas horas son de otra persona: las confirma ella o un socio.")
    actividad = None if id_expediente else (d["destino"][2:] or None)
    tipo = d["tipo"] if id_expediente else "GESTION"
    return "partes_horas", horas.registrar(con, d["fecha"], d["persona_id"], d["horas"], expediente_id=id_expediente,
                                           actividad=actividad, tipo=tipo, nota=d["nota"] or None), []


def _apuntar_nota(con, usuario, d, id_expediente, entorno):
    from . import notas

    return "notas_expediente", notas.crear(con, id_expediente, fecha=d["fecha"], clase=d["clase"], texto=d["texto"]), []


def _apuntar_proforma(con, usuario, d, id_expediente, entorno):
    """Como el formulario de la proforma abierto desde su hito. Queda como cualquier proforma: pendiente de factura."""
    from . import proformas
    from .expedientes import leer_numero

    try:
        base = leer_numero(d["base"]) * 100
    except (InvalidOperation, ValueError) as exc:
        raise DatoInvalido(f"«{d['base']}» no es un importe válido.", campo="base") from exc
    if base != base.to_integral_value():
        raise DatoInvalido(f"El importe {d['base']} tiene más de dos decimales.", campo="base")
    return "proformas", proformas.crear(
        con, id_expediente, concepto=d["concepto"], base_cent=int(base),
        iva_pct=_numero(d["iva_pct"], "iva_pct", "IVA"), hito_id=d["hito_id"], fecha=d["fecha"] or None,
        notas=d["notas"].strip() or None, ret_pct=_numero(d["ret_pct"], "ret_pct", "Retención"),
        pedido=d["pedido"]), []


def _apuntar_agenda(con, usuario, d, id_expediente, entorno):
    from . import agenda, agenda_anotaciones

    ctx = agenda.contexto(con, usuario)
    datos = {k: d[k] for k in ("clase", "titulo", "fecha", "hora_inicio", "hora_fin", "lugar", "nota", "aviso_dias",
                               "visibilidad")}
    # Como la anotación nueva de la pantalla: quien la apunta figura como participante.
    id_evento = agenda_anotaciones.guardar(
        con, {**datos, "expediente_id": id_expediente or "", "participantes": [ctx.persona] if ctx.persona else []}, ctx)
    return "agenda_eventos", id_evento, agenda_anotaciones.avisos_al_guardar(con, id_evento)


_APUNTAR = {"diario_obra": _apuntar_diario, "parte_horas": _apuntar_horas, "nota_expediente": _apuntar_nota,
            "proforma_hito": _apuntar_proforma, "anotacion_agenda": _apuntar_agenda}


def confirmar(con, id_propuesta: str, usuario: str | None, cambios: dict | None = None, **entorno) -> dict:
    """Apunta lo propuesto (con lo corregido en `cambios`) y deja la propuesta confirmada, con quién lo hizo y qué
    apunte salió. Si la función de siempre rechaza algo, no cambia nada y la propuesta sigue pendiente.

    `cambios` son los campos del formulario; `cambios['destino']` es el expediente («e:<id>») o la actividad
    («a:<código>») elegidos. `entorno`: carpetas de este equipo y, en una visita, los adjuntos elegidos."""
    p = _pendiente_y_de_aqui(con, id_propuesta, usuario)
    accion = ACCIONES[p["accion"]]
    if not us.puede(con, usuario, accion.modulo, 2):
        raise DatoInvalido(f"No tienes permiso para apuntar en «{p['modulo_nombre']}»: no puedes confirmarla.")
    final = _corregido(accion, p["datos"], cambios)
    # El destino: el propuesto, o el que elija quien confirma entre los que ve.
    if cambios is not None and "destino" in cambios:
        destino = str(cambios["destino"] or "").strip()           # vacío: sin expediente (si la acción lo admite)
    else:
        destino = f"e:{p['expediente_id']}" if p["expediente_id"] else p["datos"].get("destino", "")
    id_expediente = destino[2:] if destino.startswith("e:") else None
    if id_expediente and (not con.execute("SELECT 1 FROM expedientes WHERE id = ?", (id_expediente,)).fetchone()
                          or not us.ve_expediente(con, usuario, id_expediente)):
        raise DatoInvalido("Ese expediente no existe.", campo="destino")
    if accion.expediente == "si" and not id_expediente:
        raise DatoInvalido("Elige el expediente.", campo="destino")
    if accion.codigo == "parte_horas":
        if not id_expediente and not destino.startswith("a:"):
            raise DatoInvalido("Elige el expediente o la actividad de las horas.", campo="destino")
        final["destino"] = destino
    with transaccion(con):
        tabla, id_creado, avisos = _APUNTAR[accion.codigo](con, usuario, final, id_expediente, entorno)
        corregido = final != p["datos"] or (id_expediente or None) != p["expediente_id"]
        _resolver(con, p, usuario, "confirmada", tabla_creada=tabla, id_creado=id_creado,
                  apuntado=json.dumps({**final, "expediente_id": id_expediente}, ensure_ascii=False, sort_keys=True)
                  if corregido else None)
    return {"tabla": tabla, "id": id_creado, "expediente_id": id_expediente, "avisos": avisos, "corregido": corregido}
