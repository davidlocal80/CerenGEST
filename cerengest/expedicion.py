"""Expedir, rectificar y anular facturas desde CerenGEST (P23). Es lo único del programa que numera una factura.

Decisión de David del 25/11/2026: el programa expide las facturas desde la proforma, sin VERI*FACTU (no se envía nada
a la AEAT, sin código QR ni firma), acercándose al estándar en lo que protege:

- **Numeración única para todo el estudio**, por serie y año (F27_001…, rectificativas R27_001…), desde el número que
  fija un socio (`fijar_inicio`). Desde ahí esas series son solo del programa: no se teclean a mano.
- **Cada factura guarda su registro de facturación en el formato oficial de la AEAT** (`registros_aeat`), con la
  huella SHA-256 encadenada de su especificación: una sola cadena para la entidad. La anulación es otro registro de
  la cadena; nada se cambia ni se borra (lo impiden los disparadores de M78 y la sincronización).
- **Lo expide una persona** con permiso, en pantalla: en la comunidad, solo un socio. Nunca el programa solo ni Claude.
- **Su apunte es el de siempre** («Factura emitida» o «Factura rectificativa emitida», con `operaciones.apuntar`):
  cobros, remesas, modelos y paneles no notan la diferencia.
- **Fecha de expedición: la del día**, que no puede ser anterior a la de la última factura de su serie.
- **Dos equipos sin conexión** pueden llegar a dar el mismo número: se conservan las dos y se avisa
  (`facturas_expedidas.avisos`). **Una copia restaurada** que va por detrás no expide: el último número de cada
  serie queda también en el archivo de este equipo (`equipo.json`).
"""

from __future__ import annotations

import json
import re
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from decimal import Decimal

from .bd import ahora, nuevo_id, transaccion, usuario_actual
from .terceros import DatoInvalido

LETRA = {"factura": "F", "rectificativa": "R"}
TIPOS_RECTIFICATIVA = {
    "R1": "Error en la factura o cambio en la base (descuento, devolución, resolución o precio rebajado)",
    "R4": "Otra causa",
    "R3": "Impago del cliente (crédito incobrable, art. 80.Cuatro de la Ley del IVA)",
    "R2": "Cliente en concurso de acreedores (art. 80.Tres de la Ley del IVA)",
}
FORMAS = {"I": "Por diferencias: la rectificativa lleva solo lo que cambia",
          "S": "Por sustitución: la rectificativa lleva cómo queda la factura (y lo que cambia)"}
DIAS_SIN_NOTICIAS = 3          # David, 25/11/2026: «probemos con esto»
SECCION_EQUIPO = "facturas_expedidas"   # en equipo.json: último número de cada serie expedido en este equipo

_SERIE = re.compile(r"([FR])(\d{2})_")
_REFERENCIA = re.compile(r"([FR])(\d{2})_(\d+)")


# --- Inicio: desde qué número numera el programa ------------------------------------------------------------------

def ajustes(con) -> dict:
    fila = con.execute("SELECT * FROM facturacion_ajustes WHERE id = 'unico'").fetchone()
    if fila is None:
        return {"primera_serie": None, "primera_numero": None, "primera_rect_numero": None, "fijado_por": None,
                "fijado": None, "extension_aeat": 0}
    return dict(fila)


def iniciado(con) -> bool:
    return bool(ajustes(con)["primera_serie"])


def anio_de(serie: str) -> int:
    return 2000 + int(serie[1:3])


def serie_de(clase: str, anio: int) -> str:
    return f"{LETRA[clase]}{anio % 100:02d}_"


def referencia(serie: str, numero: int) -> str:
    return f"{serie}{numero:03d}"


def hay_expedidas(con) -> bool:
    return con.execute("SELECT 1 FROM facturas_expedidas LIMIT 1").fetchone() is not None


def _numeros_usados(con, serie: str) -> set[int]:
    """Los números de una serie ya usados: apuntados a mano (en cualquier estado) o expedidos aquí (anulados
    incluidos: un número no se vuelve a usar)."""
    usados = {f["numero"] for f in con.execute("SELECT numero FROM facturas_expedidas WHERE serie = ?", (serie,))}
    for (ref,) in con.execute("SELECT referencia FROM operaciones WHERE tipo IN ('factura_emitida',"
                              " 'rectificativa_emitida') AND referencia LIKE ?", (serie + "%",)):
        resto = (ref or "")[len(serie):]
        if resto.isdigit():
            usados.add(int(resto))
    return usados


def puede_ajustar(con, usuario: str | None) -> str | None:
    """Por qué no puede fijar el inicio o cambiar los ajustes (None si puede)."""
    from . import persona, usuarios as us

    if persona.es_persona(con):
        return None if us.puede(con, usuario, "facturacion", 2) else "No tienes permiso para expedir facturas."
    return None if us.es_socio(con, usuario) else "Solo un socio cambia los ajustes de las facturas."


