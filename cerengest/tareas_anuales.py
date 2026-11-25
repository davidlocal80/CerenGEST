"""Tareas de cada enero (P16): lo que hay que repetir todos los años, para que no dependa de la memoria de nadie.

La lista es del programa (`TAREAS`); en la base solo se guarda lo que alguien marca (`tareas_anuales`: año, tarea,
quién, cuándo y una nota). Por eso el 1 de enero la lista del año nuevo aparece entera y sin marcar sin que nadie
escriba nada. Marcar y desmarcar queda en el historial de cambios, como todo.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .bd import ahora, id_fijo, transaccion, usuario_actual
from .terceros import DatoInvalido

ANIO_INICIAL = 2026          # el primer año con lista (el programa empieza a usarse en 2026)


@dataclass(frozen=True)
class Tarea:
    codigo: str               # no se cambia nunca: va guardado en la base
    titulo: str               # admite {anio} y {aa} (dos cifras)
    detalle: str
    donde: tuple = ()         # (endpoint, etiqueta) de las pantallas donde se hace, si es dentro de CerenGEST


TAREAS = [
    Tarea("series_aeat", "Crear en la aplicación de la AEAT las series de facturas de {anio} (F{aa}_ y R{aa}_)",
          "En la aplicación de facturación de la AEAT, antes de emitir la primera factura del año. CerenGEST "
          "numera las facturas del año con esa serie.", (("contabilidad_facturas", "Facturas emitidas"),)),
    Tarea("precios", "Factor de actualización de precios y precios cerrados de {anio}",
          "Los honorarios se calculan en euros de 2025 por el factor del año; los precios cerrados (certificados, "
          "informes) se repasan uno a uno.", (("calculadora_config", "Calculadora y tarifas anuales"),)),
    Tarea("costes_obra", "Módulos del Catastro y fuentes de coste de obra de {anio}",
          "Archivo de módulos del Catastro del año (referencias/catastro_modulos_<año>.csv) y fuentes de coste "
          "(referencias/costes_referencia.json: la referencia nueva del año y el IPC definitivo del anterior). Los "
          "cambia quien lleve el programa.", (("costes_obras", "Costes de obras"),)),
    Tarea("visado", "Tarifas de visado de los colegios y precio base del COAL de {anio}",
          "Las tarifas de visado se usan en los presupuestos; el precio base, en la estimación del presupuesto de "
          "obra.", (("calculadora_config", "Calculadora y tarifas anuales"),)),
    Tarea("festivos_costes", "Festivos de {anio} y costes de personas e indirectos (coste hora)",
          "Festivos nacionales, autonómicos y locales del año, y lo que cuesta cada persona y el estudio: de ahí "
          "sale el coste por hora.", (("personas_estudio", "Personas del estudio"),)),
    Tarea("limites", "Límites fiscales de {anio}",
          "Manutención diaria (también en el extranjero), kilometraje exento, 1 % de gastos de representación, bienes de escaso valor, tabla de amortización, "
          "umbral del 347 y gastos de difícil justificación. Están en el archivo de límites del año "
          "(referencias/limites_<año>.json), con la fuente de cada uno: se comprueba que siguen vigentes y, si "
          "cambian, se hace el archivo del año nuevo."),
    Tarea("convenio", "Tablas y precios del convenio de {anio}",
          "Cuando el boletín provincial publique la revisión salarial del año: deja el PDF en la carpeta «convenios» "
          "del proyecto de CerenGEST y pide a una sesión de Claude Code que siga los pasos de convenios/LEEME.md. "
          "Pasa a las tablas el salario, los pluses, la paga extra, la jornada anual, la hora extra, el kilometraje, "
          "las dietas y el teletrabajo, cada dato con la página del boletín y «a revisar»; no se conecta a nada de "
          "fuera. Llega con el siguiente instalador: en Tablas de nóminas, «Cargar las tablas que trae CerenGEST» "
          "(no pisa lo cambiado a mano), coteja cada dato con el boletín y márcalo vigente. Si aún no hay tablas "
          "nuevas, «Copiar la tabla» del año anterior (queda a revisar).", (("personal_tablas", "Tablas de nóminas"),)),
    Tarea("disenos_aeat", "Diseños de registro de los modelos de la AEAT",
          "Antes del primer trimestre: comprobar en la sede de la AEAT si han cambiado los diseños de los modelos "
          "que CerenGEST prepara (303, 111, 349, 390, 190, 184 y 347) y sus plazos.",
          (("modelos_pantalla", "Modelos de impuestos"),)),
    Tarea("lector", "Lector con Claude: modelo, precios y tope mensual",
          "Comprobar que el modelo que usa el lector sigue disponible, sus precios y el tope de gasto del mes.",
          (("este_equipo", "Este equipo"),)),
    Tarea("copia_accesos", "Probar a restaurar una copia y revisar quién tiene acceso",
          "En «Copias y claves», pulsar «Probar» en una copia reciente. En «Usuarios y permisos», repasar los "
          "usuarios y los equipos dados de alta: dar de baja lo que ya no se use.",
          (("copias_pantalla", "Copias y claves"), ("usuarios_pantalla", "Usuarios y permisos"))),
    Tarea("programa", "Actualizar las piezas del programa y hacer un instalador nuevo",
          "Lo hace quien lleve el programa: actualizar las dependencias, volver a fijarlas "
          "(requisitos-fijados.txt), pasar la suite completa, hacer el instalador e instalarlo en todos los "
          "equipos el mismo día.", (("sincronizacion_pantalla", "Sincronización: versión de cada equipo"),)),
]
_POR_CODIGO = {t.codigo: t for t in TAREAS}


def anios(hoy: date | None = None) -> list[int]:
    """Años con lista, del actual hacia atrás."""
    actual = (hoy or date.today()).year
    return list(range(max(actual, ANIO_INICIAL), ANIO_INICIAL - 1, -1))


def _comprobar_anio(anio: int, hoy: date | None = None) -> int:
    try:
        anio = int(anio)
    except (TypeError, ValueError):
        raise DatoInvalido("El año no es válido.") from None
    if anio not in anios(hoy):
        raise DatoInvalido(f"No hay lista de tareas de {anio}: la de cada año aparece el 1 de enero.")
    return anio


def lista(con, anio: int, hoy: date | None = None) -> list[dict]:
    """Las tareas de `anio`, con lo que se haya marcado."""
    anio = _comprobar_anio(anio, hoy)
    marcas = {f["codigo"]: f for f in con.execute("SELECT * FROM tareas_anuales WHERE anio = ?", (anio,))}
    nombres = {f["id"]: f["nombre"] for f in con.execute("SELECT id, nombre FROM usuarios")}
    textos = {"anio": anio, "aa": f"{anio % 100:02d}"}
    resultado = []
    for t in TAREAS:
        m = marcas.get(t.codigo)
        resultado.append({"codigo": t.codigo, "titulo": t.titulo.format(**textos), "detalle": t.detalle,
                          "donde": t.donde, "hecha": bool(m and m["hecha"]), "nota": (m["nota"] if m else "") or "",
                          "quien": nombres.get(m["usuario_id"], m["usuario_id"]) if m and m["usuario_id"] else "",
                          "cuando": m["momento"] if m else None})
    return resultado


def marcar(con, anio: int, codigo: str, hecha: bool, nota: str = "", hoy: date | None = None) -> None:
    """Marca la tarea como hecha (o la vuelve a dejar pendiente), con quién, cuándo y una nota."""
    anio = _comprobar_anio(anio, hoy)
    if codigo not in _POR_CODIGO:
        raise DatoInvalido("Esa tarea no está en la lista.")
    nota = (nota or "").strip()
    if len(nota) > 500:
        raise DatoInvalido("La nota es demasiado larga (500 letras como mucho).", campo="nota")
    with transaccion(con):
        con.execute(
            "INSERT INTO tareas_anuales (id, anio, codigo, hecha, usuario_id, momento, nota) VALUES (?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(id) DO UPDATE SET hecha = excluded.hecha, usuario_id = excluded.usuario_id,"
            " momento = excluded.momento, nota = excluded.nota",
            (id_fijo("tarea_anual", anio, codigo), anio, codigo, 1 if hecha else 0, usuario_actual.get(), ahora(),
             nota or None))


def pendientes(con, anio: int | None = None, hoy: date | None = None) -> int:
    """Cuántas tareas del año (por defecto, el actual) quedan por marcar."""
    anio = anio or (hoy or date.today()).year
    if anio < ANIO_INICIAL:
        return 0
    hechas = con.execute("SELECT count(*) FROM tareas_anuales WHERE anio = ? AND hecha = 1 AND codigo IN "
                         f"({', '.join('?' for _ in TAREAS)})", (anio, *[t.codigo for t in TAREAS])).fetchone()[0]
    return len(TAREAS) - hechas


def aviso(con, hoy: date | None = None) -> str | None:
    """El aviso de Inicio: sale desde el 1 de enero y mientras quede algo por marcar."""
    hoy = hoy or date.today()
    quedan = pendientes(con, hoy.year, hoy)
    if not quedan:
        return None
    return (f"Tareas de {hoy.year}: queda{'n' if quedan > 1 else ''} {quedan} de {len(TAREAS)} por hacer "
            "(series de la AEAT, precios, festivos, límites fiscales…).")
