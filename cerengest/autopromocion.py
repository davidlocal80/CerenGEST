"""Cuadro de costes de autopromoción (P4, tarea 6).

Reproduce el «Análisis de costes de autopromoción» de los Excel del estudio (E20_089, E25_009, E25_067 y E25_075):
lo que le cuesta al cliente hacerse la casa, por bloques. Todos los porcentajes e importes se pueden cambiar en cada
cuadro; los de partida son los de esos Excel.

- **Parcela:** precio, ITP 8 % (si vende una empresa, IVA 21 % y AJD 1,5 %) y notaría, registro y gestoría.
- **Ejecución:** PEM (el estimado con «Superficies y usos» o el de la ficha) e IVA 10 %.
- **Honorarios:** proyecto (el presupuesto aceptado o un % del «PEM virtual»), dirección de obra, dirección de
  ejecución y coordinación de seguridad y salud (% del PEM virtual), estudio geotécnico, organismo de control
  (opcional) e IVA 21 % (sin el organismo de control).
- **Tasas y licencias:** licencia urbanística (4 % del PEM virtual), enganche de luz y de agua y saneamiento.
- **Gestiones:** registro de la propiedad; seguro decenal (0,5 % del PEM) y AJD de obra nueva (1,5 % del PEM), solo
  si se quiere vender.
- **PEM virtual** = (superficie distribuida + no distribuida × 50 %) × «módulo para presupuesto» (1.000 €/m²): la
  base que usan el Ayuntamiento para la licencia y los porcentajes de honorarios (en los Excel, la no distribuida
  cuenta al 50 %; en E25_075, al 80 %: es editable).

Se guarda por expediente con versiones (`autopromocion`); un cuadro guardado no cambia.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from .bd import ahora, nuevo_id, transaccion
from .terceros import DatoInvalido

D = Decimal
CERO = D(0)

PARTIDA = {
    "parcela_precio": "0", "itp_pct": "8", "vendedor_empresa": False, "iva_parcela_pct": "21", "ajd_parcela_pct": "1.5",
    "notaria": "2200",
    "pem": "0", "iva_obra_pct": "10",
    "proyecto_importe": "", "do_importe": "", "presupuesto": "", "proyecto_pct": "5.60", "do_pct": "2.40", "de_pct": "2.40", "css_pct": "0.70",
    "geotecnico": "1000", "oct": "0", "iva_honorarios_pct": "21",
    "licencia_pct": "4", "luz": "500", "agua": "1500",
    "registro": "800", "decenal_pct": "0.5", "ajd_obra_pct": "1.5", "para_vender": False,
    "sup_distribuida": "0", "sup_no_distribuida": "0", "modulo_virtual": "1000", "no_distribuida_pct": "50",
    "base_pem": "modulo",           # de qué cálculo sale el PEM base: estudio, coacyle, coal o modulo
}
NOTAS = [
    "*1 El seguro decenal, el AJD de la obra nueva y el organismo de control solo son necesarios si se quiere vender "
    "la vivienda antes de diez años.",
    "*2 Importes orientativos: dependen del Ayuntamiento y de las compañías.",
    "*3 Si el vendedor de la parcela es una empresa, en lugar del ITP se paga IVA (21 %) y AJD (1,5 %).",
    "*4 El PEM es un valor aproximado: no incluye piscina, urbanización exterior ni mobiliario salvo que estén en las "
    "superficies.",
    "*5 IVA de la obra al 10 % (vivienda).",
]


def _d(valor, nombre: str = "valor") -> Decimal:
    from .expedientes import leer_numero

    if isinstance(valor, Decimal):
        return valor
    texto = str(valor if valor is not None else "").strip()
    if not texto:
        return CERO
    try:
        return leer_numero(texto)
    except Exception as exc:
        raise DatoInvalido(f"{nombre}: «{texto}» no es un número.", campo=nombre) from exc


def _r2(x: Decimal) -> Decimal:
    return x.quantize(D("0.01"), rounding=ROUND_HALF_UP)


def calcular(datos: dict) -> dict:
    """Bloques con sus líneas (concepto, importe, nota) y el total. Función pura."""
    v = {**PARTIDA, **datos}
    num = {k: _d(x, k) for k, x in v.items()
           if not isinstance(x, (bool, list, dict)) and k not in ("presupuesto", "base_pem")}
    pct = lambda clave: num[clave] / 100  # noqa: E731
    pem_virtual = _r2((num["sup_distribuida"] + num["sup_no_distribuida"] * pct("no_distribuida_pct"))
                      * num["modulo_virtual"])
    # P4: el PEM base se elige entre los cálculos del expediente (estudio, COACYLE, COAL) o el de módulo
    calculos = v.get("calculos_pem") or {}
    elegido = calculos.get(v.get("base_pem") or "modulo") or {}
    if v.get("base_pem") not in (None, "", "modulo") and elegido.get("importe") not in (None, ""):
        pem_virtual = _r2(_d(elegido["importe"]))
    base_nombre = elegido.get("nombre") or "Módulo para presupuesto"
    pem = num["pem"]

    precio = num["parcela_precio"]
    if v["vendedor_empresa"]:
        parcela = [("Precio de la parcela", precio, ""), (f"IVA ({_txt(num['iva_parcela_pct'])} %)", precio * pct("iva_parcela_pct"), "*3"),
                   (f"AJD ({_txt(num['ajd_parcela_pct'])} %)", precio * pct("ajd_parcela_pct"), "*3")]
    else:
        parcela = [("Precio de la parcela", precio, ""), (f"ITP ({_txt(num['itp_pct'])} %)", precio * pct("itp_pct"), "*3")]
    parcela.append(("Notaría, registro y gestoría", num["notaria"], "*2"))

    ejecucion = [("PEM (ejecución material)", pem, "*4"),
                 (f"IVA ({_txt(num['iva_obra_pct'])} %)", pem * pct("iva_obra_pct"), "*5")]

    def presupuestado(nombre, clave_importe, clave_pct):
        """Lo presupuestado por el estudio (importe y su % del PEM virtual) o, si no hay, el % escrito."""
        if str(v.get(clave_importe) or "").strip():
            importe = num[clave_importe]
            sobre = f"{_txt(_r2(importe / pem_virtual * 100))} % del PEM virtual; " if pem_virtual else ""
            return (f"{nombre} ({sobre}presupuestado)", importe, "presupuesto")
        return (f"{nombre} ({_txt(num[clave_pct])} % del PEM virtual)", pem_virtual * pct(clave_pct), "")

    honorarios = [presupuestado("Proyecto", "proyecto_importe", "proyecto_pct"),
                  presupuestado("Dirección de obra", "do_importe", "do_pct"),
                  (f"Dirección de ejecución ({_txt(num['de_pct'])} % del PEM virtual)", pem_virtual * pct("de_pct"), ""),
                  (f"Coordinación de seguridad y salud ({_txt(num['css_pct'])} % del PEM virtual)",
                   pem_virtual * pct("css_pct"), ""),
                  ("Estudio geotécnico", num["geotecnico"], "")]
    base_iva = sum((x[1] for x in honorarios), CERO)
    honorarios.append((f"IVA ({_txt(num['iva_honorarios_pct'])} %, sin el organismo de control)",
                       base_iva * pct("iva_honorarios_pct"), ""))
    honorarios.append(("Organismo de control técnico", num["oct"], "*1"))

    tasas = [(f"Licencia urbanística ({_txt(num['licencia_pct'])} % del PEM virtual)", pem_virtual * pct("licencia_pct"), "*2"),
             ("Enganche de luz", num["luz"], "*2"), ("Enganche de agua y saneamiento", num["agua"], "*2")]

    gestiones = [("Registro de la propiedad", num["registro"], "")]
    venta = [(f"Seguro decenal ({_txt(num['decenal_pct'])} % del PEM)", pem * pct("decenal_pct"), "*1"),
             (f"AJD de la obra nueva ({_txt(num['ajd_obra_pct'])} % del PEM)", pem * pct("ajd_obra_pct"), "*1")]

    bloques = []
    total = CERO
    for nombre, lineas, extra in (("Parcela", parcela, []), ("Ejecución", ejecucion, []),
                                  ("Honorarios", honorarios, []), ("Tasas y licencias", tasas, []),
                                  ("Gestiones", gestiones, venta)):
        cuentan = [(c, _r2(i), n, True) for c, i, n in lineas]
        cuentan += [(c, _r2(i), n, bool(v["para_vender"])) for c, i, n in extra]
        subtotal = sum((i for _, i, _, entra in cuentan if entra), CERO)
        total += subtotal
        bloques.append({"nombre": nombre, "subtotal": subtotal,
                        "lineas": [{"concepto": c, "importe": i, "nota": n, "entra": entra} for c, i, n, entra in cuentan]})
    # Fases de cobro del presupuesto (como la tabla del lado de los Excel): importe, IVA y total de cada hito.
    iva_h = pct("iva_honorarios_pct")
    fases = [{"nombre": f["nombre"], "pct": _d(f.get("pct") or 0), "base": _r2(_d(f["importe"])),
              "iva": _r2(_d(f["importe"]) * iva_h), "total": _r2(_d(f["importe"])) + _r2(_d(f["importe"]) * iva_h)}
             for f in (v.get("fases_cobro") or [])]
    return {"bloques": bloques, "total": total, "pem_virtual": pem_virtual, "pem": pem,
            "superficie": num["sup_distribuida"] + num["sup_no_distribuida"], "notas": NOTAS,
            "para_vender": bool(v["para_vender"]), "fases_cobro": fases, "presupuesto": v.get("presupuesto") or "",
            "base_nombre": base_nombre}


def _txt(x: Decimal) -> str:
    t = f"{x.normalize():f}".replace(".", ",")
    return t


def propuesta(con, id_expediente: str) -> dict:
    """Datos de partida para un cuadro nuevo: PEM y superficies del expediente, honorarios del presupuesto aceptado
    y, si ya hay un cuadro, sus porcentajes."""
    from . import expedientes as exp
    from . import superficies as sup

    anterior = ultima(con, id_expediente)
    datos = dict(PARTIDA) if anterior is None else {**PARTIDA, **json.loads(anterior["datos"])}
    filas = sup.filas(con, id_expediente)
    virtual = sup.modulos_virtual(con, date.today().year)
    datos.update(modulo_virtual=str(virtual["virtual_modulo"]), no_distribuida_pct=str(virtual["virtual_no_dist_pct"]))
    if filas:
        distribuida, resto = sup.superficies_virtual(filas)
        datos.update(sup_distribuida=str(distribuida), sup_no_distribuida=str(resto))
        try:
            datos["pem"] = str(sup.estimar_pem(con, filas, date.today().year,
                                               exp.ficha(con, id_expediente).get("obra.calidad") or "media").pem)
        except DatoInvalido:
            pass
    if D(str(datos.get("pem") or 0)) == 0 and exp.ficha(con, id_expediente).get("obra.pem"):
        datos["pem"] = exp.ficha(con, id_expediente)["obra.pem"]
    datos.update(honorarios_presupuestados(con, id_expediente))
    calculos = calculos_del_expediente(con, id_expediente)
    datos["calculos_pem"] = calculos
    if anterior is None or datos.get("base_pem") not in calculos:
        del_obra = next((k for k, c in calculos.items() if c.get("del_obra") and c.get("importe")), None)
        datos["base_pem"] = del_obra or "modulo"
    return datos


def calculos_del_expediente(con, id_expediente: str) -> dict:
    """Los PEM de la calculadora del expediente, guardables (importes como texto)."""
    from . import superficies as sup

    return {k: {**c, "importe": str(c["importe"]) if c["importe"] is not None else None}
            for k, c in sup.calculos_pem(con, id_expediente, date.today().year).items()}


def honorarios_presupuestados(con, id_expediente: str) -> dict:
    """Proyecto y dirección de obra tal como se presupuestaron: el presupuesto aceptado o, si no hay, el último que
    no esté rechazado ni sustituido, repartido por sus fases de facturación (las que dependen del estudio son el
    proyecto; las de la obra, la dirección de obra). Sin presupuesto, se dejan los porcentajes."""
    from .hitos import depende_del_estudio

    p = con.execute("""SELECT id, version, estado, resultado FROM presupuestos WHERE expediente_id = ?
                       AND estado NOT IN ('rechazado', 'sustituido')
                       ORDER BY estado = 'aceptado' DESC, version DESC LIMIT 1""", (id_expediente,)).fetchone()
    if p is None:
        return {"proyecto_importe": "", "do_importe": "", "presupuesto": "", "fases_cobro": []}
    fases = json.loads(p["resultado"]).get("fases") or []
    proyecto = sum((_d(f["importe"]) for f in fases if depende_del_estudio(f["nombre"])), CERO)
    obra = sum((_d(f["importe"]) for f in fases if not depende_del_estudio(f["nombre"])), CERO)
    return {"proyecto_importe": str(_r2(proyecto)) if proyecto else "",
            "do_importe": str(_r2(obra)) if obra else "",
            "presupuesto": f"v{p['version']} ({p['estado']})",
            "fases_cobro": [{"nombre": f["nombre"], "pct": str(f["pct"]), "importe": str(_r2(_d(f["importe"])))}
                            for f in fases]}


def versiones(con, id_expediente: str):
    return con.execute("SELECT * FROM autopromocion WHERE expediente_id = ? ORDER BY version DESC",
                       (id_expediente,)).fetchall()


def ultima(con, id_expediente: str):
    return con.execute("SELECT * FROM autopromocion WHERE expediente_id = ? ORDER BY version DESC LIMIT 1",
                       (id_expediente,)).fetchone()


def obtener(con, id_cuadro: str):
    fila = con.execute("SELECT * FROM autopromocion WHERE id = ?", (id_cuadro,)).fetchone()
    if fila is None:
        raise DatoInvalido("Ese cuadro no existe.")
    return fila


def guardar(con, id_expediente: str, datos: dict) -> str:
    """Guarda una versión nueva (los cuadros guardados no cambian)."""
    if not con.execute("SELECT 1 FROM expedientes WHERE id = ?", (id_expediente,)).fetchone():
        raise DatoInvalido("Ese expediente no existe.")
    limpios = {k: (bool(datos.get(k)) if isinstance(PARTIDA[k], bool) else str(datos.get(k, PARTIDA[k]) or ""))
               for k in PARTIDA}
    limpios["calculos_pem"] = {k: {"nombre": str(c.get("nombre", "")), "importe": c.get("importe"),
                                   "nota": str(c.get("nota", "")), "del_obra": bool(c.get("del_obra"))}
                               for k, c in (datos.get("calculos_pem") or {}).items()}
    limpios["fases_cobro"] = [{"nombre": str(f["nombre"]), "pct": str(f.get("pct") or "0"), "importe": str(f["importe"])}
                              for f in (datos.get("fases_cobro") or [])]
    calcular(limpios)                       # valida los números antes de guardar
    with transaccion(con):
        n = con.execute("SELECT COALESCE(MAX(version), 0) + 1 FROM autopromocion WHERE expediente_id = ?",
                        (id_expediente,)).fetchone()[0]
        id_c = nuevo_id()
        con.execute("INSERT INTO autopromocion (id, expediente_id, version, fecha, datos, creado) VALUES (?, ?, ?, ?, ?, ?)",
                    (id_c, id_expediente, n, date.today().isoformat(), json.dumps(limpios, ensure_ascii=False), ahora()))
    return id_c


def datos_plantilla(fila) -> dict:
    """Lo que recibe la plantilla Word «autopromocion.docx» (importes con formato español)."""
    from .documentos import euros

    r = calcular(json.loads(fila["datos"]))
    return {"version": fila["version"], "fecha": fila["fecha"], "total": euros(r["total"]),
            "pem": euros(r["pem"]), "pem_virtual": euros(r["pem_virtual"]), "notas": r["notas"],
            "para_vender": r["para_vender"], "presupuesto": r["presupuesto"], "base_nombre": r["base_nombre"],
            "fases_cobro": [{"nombre": f["nombre"], "base": euros(f["base"]), "iva": euros(f["iva"]),
                             "total": euros(f["total"])} for f in r["fases_cobro"]],
            "bloques": [{"nombre": b["nombre"], "subtotal": euros(b["subtotal"]),
                         "lineas": [{"concepto": l["concepto"], "importe": euros(l["importe"]),
                                     "nota": l["nota"] if l["nota"] not in ("presupuesto",) else "",
                                     "entra": l["entra"]} for l in b["lineas"]]} for b in r["bloques"]]}