def fijar_inicio(con, serie: str | None, numero, usuario: str | None = None, hoy: date | None = None,
                 _demo: bool = False) -> None:
    """Fija la primera factura del programa (o la quita, con `serie` vacía). No se cambia cuando ya hay alguna."""
    usuario = usuario or usuario_actual.get()
    motivo = None if _demo and _id_entidad(con) == "demo" else puede_ajustar(con, usuario)
    if motivo:
        raise DatoInvalido(motivo)
    if hay_expedidas(con):
        raise DatoInvalido("Ya hay facturas expedidas: la primera factura del programa ya no se cambia.")
    hoy = hoy or date.today()
    serie = (serie or "").strip().upper()
    with transaccion(con):
        if not serie:
            con.execute("DELETE FROM facturacion_ajustes WHERE id = 'unico' AND NOT EXISTS"
                        " (SELECT 1 FROM facturas_expedidas)")
            return
        if not _SERIE.fullmatch(serie) or serie[0] != "F":
            raise DatoInvalido("La serie es «F», las dos cifras del año y un guion bajo: F26_ o F27_.", campo="serie")
        if anio_de(serie) not in (hoy.year, hoy.year + 1):
            raise DatoInvalido(f"La serie tiene que ser la de este año o la del que viene (F{hoy.year % 100:02d}_ o "
                               f"F{(hoy.year + 1) % 100:02d}_).", campo="serie")
        try:
            numero = int(str(numero).strip())
        except ValueError:
            raise DatoInvalido("Escribe el número de la primera factura (por ejemplo, 1).", campo="numero") from None
        if numero < 1:
            raise DatoInvalido("El número empieza en 1.", campo="numero")
        usados = _numeros_usados(con, serie)
        if usados and numero <= max(usados):
            raise DatoInvalido(f"La última de la serie apuntada a mano es la {referencia(serie, max(usados))}: la "
                               f"primera del programa tiene que ser la {max(usados) + 1} o una posterior.",
                               campo="numero")
        rect = serie_de("rectificativa", anio_de(serie))
        primera_rect = max(_numeros_usados(con, rect), default=0) + 1
        con.execute(
            "INSERT INTO facturacion_ajustes (id, primera_serie, primera_numero, primera_rect_numero, fijado_por,"
            " fijado, modificado) VALUES ('unico', ?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET"
            " primera_serie = excluded.primera_serie, primera_numero = excluded.primera_numero,"
            " primera_rect_numero = excluded.primera_rect_numero, fijado_por = excluded.fijado_por,"
            " fijado = excluded.fijado, modificado = excluded.modificado",
            (serie, numero, primera_rect, usuario, ahora(), ahora()))


def cambiar_extension(con, activa: bool, usuario: str | None = None) -> None:
    """El interruptor de la extensión de Chrome: tras la primera factura del programa no recibe datos, salvo que se
    vuelva a encender aquí (por si hubiera que expedir otra vez en la aplicación de la AEAT)."""
    motivo = puede_ajustar(con, usuario or usuario_actual.get())
    if motivo:
        raise DatoInvalido(motivo)
    with transaccion(con):
        con.execute("INSERT INTO facturacion_ajustes (id, extension_aeat, modificado) VALUES ('unico', ?, ?)"
                    " ON CONFLICT(id) DO UPDATE SET extension_aeat = excluded.extension_aeat,"
                    " modificado = excluded.modificado", (int(activa), ahora()))


def extension_permitida(con) -> bool:
    a = ajustes(con)
    return not a["primera_serie"] or bool(a["extension_aeat"])


def reservado(con, ref: str | None) -> bool:
    """¿Es un número que numera el programa? (no se puede apuntar a mano: se expide)."""
    a = ajustes(con)
    m = _REFERENCIA.fullmatch((ref or "").strip())
    if not a["primera_serie"] or not m:
        return False
    anio, desde = int(m[2]), int(a["primera_serie"][1:3])
    if anio != desde:
        return anio > desde
    return int(m[3]) >= (a["primera_numero"] if m[1] == "F" else a["primera_rect_numero"])


def siguiente(con, clase: str, anio: int) -> tuple[str, int]:
    """(serie, número) de la siguiente factura (o rectificativa) del año que expediría el programa."""
    a = ajustes(con)
    serie = serie_de(clase, anio)
    base = 0
    if a["primera_serie"] and anio == anio_de(a["primera_serie"]):
        base = (a["primera_numero"] if clase == "factura" else a["primera_rect_numero"]) - 1
    return serie, max(_numeros_usados(con, serie) | {base}) + 1


# --- El último número que se expidió en este equipo (fuera de la base: sobrevive a restaurar una copia) ------------

def _id_entidad(con) -> str:
    return con.execute("SELECT valor FROM metadatos WHERE clave = 'id'").fetchone()[0]


def guarda(con) -> dict[str, int]:
    from . import equipo

    return {s: int(n) for s, n in equipo.leer_seccion(SECCION_EQUIPO).get(_id_entidad(con), {}).items()}


def _anotar_guarda(con, serie: str, numero: int) -> None:
    from . import equipo

    todo = equipo.leer_seccion(SECCION_EQUIPO)
    propio = todo.setdefault(_id_entidad(con), {})
    if numero > int(propio.get(serie, 0)):
        propio[serie] = numero
        equipo.guardar_seccion(SECCION_EQUIPO, todo)


def atrasos(con) -> list[dict]:
    """Series en las que este equipo expidió un número que esta base no tiene (¿copia restaurada?)."""
    salida = []
    for serie, ultimo in sorted(guarda(con).items()):
        usados = {f["numero"] for f in con.execute("SELECT numero FROM facturas_expedidas WHERE serie = ?", (serie,))}
        aqui = max(usados, default=0)
        if ultimo > aqui:
            salida.append({"serie": serie, "en_equipo": ultimo, "en_base": aqui,
                           "faltan": [referencia(serie, n) for n in range(aqui + 1, ultimo + 1)]})
    return salida


