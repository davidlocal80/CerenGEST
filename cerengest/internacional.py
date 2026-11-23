"""Operaciones internacionales: compras a la UE, servicios de fuera de la UE e importaciones.

Van en su propia pantalla para no complicar el gasto corriente, pero acaban en el mismo sitio:
asiento, líneas de IVA (con su régimen: casillas del 303/390), libros registro y modelo 349.

- Compra a la UE (bienes o servicios) y servicio de fuera de la UE: inversión del sujeto pasivo.
  La factura llega sin IVA; CerenGEST calcula el IVA español y lo apunta a la vez como devengado
  (477) y como deducible (472). Las de la UE van al 349 (clave A bienes, I servicios) y a las
  casillas 10-11 / 36-39; las de fuera de la UE, a 12-13 / 28-31 y no al 349.
- Importación (bienes de fuera de la UE: UK, Japón...): dos pasos, porque los documentos llegan
  por separado. 1) La factura del vendedor, sin IVA: el bien o gasto por su precio en euros.
  2) El despacho de aduana: el DUA (IVA de importación, casillas 32-35, deducible solo con el DUA
  a nombre de CEREN) y la factura del transportista (aranceles y su comisión con IVA español).
  Los aranceles y la comisión son más coste del bien.

La diferencia de cambio de las facturas en otra moneda se calcula al pagar (fase 7, bancos).
"""

from __future__ import annotations

import json
import urllib.request
from decimal import Decimal

from . import nif as nifmod
from . import operaciones as op
from .bd import ahora, nuevo_id, transaccion
from .contabilidad import Linea
from .terceros import DatoInvalido

D = Decimal

MONEDAS = op._MONEDAS
REGIMENES = {"interior": "Nacional", "ue_bienes": "Bienes de la UE", "ue_servicios": "Servicios de la UE",
             "isp_extranjero": "Servicio de fuera de la UE", "importacion": "Importación"}
TIPOS_INTERNACIONALES = op.TIPOS_INTERNACIONALES
VIES_URL = "https://ec.europa.eu/taxation_customs/vies/rest-api/check-vat-number"


# --- Datos comunes -------------------------------------------------------------------------------

def _proveedor(con, id_t: str | None, etiqueta: str = "proveedor"):
    if not id_t:
        raise DatoInvalido(f"Elige el {etiqueta}.")
    t = con.execute("SELECT * FROM terceros WHERE id = ?", (id_t,)).fetchone()
    if t is None:
        raise DatoInvalido(f"Ese {etiqueta} no existe.")
    return t


def base_en_euros(d: dict, campo: str = "base") -> tuple[int, dict]:
    """La base en euros: la escrita, o la de la moneda extranjera al tipo de cambio (1 € = x moneda).

    Devuelve también lo que se guarda de la moneda (moneda, importe, cambio).
    """
    moneda = (d.get("moneda") or "EUR").upper()
    if moneda not in MONEDAS:
        raise DatoInvalido("Moneda desconocida.")
    escrita = op._importe(d.get(campo), "La base en euros", opcional=True)
    if moneda == "EUR":
        if not escrita:
            raise DatoInvalido("Escribe el importe en euros.")
        return escrita, {"moneda": "EUR"}
    divisa = op._importe(d.get("importe_divisa"), f"El importe en {moneda}", opcional=True)
    texto = (d.get("tipo_cambio") or "").strip().replace(",", ".")
    cambio = None
    if texto:
        try:
            cambio = D(texto)
        except Exception as exc:
            raise DatoInvalido("El tipo de cambio debe ser un número (1 € = x moneda).") from exc
        if cambio <= 0:
            raise DatoInvalido("El tipo de cambio debe ser mayor que cero.")
    if escrita:
        base = escrita
    elif divisa and cambio:
        base = op._r(D(divisa) / cambio)
    else:
        raise DatoInvalido(f"Escribe el importe en {moneda} y el tipo de cambio, o el importe en euros.")
    if not divisa:
        raise DatoInvalido(f"Escribe el importe de la factura en {moneda}.")
    if not cambio:
        cambio = (D(divisa) / D(base)).quantize(D("0.0001"))
    return base, {"moneda": moneda, "importe_divisa_cent": divisa, "cambio": str(cambio)}