def resolver_atraso(con, serie: str, usuario: str | None = None) -> None:
    """Un socio da por buena la base tal como está (las facturas que faltan no van a volver): este equipo vuelve a
    expedir. Los números que faltan quedan sin usar; se ven en los avisos de la serie."""
    from . import equipo

    motivo = puede_ajustar(con, usuario or usuario_actual.get())
    if motivo:
        raise DatoInvalido(motivo)
    todo = equipo.leer_seccion(SECCION_EQUIPO)
    propio = todo.get(_id_entidad(con), {})
    if serie not in propio:
        raise DatoInvalido("Esa serie no tiene nada pendiente en este equipo.")
    usados = {f["numero"] for f in con.execute("SELECT numero FROM facturas_expedidas WHERE serie = ?", (serie,))}
    propio[serie] = max(usados, default=0)
    equipo.guardar_seccion(SECCION_EQUIPO, todo)


def _comprobar_atraso(con, serie: str) -> None:
    for a in atrasos(con):
        if a["serie"] == serie:
            raise DatoInvalido(
                f"En este equipo ya se expidió la {referencia(serie, a['en_equipo'])} y esta base solo llega a la "
                f"{referencia(serie, a['en_base']) if a['en_base'] else 'primera'}: va por detrás (¿se ha restaurado "
                "una copia?). Sincroniza para que vuelvan; si no vuelven, un socio lo revisa en «Registro de "
                "facturación».")


# --- Quién expide ---------------------------------------------------------------------------------------------------

def _autorizar(con, usuario: str | None, demo: bool) -> None:
    """Quien expide tiene que poder. `demo`: solo para llenar la entidad de demostración (`demo.completar_demo_p23`),
    que no tiene usuarios; en cualquier otra entidad no vale."""
    if demo:
        from .demo import ID_DEMO

        if _id_entidad(con) == ID_DEMO:
            return
    motivo = puede_expedir(con, usuario)
    if motivo:
        raise DatoInvalido(motivo)


def puede_expedir(con, usuario: str | None) -> str | None:
    """Por qué no puede expedir (None si puede). En la comunidad, solo un socio; en la entidad de una persona, quien
    tenga los permisos de expedir facturas y de contabilidad (David, 25/11/2026)."""
    from . import persona, usuarios as us

    if not us.puede(con, usuario, "facturacion", 2) or not us.puede(con, usuario, "contabilidad", 2):
        return "No tienes permiso para expedir facturas."
    if not persona.es_persona(con) and not us.es_socio(con, usuario):
        return "En la comunidad, las facturas solo las expide un socio."
    return None


@contextmanager
def _numerando():
    """Mientras dura, `operaciones` admite los números reservados y deja deshacer el apunte de una expedida."""
    from .operaciones.comun import NUMERA_EL_PROGRAMA

    marca = NUMERA_EL_PROGRAMA.set(True)
    try:
        yield
    finally:
        NUMERA_EL_PROGRAMA.reset(marca)


# --- Lo que lleva la factura (la foto que se guarda) ----------------------------------------------------------------

def _emisor(con) -> tuple[dict, list[str]]:
    meta = dict(con.execute("SELECT clave, valor FROM metadatos").fetchall())
    e = {k: (meta.get(k) or "").strip() for k in ("nombre", "nif", "direccion", "cp", "municipio", "provincia",
                                                   "telefono", "email", "web", "iban")}
    falta = [n for n, k in (("nombre", "nombre"), ("NIF", "nif"), ("dirección", "direccion"),
                            ("código postal", "cp"), ("población", "municipio")) if not e[k]]
    problemas = [f"A los datos del estudio les falta: {', '.join(falta)} (Configuración → Datos del estudio)."] if falta else []
    if e["nif"] and len(e["nif"]) != 9:
        problemas.append("El NIF del estudio no tiene 9 caracteres.")
    return e, problemas


def destinatario(con, id_tercero: str | None) -> tuple[dict, list[str]]:
    t = con.execute("SELECT * FROM terceros WHERE id = ?", (id_tercero or "",)).fetchone()
    if t is None:
        return {}, ["La factura no tiene cliente: el expediente no tiene cliente."]
    d = {"id": t["id"], "nombre": (t["nombre"] or "").strip(), "nif": (t["nif"] or "").strip().upper(),
         "tipo_persona": t["tipo_persona"], "pais": t["pais"] or "ES", "direccion": (t["direccion"] or "").strip(),
         "cp": (t["cp"] or "").strip(), "municipio": (t["municipio"] or "").strip(),
         "provincia": (t["provincia"] or "").strip(), "email": (t["email"] or "").strip()}
    problemas = []
    if d["pais"] != "ES":
        problemas.append("De momento solo se expiden facturas a clientes de España (con NIF). Esta, en la aplicación "
                         "de la AEAT con otra serie.")
    falta = [n for n, k in (("NIF", "nif"), ("dirección", "direccion"), ("código postal", "cp"),
                            ("población", "municipio")) if not d[k]]
    if falta:
        problemas.append(f"Al cliente le falta: {', '.join(falta)} (en su ficha).")
    elif len(d["nif"]) != 9:
        problemas.append("El NIF del cliente no tiene 9 caracteres.")
    return d, problemas


def _trimestre(iso: str) -> tuple[int, int]:
    return int(iso[:4]), (int(iso[5:7]) - 1) // 3 + 1


def _ultima_fecha(con, serie: str) -> str | None:
    return con.execute("SELECT max(fecha) FROM facturas_expedidas WHERE serie = ?", (serie,)).fetchone()[0]


def revisar(con, id_proforma: str, hoy: date | None = None) -> dict:
    """Lo que se expediría desde la proforma (la foto completa) y, en `problemas`, lo que lo impide."""
    from . import cobros, proformas

    hoy = hoy or date.today()
    p = proformas.obtener(con, id_proforma)
    problemas: list[str] = []
    avisos: list[str] = []
    if p["estado"] != "emitida":
        problemas.append(f"La proforma {p['numero']} ya está facturada o anulada.")
    a = ajustes(con)
    serie = numero = None
    if not a["primera_serie"]:
        problemas.append("Aún no se ha fijado la primera factura del programa (Facturas emitidas → Registro de "
                         "facturación).")
    elif hoy.year < anio_de(a["primera_serie"]):
        problemas.append(f"El programa expide desde la {referencia(a['primera_serie'], a['primera_numero'])}: hasta "
                         f"{anio_de(a['primera_serie'])} no.")
    else:
        serie, numero = siguiente(con, "factura", hoy.year)
        ultima = _ultima_fecha(con, serie)
        if ultima and ultima > hoy.isoformat():
            problemas.append(f"La última factura de la serie {serie} es del {_fecha_es(ultima)}: la fecha no puede "
                             "ir hacia atrás. Revisa la fecha del equipo.")
    e = con.execute("SELECT id, codigo, titulo, cliente_id FROM expedientes WHERE id = ?",
                    (p["expediente_id"],)).fetchone()
    emisor, falta = _emisor(con)
    problemas += falta
    dest, falta = destinatario(con, e["cliente_id"] if e else None)
    problemas += falta
    iva_pct = _pct_texto(p["iva_pct"])
    lineas = [{"descripcion": l["descripcion"], "base_cent": l["base_cent"]} for l in proformas.lineas_de(p)]
    anticipos = [dict(x) for x in con.execute(
        "SELECT fecha, importe_cent FROM operaciones WHERE tipo = 'cobro_proforma' AND estado = 'activa'"
        " AND json_extract(datos, '$.proforma') = ? ORDER BY fecha", (p["id"],))]
    cobrado = sum(x["importe_cent"] for x in anticipos)
    fecha_operacion = anticipos[0]["fecha"] if anticipos and anticipos[0]["fecha"] != hoy.isoformat() else None
    if fecha_operacion and _trimestre(fecha_operacion) != _trimestre(hoy.isoformat()):
        avisos.append(f"El cliente pagó el {_fecha_es(fecha_operacion)}, en otro trimestre: el IVA se devengó al "
                      "cobrar. La factura lleva esa fecha, pero su IVA irá al trimestre de hoy, como hasta ahora "
                      "(pendiente de la asesoría).")
    total_factura = p["base_cent"] + p["iva_cent"]
    total_pagar = total_factura - p["ret_cent"] + p["suplidos_cent"]
    vence = cobros.vencimiento_por_defecto(con, hoy.isoformat(), dest.get("id"))
    concepto = p["concepto"] if not e or e["codigo"] in p["concepto"] else f"{e['codigo']} · {p['concepto']}"
    foto = {
        "emisor": emisor, "destinatario": dest,
        "expediente": {"id": e["id"], "codigo": e["codigo"], "titulo": e["titulo"]} if e else None,
        "proforma": {"id": p["id"], "numero": p["numero"]},
        "concepto": concepto, "lineas": lineas, "pedido": p["pedido"] or "",
        "desglose": [{"base_cent": p["base_cent"], "tipo": iva_pct, "cuota_cent": p["iva_cent"],
                      "exenta": None if Decimal(iva_pct) else "E1"}],
        "base_cent": p["base_cent"], "cuota_cent": p["iva_cent"],
        "ret_pct": _pct_texto(p["ret_pct"] or 0), "retencion_cent": p["ret_cent"],
        "suplidos_cent": p["suplidos_cent"], "total_factura_cent": total_factura, "total_pagar_cent": total_pagar,
        "anticipos": anticipos, "cobrado_cent": cobrado, "pendiente_cent": max(total_pagar - cobrado, 0),
        "fecha_operacion": fecha_operacion, "vencimiento": vence, "notas": p["notas"] or "",
    }
    return {"proforma": dict(p), "serie": serie, "numero": numero,
            "referencia": referencia(serie, numero) if serie else None, "fecha": hoy.isoformat(), "foto": foto,
            "problemas": problemas, "avisos": avisos}


def _pct_texto(valor) -> str:
    """«21», «15», «10,5» → «21», «15», «10.5» (sin ceros de sobra; el registro lo escribe con dos decimales)."""
    texto = format(Decimal(str(valor).replace(",", ".").strip() or "0").normalize(), "f")
    return texto


def _fecha_es(iso: str) -> str:
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}"


# --- El registro de facturación (formato oficial de la AEAT) y la cadena --------------------------------------------

def cola(con):
    """Los últimos registros de la cadena: los que ningún otro tiene por anterior. Más de uno = la cadena se ha
    abierto en dos (dos equipos sin conexión); el registro siguiente enlaza con el más reciente."""
    return con.execute(
        """SELECT r.*, f.referencia, f.fecha AS fecha_factura, json_extract(f.datos, '$.emisor.nif') AS emisor_nif
           FROM registros_facturacion r JOIN facturas_expedidas f ON f.id = r.factura_id
           WHERE NOT EXISTS (SELECT 1 FROM registros_facturacion s WHERE s.anterior_id = r.id)
           ORDER BY r.momento DESC, r.id DESC""").fetchall()