def _clasificacion(con, d: dict):
    """Tipo de gasto, grupo, expediente y si el IVA es deducible y el bien de inversión."""
    tipo_gasto = d.get("tipo_gasto") or ""
    if tipo_gasto not in op.TIPOS_GASTO:
        raise DatoInvalido("Elige el tipo de gasto.")
    grupo = d.get("grupo") or "comunes"
    if grupo not in op.GRUPOS_GASTO:
        raise DatoInvalido("Grupo de gasto desconocido.")
    e = op._expediente(con, d.get("expediente"))
    deducible = grupo != "exenta" and op.TRATAMIENTOS[tipo_gasto].iva_deducible > 0
    return tipo_gasto, grupo, (e["id"] if e else None), deducible, tipo_gasto in op.CLASES_BIEN


def _contrapartida(con, d: dict, importe: int, tercero_id, id_e, campo: str = "banco") -> tuple[Linea, bool]:
    """Quién cobra: el banco o socio que paga, o «pendiente» (queda debiéndose al proveedor)."""
    pagador = d.get(campo) or ""
    if pagador == "pendiente":
        return Linea("410", haber_cent=importe, tercero_id=tercero_id, expediente_id=id_e), True
    b = op._banco(con, pagador, "Pagado desde", ("banco", "socio"))
    return Linea(op._cuenta_de(b), haber_cent=importe, expediente_id=id_e), False


def _bien(nombre, cuenta, fecha, valor, detalle, pct=None, escaso=None) -> dict:
    from . import limites

    clase = op.CLASES_BIEN[cuenta][0]
    del_anio = limites.de_fecha(fecha)
    pct_tabla = del_anio.amortizacion(cuenta)
    escaso = valor <= del_anio.escaso_valor_cent if escaso is None else escaso
    pct = pct or ("100" if escaso else pct_tabla)
    detalle.append((f"Bien de inversión ({clase.lower()}): " + (
        "de escaso valor, se amortiza entero este año" if escaso else f"se amortiza al {pct} % anual"), valor))
    return {"nombre": nombre, "cuenta": cuenta, "fecha_alta": fecha, "valor_cent": valor, "pct_anual": pct,
            "escaso_valor": int(escaso)}


def ultima_vies(con, nif: str | None):
    if not nif:
        return None
    return con.execute("SELECT * FROM comprobaciones_vies WHERE nif = ? ORDER BY fecha DESC LIMIT 1",
                       (nif,)).fetchone()


# --- Inversión del sujeto pasivo: compras a la UE y servicios de fuera ---------------------------