def _instalacion(con) -> str:
    """Número de instalación de este equipo (el estándar pide uno que no se repita): el de la sincronización o, si la
    entidad no sincroniza, uno propio que se guarda en `metadatos` (no se sincroniza)."""
    from .sincronizacion import METADATOS_SINCRONIZADOS

    for clave in ("sync_dispositivo", "instalacion_facturacion"):
        fila = con.execute("SELECT valor FROM metadatos WHERE clave = ?", (clave,)).fetchone()
        if fila and fila[0]:
            return fila[0]
    assert "instalacion_facturacion" not in METADATOS_SINCRONIZADOS
    valor = nuevo_id()
    con.execute("INSERT INTO metadatos (clave, valor) VALUES ('instalacion_facturacion', ?)", (valor,))
    return valor


def _sistema(con, emisor: dict):
    from . import __version__
    from .registros_aeat.registro import Sistema

    return Sistema(productor_nombre=emisor["nombre"], productor_nif=emisor["nif"], version=__version__,
                   instalacion=_instalacion(con), solo_verifactu=False)


def _comprobar_reloj(con, momento: datetime) -> None:
    """Como pide el estándar: un registro no lleva una hora de más de un minuto antes que el anterior."""
    ultimo = con.execute("SELECT max(momento) FROM registros_facturacion").fetchone()[0]
    if ultimo and momento < datetime.fromisoformat(ultimo) - timedelta(minutes=1):
        raise DatoInvalido("La hora de este equipo es anterior a la de la última factura expedida: revisa el reloj.")


def _anterior(con):
    from .registros_aeat.registro import Anterior

    filas = cola(con)
    if not filas:
        return None, None
    r = filas[0]
    return r, Anterior(r["emisor_nif"], r["referencia"], _fecha_xml(r["fecha_factura"]), r["huella"])


def _fecha_xml(iso: str) -> str:
    return f"{iso[8:10]}-{iso[5:7]}-{iso[:4]}"


def _momento_texto(momento: datetime) -> str:
    return momento.replace(microsecond=0).isoformat()


def _guardar_registro(con, tipo: str, id_factura: str, xml_elemento, anterior_fila, momento: datetime,
                      usuario: str | None, motivo: str | None = None) -> str:
    from lxml import etree

    from .registros_aeat import huella as hu
    from .registros_aeat.registro import validar_registro

    valor = hu.poner(xml_elemento)
    try:
        validar_registro(xml_elemento)
    except ValueError as exc:
        raise DatoInvalido(f"El registro de la factura no cumple el formato oficial: {exc}") from exc
    xml = etree.tostring(xml_elemento, encoding="unicode")
    id_r = nuevo_id()
    con.execute(
        "INSERT INTO registros_facturacion (id, tipo, factura_id, anterior_id, huella_anterior, huella, momento, xml,"
        " motivo, usuario_id, dispositivo, creado) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (id_r, tipo, id_factura, anterior_fila["id"] if anterior_fila else None,
         anterior_fila["huella"] if anterior_fila else None, valor, _momento_texto(momento), xml, motivo, usuario,
         _dispositivo(con), ahora()))
    return id_r


def _dispositivo(con) -> str | None:
    fila = con.execute("SELECT valor FROM metadatos WHERE clave = 'sync_dispositivo'").fetchone()
    return fila[0] if fila else None


def _lineas_registro(desglose: list[dict]):
    from .registros_aeat.registro import LineaIva

    return tuple(LineaIva(d["base_cent"], Decimal(d["tipo"]), d["cuota_cent"], d.get("exenta")) for d in desglose)


def _registro_alta(con, *, foto: dict, serie: str, numero: int, momento: datetime, tipo: str,
                   tipo_rectificativa: str | None = None, rectificada: dict | None = None,
                   importe_rectificacion: tuple[int, int] | None = None):
    from .registros_aeat import registro as rg

    anterior_fila, anterior = _anterior(con)
    f = rg.Factura(
        emisor_nif=foto["emisor"]["nif"], emisor_nombre=foto["emisor"]["nombre"], serie=serie,
        numero=f"{numero:03d}", fecha=momento.date(), descripcion=foto["concepto"],
        destinatario_nombre=foto["destinatario"]["nombre"], destinatario_nif=foto["destinatario"]["nif"],
        lineas=_lineas_registro(foto["desglose"]), tipo=tipo, tipo_rectificativa=tipo_rectificativa,
        rectificadas=((rectificada["nif"], rectificada["referencia"], date.fromisoformat(rectificada["fecha"])),)
        if rectificada else (),
        importe_rectificacion=importe_rectificacion,
        fecha_operacion=date.fromisoformat(foto["fecha_operacion"]) if foto.get("fecha_operacion") else None)
    try:
        xml = rg.alta(f, _sistema(con, foto["emisor"]), anterior, momento, "0" * 64)
    except ValueError as exc:
        raise DatoInvalido(f"No se puede escribir el registro de la factura: {exc}") from exc
    return xml, anterior_fila