def _autoliquidada(con, fecha, concepto, d, regimen: str, tipo: str) -> op.Plan:
    t = _proveedor(con, d.get("tercero"))
    avisos = []
    if regimen in ("ue_bienes", "ue_servicios"):
        prefijo = nifmod.prefijo_ue(t["nif"])
        if not prefijo:
            raise DatoInvalido(f"«{t['nombre']}» no tiene un NIF-IVA de la UE (con prefijo DE, FR, IE...). "
                               "Ponlo en su ficha; si es de fuera de la UE, usa «Servicio de fuera de la UE» "
                               "o «Importación».")
        if prefijo == "XI" and regimen == "ue_servicios":
            raise DatoInvalido("Irlanda del Norte (XI) solo es UE para los bienes: un servicio suyo es "
                               "«Servicio de fuera de la UE».")
        v = ultima_vies(con, t["nif"])
        if v is None:
            avisos.append(f"El NIF-IVA {t['nif']} no se ha comprobado en VIES: compruébalo en la pantalla "
                          "de operaciones internacionales.")
        elif not v["valido"]:
            avisos.append(f"VIES dijo que {t['nif']} NO es válido ({v['fecha'][:10]}): sin NIF-IVA válido, "
                          "la operación no es intracomunitaria.")
    else:
        if nifmod.prefijo_ue(t["nif"]):
            raise DatoInvalido(f"«{t['nombre']}» tiene NIF-IVA de la UE: usa «Compra a la UE».")
        if (t["pais"] or "ES") == "ES" and not (t["nif"] or "").startswith("GB"):
            raise DatoInvalido(f"«{t['nombre']}» figura como proveedor de España: indica su país en la ficha.")
    base, moneda = base_en_euros(d)
    pct = op._pct(d.get("iva_pct") or "21", "El IVA")
    cuota = op._r(D(base) * pct)
    tipo_gasto, grupo, id_e, deducible, inversion = _clasificacion(con, d)
    coste = base + (0 if deducible else cuota)
    lineas = [Linea(tipo_gasto, debe_cent=coste, tercero_id=t["id"], expediente_id=id_e)]
    if cuota and deducible:
        lineas.append(Linea("472", debe_cent=cuota, tercero_id=t["id"]))
    if cuota:
        lineas.append(Linea("477", haber_cent=cuota, tercero_id=t["id"]))
    contra, pendiente = _contrapartida(con, d, base, t["id"], id_e)
    lineas.append(contra)
    numero = (d.get("numero") or "").strip() or None
    nombre = concepto or op.TIPOS_GASTO[tipo_gasto]
    detalle = []
    if moneda["moneda"] != "EUR":
        detalle.append((f"Factura en {moneda['moneda']}: {op._eur(moneda['importe_divisa_cent'])} "
                        f"a {moneda['cambio']} {moneda['moneda']}/€", base))
    detalle += [("Base (la factura viene sin IVA)", base),
                (f"IVA {op._p(pct)} % que nos aplicamos: a pagar a Hacienda", cuota),
                ("El mismo IVA, deducible: se compensa y no se paga nada" if deducible
                 else "Ese IVA no es deducible: se paga y va al gasto", cuota),
                ("Total a pagar al proveedor", base)]
    bien = _bien(nombre, tipo_gasto, fecha, coste, detalle) if inversion else None
    iva = [op._linea_iva("repercutido", base, pct, cuota, True, False, regimen),
           op._linea_iva("soportado", base, pct, cuota, deducible, inversion, regimen)]
    return op.Plan(tipo, fecha, nombre + (f" · factura {numero}" if numero else ""), base, lineas, id_e, t["id"],
                   numero, pendiente=pendiente, grupo=grupo, detalle=detalle, iva=iva, bien=bien, avisos=avisos,
                   datos_extra={**moneda, "regimen": regimen})


def compra_ue(con, fecha, concepto, d) -> op.Plan:
    clase = d.get("clase") or "servicios"
    if clase not in ("servicios", "bienes"):
        raise DatoInvalido("Elige si son bienes o servicios.")
    return _autoliquidada(con, fecha, concepto, d, "ue_bienes" if clase == "bienes" else "ue_servicios", "compra_ue")


def servicio_extranjero(con, fecha, concepto, d) -> op.Plan:
    return _autoliquidada(con, fecha, concepto, d, "isp_extranjero", "servicio_extranjero")


# --- Importación: factura del vendedor y despacho de aduana --------------------------------------