def _insertar_factura(con, *, clase: str, serie: str, numero: int, fecha: str, tipo_factura: str, foto: dict,
                      usuario: str | None, operacion_id: str | None, tipo_rectificativa: str | None = None,
                      rectifica_operacion_id: str | None = None, rectifica_id: str | None = None) -> str:
    id_f = nuevo_id()
    con.execute(
        "INSERT INTO facturas_expedidas (id, clase, serie, numero, referencia, fecha, tipo_factura, tipo_rectificativa,"
        " rectifica_operacion_id, rectifica_id, proforma_id, expediente_id, tercero_id, operacion_id, base_cent,"
        " cuota_cent, retencion_cent, suplidos_cent, total_factura_cent, total_pagar_cent, datos, usuario_id,"
        " dispositivo, creado) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (id_f, clase, serie, numero, referencia(serie, numero), fecha, tipo_factura, tipo_rectificativa,
         rectifica_operacion_id, rectifica_id, (foto.get("proforma") or {}).get("id"),
         (foto.get("expediente") or {}).get("id"), foto["destinatario"]["id"], operacion_id, foto["base_cent"],
         foto["cuota_cent"], foto["retencion_cent"], foto["suplidos_cent"], foto["total_factura_cent"],
         foto["total_pagar_cent"], json.dumps(foto, ensure_ascii=False, sort_keys=True), usuario, _dispositivo(con),
         ahora()))
    return id_f


# --- Expedir --------------------------------------------------------------------------------------------------------

def expedir(con, id_proforma: str, *, usuario: str | None = None, momento: datetime | None = None,
            _demo: bool = False) -> str:
    """Expide la factura de la proforma, en una sola transacción: número siguiente, fecha del día, su apunte
    «Factura emitida» (que deja la proforma y su hito facturados y le aplica lo cobrado), la foto de lo expedido y su
    registro de alta encadenado. Devuelve el id de la factura expedida."""
    from . import proformas
    from . import operaciones as op

    usuario = usuario or usuario_actual.get()
    _autorizar(con, usuario, _demo)
    momento = (momento or datetime.now()).astimezone()
    hoy = momento.date()
    with transaccion(con):
        r = revisar(con, id_proforma, hoy)
        if r["problemas"]:
            raise DatoInvalido(r["problemas"][0])
        serie, numero, foto = r["serie"], r["numero"], r["foto"]
        _comprobar_atraso(con, serie)
        _comprobar_reloj(con, momento)
        datos = {**proformas.datos_factura(con, id_proforma), "fecha": hoy.isoformat(),
                 "numero": referencia(serie, numero), "vencimiento": foto["vencimiento"]}
        with _numerando():
            id_op = op.apuntar(con, "factura_emitida", datos, usuario)
        _cuadra(con, id_op, foto)
        id_f = _insertar_factura(con, clase="factura", serie=serie, numero=numero, fecha=hoy.isoformat(),
                                 tipo_factura="F1", foto=foto, usuario=usuario, operacion_id=id_op)
        xml, anterior = _registro_alta(con, foto=foto, serie=serie, numero=numero, momento=momento, tipo="F1")
        _guardar_registro(con, "alta", id_f, xml, anterior, momento, usuario)
    _anotar_guarda(con, serie, numero)
    return id_f


def _cuadra(con, id_op: str, foto: dict) -> None:
    """El apunte tiene que decir lo mismo que la factura (base, IVA y total), al céntimo."""
    o = con.execute("SELECT importe_cent FROM operaciones WHERE id = ?", (id_op,)).fetchone()
    iva = con.execute("SELECT COALESCE(SUM(base_cent), 0), COALESCE(SUM(cuota_cent), 0) FROM iva_lineas"
                      " WHERE operacion_id = ?", (id_op,)).fetchone()
    if (o["importe_cent"], iva[0], iva[1]) != (foto["total_pagar_cent"], foto["base_cent"], foto["cuota_cent"]):
        raise DatoInvalido("El apunte no cuadra con la factura (base, IVA o total): revisa la proforma.")


# --- Rectificar ---------------------------------------------------------------------------------------------------

def original(con, id_operacion: str) -> dict:
    """La factura que se rectifica (un apunte «Factura emitida» activo, expedido aquí o apuntado a mano), con lo que
    queda de ella tras las rectificativas anteriores."""
    o = con.execute("SELECT * FROM operaciones WHERE id = ? AND tipo = 'factura_emitida' AND estado = 'activa'",
                    (id_operacion,)).fetchone()
    if o is None:
        raise DatoInvalido("Esa factura no existe o está deshecha.")
    exp = con.execute("SELECT * FROM facturas_expedidas WHERE operacion_id = ?", (o["id"],)).fetchone()
    if exp is not None and anulada(con, exp["id"]):
        raise DatoInvalido("Esa factura está anulada.")
    lineas = con.execute("SELECT base_cent, pct, cuota_cent FROM iva_lineas WHERE operacion_id = ? AND lado ="
                         " 'repercutido' ORDER BY base_cent DESC", (o["id"],)).fetchall()
    base = sum(l["base_cent"] for l in lineas)
    cuota = sum(l["cuota_cent"] for l in lineas)
    previas = con.execute(
        """SELECT COALESCE(SUM(l.base_cent), 0), COALESCE(SUM(l.cuota_cent), 0) FROM iva_lineas l
           JOIN operaciones r ON r.id = l.operacion_id
           WHERE r.tipo = 'rectificativa_emitida' AND r.estado = 'activa' AND json_extract(r.datos, '$.original') = ?""",
        (o["id"],)).fetchone()
    nif = json.loads(exp["datos"])["emisor"]["nif"] if exp else _emisor(con)[0]["nif"]
    return {"operacion": dict(o), "expedida": dict(exp) if exp else None, "referencia": o["referencia"],
            "fecha": o["fecha"], "nif": nif, "base_cent": base, "cuota_cent": cuota,
            "base_queda": base + previas[0], "cuota_queda": cuota + previas[1],
            "lineas": [dict(l) for l in lineas]}