def importacion(con, fecha, concepto, d) -> op.Plan:
    t = _proveedor(con, d.get("tercero"), "vendedor")
    if nifmod.prefijo_ue(t["nif"]):     # incluido XI: los bienes de Irlanda del Norte siguen siendo UE
        raise DatoInvalido(f"«{t['nombre']}» es de la UE: no es una importación, usa «Compra a la UE».")
    precio, moneda = base_en_euros(d)
    tipo_gasto, grupo, id_e, _, inversion = _clasificacion(con, d)
    lineas = [Linea(tipo_gasto, debe_cent=precio, tercero_id=t["id"], expediente_id=id_e)]
    contra, pendiente = _contrapartida(con, d, precio, t["id"], id_e)
    lineas.append(contra)
    numero = (d.get("numero") or "").strip() or None
    nombre = concepto or op.TIPOS_GASTO[tipo_gasto]
    detalle = []
    if moneda["moneda"] != "EUR":
        detalle.append((f"Factura en {moneda['moneda']}: {op._eur(moneda['importe_divisa_cent'])} "
                        f"a {moneda['cambio']} {moneda['moneda']}/€", precio))
    detalle.append(("Precio (sin IVA: el IVA se paga en la aduana)", precio))
    bien = _bien(nombre, tipo_gasto, fecha, precio, detalle) if inversion else None
    return op.Plan("importacion", fecha, f"Importación: {nombre}" + (f" · factura {numero}" if numero else ""), precio,
                   lineas, id_e, t["id"], numero, pendiente=pendiente, grupo=grupo, detalle=detalle, bien=bien,
                   avisos=["Falta el despacho de aduana: cuando llegue el DUA y la factura del transportista, "
                           "apúntalos en «Despacho de aduana»."],
                   datos_extra={**moneda, "regimen": "importacion"})


def importaciones_sin_despacho(con):
    """Importaciones activas a las que aún no se ha apuntado el DUA."""
    return con.execute(
        """SELECT o.*, t.nombre AS tercero FROM operaciones o LEFT JOIN terceros t ON t.id = o.tercero_id
           WHERE o.tipo = 'importacion' AND o.estado = 'activa' AND NOT EXISTS (
               SELECT 1 FROM operaciones x WHERE x.tipo = 'despacho_aduana' AND x.estado = 'activa'
                 AND json_extract(x.datos, '$.importacion') = o.id)
           ORDER BY o.fecha""").fetchall()


def despacho_aduana(con, fecha, concepto, d) -> op.Plan:
    imp = con.execute("SELECT * FROM operaciones WHERE id = ? AND tipo = 'importacion' AND estado = 'activa'",
                      (d.get("importacion") or "",)).fetchone()
    if imp is None:
        raise DatoInvalido("Elige la importación a la que corresponde el DUA.")
    if con.execute("SELECT 1 FROM operaciones WHERE tipo = 'despacho_aduana' AND estado = 'activa'"
                   " AND json_extract(datos, '$.importacion') = ?", (imp["id"],)).fetchone():
        raise DatoInvalido("Esa importación ya tiene su despacho de aduana apuntado.")
    di = json.loads(imp["datos"])
    dua = (d.get("dua") or "").strip()
    if not dua:
        raise DatoInvalido("Escribe el número del DUA: sin DUA a nombre de CEREN el IVA de importación no se deduce.")
    base_iva = op._importe(d.get("base_iva"), "La base del IVA del DUA")
    pct = op._pct(d.get("iva_pct") or "21", "El IVA")
    cuota = op._importe(d.get("cuota_iva"), "El IVA del DUA", opcional=True) or op._r(D(base_iva) * pct)
    aranceles = op._importe(d.get("aranceles"), "Los aranceles", opcional=True) or 0
    comision = op._importe(d.get("comision"), "La comisión", opcional=True) or 0
    pct_com = op._pct(d.get("comision_iva_pct") or "21", "El IVA de la comisión")
    cuota_com = op._r(D(comision) * pct_com)
    tipo_gasto, grupo, id_e = di.get("tipo_gasto"), imp["grupo"] or "comunes", imp["expediente_id"]
    deducible = grupo != "exenta" and op.TRATAMIENTOS[tipo_gasto].iva_deducible > 0
    inversion = tipo_gasto in op.CLASES_BIEN
    transportista = d.get("tercero") or None
    if transportista:
        _proveedor(con, transportista, "transportista")
    coste = aranceles + comision + (0 if deducible else cuota + cuota_com)
    total = cuota + aranceles + comision + cuota_com
    lineas = []
    if coste:
        lineas.append(Linea(tipo_gasto, debe_cent=coste, tercero_id=transportista, expediente_id=id_e))
    if deducible and cuota:
        lineas.append(Linea("472", debe_cent=cuota, tercero_id=transportista))
    if deducible and cuota_com:
        lineas.append(Linea("472", debe_cent=cuota_com, tercero_id=transportista))
    if (d.get("banco") or "") == "pendiente" and not transportista:
        raise DatoInvalido("Para dejarlo pendiente de pagar, elige el transportista o agente de aduanas.")
    contra, pendiente = _contrapartida(con, d, total, transportista, id_e)
    lineas.append(contra)
    detalle = [(f"IVA de importación del DUA {dua} ({op._p(pct)} % de {op._eur(base_iva)} €)"
                + ("" if deducible else ": no deducible, va al coste"), cuota)]
    if aranceles:
        detalle.append(("Aranceles (más coste de lo comprado)", aranceles))
    if comision:
        detalle += [("Comisión del transportista (más coste de lo comprado)", comision),
                    (f"IVA {op._p(pct_com)} % de la comisión", cuota_com)]
    detalle.append(("Total a pagar al transportista o a la aduana", total))
    bien = None
    if inversion and coste:
        original = con.execute("SELECT * FROM bienes WHERE operacion_id = ? AND estado <> 'anulado'",
                               (imp["id"],)).fetchone()
        nombre_bien = f"Aranceles y despacho: {original['nombre'] if original else imp['concepto']}"
        bien = _bien(nombre_bien, tipo_gasto, original["fecha_alta"] if original else fecha, coste, detalle,
                     original["pct_anual"] if original else None,
                     bool(original["escaso_valor"]) if original else None)
    iva = [op._linea_iva("soportado", base_iva, pct, cuota, deducible, inversion, "importacion")]
    if comision:
        iva.append(op._linea_iva("soportado", comision, pct_com, cuota_com, deducible, inversion, "interior"))
    numero = (d.get("numero") or "").strip()
    return op.Plan("despacho_aduana", fecha, concepto or f"Despacho de aduana DUA {dua}: {imp['concepto']}", total,
                   lineas, id_e, transportista, dua, pendiente=pendiente, grupo=grupo, detalle=detalle, iva=iva,
                   bien=bien, datos_extra={"importacion": imp["id"], "factura_transportista": numero,
                                           "tipo_gasto": tipo_gasto})


PREPARAR = {"compra_ue": compra_ue, "servicio_extranjero": servicio_extranjero, "importacion": importacion,
            "despacho_aduana": despacho_aduana}


# --- Modelo 349 ---------------------------------------------------------------------------------

def resumen_349(con, trimestre: str) -> dict:
    """Operaciones intracomunitarias del trimestre por proveedor y clave (A bienes, I servicios).

    Cuadra con las casillas 10-11 del 303 (la base de lo devengado por adquisiciones de la UE).
    """
    desde, hasta = op.trimestre_fechas(trimestre)
    filas = con.execute(
        """SELECT t.nif, t.nombre, l.regimen, SUM(l.base_cent) AS base, count(*) AS n
           FROM iva_lineas l JOIN operaciones o ON o.id = l.operacion_id LEFT JOIN terceros t ON t.id = o.tercero_id
           WHERE o.estado = 'activa' AND l.lado = 'repercutido' AND l.regimen IN ('ue_bienes', 'ue_servicios')
             AND l.fecha BETWEEN ? AND ?
           GROUP BY t.nif, t.nombre, l.regimen ORDER BY t.nombre""", (desde, hasta)).fetchall()
    lineas = [{"pais": (f["nif"] or "")[:2], "nif": (f["nif"] or "")[2:], "nif_completo": f["nif"] or "",
               "nombre": f["nombre"] or "", "clave": "A" if f["regimen"] == "ue_bienes" else "I",
               "base": f["base"], "n": f["n"]} for f in filas]
    total = sum(x["base"] for x in lineas)
    casilla10 = op.iva_por_tipos(con, desde, hasta)["casillas"]["10"]
    return {"trimestre": trimestre, "lineas": lineas, "total": total, "casilla10": casilla10,
            "cuadra": total == casilla10}