def rectificar(con, id_operacion: str, *, forma: str, tipo: str, motivo: str, base=None, banco: str | None = None,
               usuario: str | None = None, momento: datetime | None = None, _demo: bool = False) -> str:
    """Expide una rectificativa de una factura emitida: abona `base` (vacía = todo lo que queda) o, por sustitución
    con base 0, solo corrige datos (con los del cliente de hoy). Su apunte es el de siempre («Factura rectificativa
    emitida»: la diferencia); el documento y el registro dicen la forma elegida (I o S)."""
    from . import operaciones as op
    from .contabilidad import a_centimos

    usuario = usuario or usuario_actual.get()
    _autorizar(con, usuario, _demo)
    if forma not in FORMAS:
        raise DatoInvalido("Elige la forma: por diferencias o por sustitución.", campo="forma")
    if tipo not in TIPOS_RECTIFICATIVA:
        raise DatoInvalido("Elige la causa de la rectificativa.", campo="tipo")
    motivo = (motivo or "").strip()
    if not motivo:
        raise DatoInvalido("Escribe el motivo: sale en la rectificativa.", campo="motivo")
    momento = (momento or datetime.now()).astimezone()
    hoy = momento.date()
    with transaccion(con):
        o = original(con, id_operacion)
        if not iniciado(con) or hoy.year < anio_de(ajustes(con)["primera_serie"]):
            raise DatoInvalido("El programa aún no expide facturas (falta fijar la primera).")
        texto = "" if base is None else str(base).strip()
        abono = a_centimos(texto) if texto else o["base_queda"]
        if abono < 0 or abono > o["base_queda"]:
            raise DatoInvalido(f"Se pueden abonar como mucho {_eur(o['base_queda'])} € de base.", campo="base")
        if abono == 0 and forma == "I":
            raise DatoInvalido("Por diferencias, la rectificativa tiene que abonar algo. Para corregir solo datos "
                               "(sin cambiar importes), elige «por sustitución» y deja la base a 0.", campo="base")
        serie, numero = siguiente(con, "rectificativa", hoy.year)
        _comprobar_atraso(con, serie)
        _comprobar_reloj(con, momento)
        ultima = _ultima_fecha(con, serie)
        if ultima and ultima > hoy.isoformat():
            raise DatoInvalido(f"La última rectificativa es del {_fecha_es(ultima)}: revisa la fecha del equipo.")
        ref = referencia(serie, numero)
        id_op = None
        if abono:
            with _numerando():
                id_op = op.apuntar(con, "rectificativa_emitida",
                                   {"fecha": hoy.isoformat(), "factura": o["operacion"]["id"], "numero": ref,
                                    "base": _eur(abono), "banco": banco or "", "motivo": motivo}, usuario)
            l = con.execute("SELECT COALESCE(SUM(base_cent), 0), COALESCE(SUM(cuota_cent), 0) FROM iva_lineas"
                            " WHERE operacion_id = ?", (id_op,)).fetchone()
            dif_base, dif_cuota = l[0], l[1]          # negativas
            nueva = con.execute("SELECT * FROM operaciones WHERE id = ?", (id_op,)).fetchone()
            ret = (con.execute("SELECT COALESCE(SUM(haber_cent - debe_cent), 0) FROM apuntes WHERE asiento_id = ?"
                               " AND cuenta LIKE '473%'", (nueva["asiento_id"],)).fetchone()[0])
            desglose = [{"base_cent": x["base_cent"], "tipo": x["pct"], "cuota_cent": x["cuota_cent"],
                         "exenta": None if Decimal(x["pct"]) else "E1"}
                        for x in con.execute("SELECT base_cent, pct, cuota_cent FROM iva_lineas WHERE operacion_id = ?",
                                             (id_op,))]
        else:
            dif_base = dif_cuota = ret = 0
            desglose = []
        foto = _foto_rectificativa(con, o, forma=forma, tipo=tipo, motivo=motivo, dif_base=dif_base,
                                   dif_cuota=dif_cuota, ret=ret, desglose=desglose)
        id_f = _insertar_factura(con, clase="rectificativa", serie=serie, numero=numero, fecha=hoy.isoformat(),
                                 tipo_factura=tipo, foto=foto, usuario=usuario, operacion_id=id_op,
                                 tipo_rectificativa=forma, rectifica_operacion_id=o["operacion"]["id"],
                                 rectifica_id=o["expedida"]["id"] if o["expedida"] else None)
        importe_rect = (o["base_queda"], o["cuota_queda"]) if forma == "S" else None
        xml, anterior = _registro_alta(
            con, foto={**foto, "desglose": foto["desglose_registro"]}, serie=serie, numero=numero, momento=momento,
            tipo=tipo, tipo_rectificativa=forma,
            rectificada={"nif": o["nif"], "referencia": o["referencia"], "fecha": o["fecha"]},
            importe_rectificacion=importe_rect)
        _guardar_registro(con, "alta", id_f, xml, anterior, momento, usuario)
    _anotar_guarda(con, serie, numero)
    return id_f


def _eur(cent: int) -> str:
    return f"{Decimal(cent) / 100:.2f}".replace(".", ",")


def _foto_rectificativa(con, o: dict, *, forma: str, tipo: str, motivo: str, dif_base: int, dif_cuota: int, ret: int,
                        desglose: list[dict]) -> dict:
    """La rectificativa tal como sale: por diferencias, lo que cambia (en negativo); por sustitución, cómo queda la
    factura y, además, lo que cambia. Emisor y cliente, los de hoy (si se corrigen datos, salen bien)."""
    emisor, falta = _emisor(con)
    dest, falta2 = destinatario(con, o["operacion"]["tercero_id"])
    if falta or falta2:
        raise DatoInvalido((falta + falta2)[0])
    ex = con.execute("SELECT id, codigo, titulo FROM expedientes WHERE id = ?",
                     (o["operacion"]["expediente_id"] or "",)).fetchone()
    queda_base, queda_cuota = o["base_queda"] + dif_base, o["cuota_queda"] + dif_cuota
    if forma == "S":
        # Cómo queda: base y cuota tras la rectificación, por tipo (si hay varios, en proporción a la base).
        desglose_registro = [{"base_cent": queda_base, "tipo": l["pct"], "cuota_cent": queda_cuota,
                              "exenta": None if Decimal(l["pct"]) else "E1"} for l in o["lineas"][:1]]
        if len(o["lineas"]) > 1:
            raise DatoInvalido("Esa factura tiene varios tipos de IVA: rectifícala por diferencias.")
        base_doc, cuota_doc = queda_base, queda_cuota
    else:
        desglose_registro = desglose
        base_doc, cuota_doc = dif_base, dif_cuota
    total_factura = base_doc + cuota_doc
    return {
        "emisor": emisor, "destinatario": dest,
        "expediente": {"id": ex["id"], "codigo": ex["codigo"], "titulo": ex["titulo"]} if ex else None,
        "proforma": None, "motivo": motivo, "causa": TIPOS_RECTIFICATIVA[tipo], "forma": forma,
        "concepto": f"Rectificación de la factura {o['referencia']} del {_fecha_es(o['fecha'])}: {motivo}",
        "rectificada": {"referencia": o["referencia"], "fecha": o["fecha"], "base_cent": o["base_queda"],
                        "cuota_cent": o["cuota_queda"]},
        "diferencia": {"base_cent": dif_base, "cuota_cent": dif_cuota, "retencion_cent": -ret,
                       "total_cent": dif_base + dif_cuota + ret},
        "lineas": [], "pedido": "", "desglose": desglose_registro, "desglose_registro": desglose_registro,
        "base_cent": base_doc, "cuota_cent": cuota_doc,
        "ret_pct": _pct_texto(json.loads(o["operacion"]["datos"] or "{}").get("ret_pct") or 0),
        "retencion_cent": -ret if forma == "I" else 0,
        "suplidos_cent": 0, "total_factura_cent": total_factura,
        "total_pagar_cent": dif_base + dif_cuota + ret, "anticipos": [], "cobrado_cent": 0, "pendiente_cent": 0,
        "fecha_operacion": None, "vencimiento": None, "notas": "",
    }


# --- Anular -------------------------------------------------------------------------------------------------------

def anulada(con, id_factura: str) -> bool:
    return con.execute("SELECT 1 FROM registros_facturacion WHERE factura_id = ? AND tipo = 'anulacion'",
                       (id_factura,)).fetchone() is not None


def entregada(con, id_factura: str) -> bool:
    return con.execute("SELECT 1 FROM facturas_entregas WHERE factura_id = ?", (id_factura,)).fetchone() is not None


def por_que_no_se_anula(con, id_factura: str) -> str | None:
    f = con.execute("SELECT * FROM facturas_expedidas WHERE id = ?", (id_factura,)).fetchone()
    if f is None:
        return "No existe esa factura."
    if anulada(con, id_factura):
        return "Ya está anulada."
    if entregada(con, id_factura):
        return ("Ya se ha entregado al cliente: no se anula, se corrige con una rectificativa (pendiente de "
                "confirmar con la asesoría).")
    viva = con.execute("SELECT r.referencia FROM facturas_expedidas r WHERE r.rectifica_id = ? AND NOT EXISTS"
                       " (SELECT 1 FROM registros_facturacion a WHERE a.factura_id = r.id AND a.tipo = 'anulacion')",
                       (id_factura,)).fetchone()
    if viva:
        return f"Tiene la rectificativa {viva[0]}: anula antes esa."
    return None


def anular(con, id_factura: str, motivo: str, *, usuario: str | None = None, momento: datetime | None = None,
           _demo: bool = False) -> str:
    """Anula una factura expedida por error que no se ha entregado: registro de anulación encadenado y su apunte
    deshecho (la proforma vuelve a estar pendiente). Conserva número y registro; el número no se vuelve a usar."""
    from . import operaciones as op

    usuario = usuario or usuario_actual.get()
    _autorizar(con, usuario, _demo)
    motivo = (motivo or "").strip()
    if not motivo:
        raise DatoInvalido("Escribe por qué se anula.", campo="motivo")
    momento = (momento or datetime.now()).astimezone()
    with transaccion(con):
        razon = por_que_no_se_anula(con, id_factura)
        if razon:
            raise DatoInvalido(razon)
        f = con.execute("SELECT * FROM facturas_expedidas WHERE id = ?", (id_factura,)).fetchone()
        _comprobar_reloj(con, momento)
        if f["operacion_id"]:
            with _numerando():
                op.deshacer(con, f["operacion_id"], f"Factura {f['referencia']} anulada: {motivo}", usuario)
        datos = json.loads(f["datos"])
        from .registros_aeat import registro as rg

        anterior_fila, anterior = _anterior(con)
        xml = rg.anulacion(datos["emisor"]["nif"], f["referencia"], date.fromisoformat(f["fecha"]),
                           _sistema(con, datos["emisor"]), anterior, momento, "0" * 64)
        return _guardar_registro(con, "anulacion", id_factura, xml, anterior_fila, momento, usuario, motivo)