# --- VIES ---------------------------------------------------------------------------------------

def _consultar_vies(prefijo: str, numero: str) -> dict:
    """Pregunta a VIES (Comisión Europea) si el NIF-IVA es válido. Solo se envía ese NIF."""
    cuerpo = json.dumps({"countryCode": prefijo, "vatNumber": numero}).encode()
    peticion = urllib.request.Request(VIES_URL, data=cuerpo, method="POST",
                                      headers={"Content-Type": "application/json", "Accept": "application/json",
                                               "User-Agent": "CerenGEST"})
    with urllib.request.urlopen(peticion, timeout=20) as r:
        return json.loads(r.read().decode())


def comprobar_vies(con, tercero_id: str, consultar=None) -> dict:
    """Comprueba en VIES el NIF-IVA del proveedor y guarda la respuesta como prueba."""
    t = _proveedor(con, tercero_id)
    prefijo = nifmod.prefijo_ue(t["nif"])
    if not prefijo:
        raise DatoInvalido(f"«{t['nombre']}» no tiene un NIF-IVA de la UE (con prefijo del país).")
    try:
        r = (consultar or _consultar_vies)(prefijo, t["nif"][2:])
    except Exception as exc:
        raise DatoInvalido(f"No se ha podido consultar VIES ({exc}). Inténtalo más tarde.") from exc
    if "valid" not in r:
        raise DatoInvalido(f"VIES no ha respondido bien: {r.get('userError') or r}.")
    valido = bool(r.get("valid"))
    fila = {"id": nuevo_id(), "tercero_id": t["id"], "nif": t["nif"], "fecha": ahora(), "valido": int(valido),
            "nombre": (r.get("name") or "").strip() or None, "direccion": (r.get("address") or "").strip() or None,
            "respuesta": json.dumps(r, ensure_ascii=False)}
    with transaccion(con):
        con.execute(f"INSERT INTO comprobaciones_vies ({', '.join(fila)}) VALUES ({', '.join('?' for _ in fila)})",
                    list(fila.values()))
    return fila


def proveedores_extranjeros(con):
    """Proveedores de fuera de España, con su última comprobación en VIES (los de la UE)."""
    filas = con.execute("SELECT * FROM terceros WHERE baja = 0 AND (pais <> 'ES' OR nif LIKE 'GB%')"
                        " ORDER BY nombre COLLATE NOCASE").fetchall()
    resultado = []
    for t in filas:
        ue = nifmod.prefijo_ue(t["nif"])
        resultado.append({"t": t, "ue": bool(ue), "vies": ultima_vies(con, t["nif"]) if ue else None})
    return resultado


def operaciones_del_anio(con, anio: int) -> list[dict]:
    """Las operaciones internacionales del año, con lo que queda por pagar de cada una."""
    filas = con.execute(
        f"""SELECT o.*, t.nombre AS tercero, t.nif FROM operaciones o LEFT JOIN terceros t ON t.id = o.tercero_id
            WHERE o.tipo IN ({', '.join('?' for _ in TIPOS_INTERNACIONALES)}) AND substr(o.fecha, 1, 4) = ?
            ORDER BY o.fecha DESC, o.creado DESC""", (*TIPOS_INTERNACIONALES, str(anio))).fetchall()
    return [{**dict(f), "queda": op.pendiente_de(con, f) if f["pendiente"] and f["estado"] == "activa" else 0}
            for f in filas]
