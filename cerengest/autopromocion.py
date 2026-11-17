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
    "proyecto_importe": "", "proyecto_con_do": False, "proyecto_pct": "5.60", "do_pct": "2.40", "de_pct": "2.40", "css_pct": "0.70",
    "geotecnico": "1000", "oct": "0", "iva_honorarios_pct": "21",
    "licencia_pct": "4", "luz": "500", "agua": "1500",
    "registro": "800", "decenal_pct": "0.5", "ajd_obra_pct": "1.5", "para_vender": False,
    "sup_distribuida": "0", "sup_no_distribuida": "0", "modulo_virtual": "1000", "no_distribuida_pct": "50",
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
    num = {k: _d(x, k) for k, x in v.items() if not isinstance(x, bool)}
    pct = lambda clave: num[clave] / 100  # noqa: E731
    pem_virtual = _r2((num["sup_distribuida"] + num["sup_no_distribuida"] * pct("no_distribuida_pct"))
                      * num["modulo_virtual"])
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

    if str(v.get("proyecto_importe") or "").strip():
        proyecto = ("Proyecto y dirección de obra (arquitecto)" if v.get("proyecto_con_do") else "Proyecto (arquitecto)",
                    num["proyecto_importe"], "presupuesto")
    else:
        proyecto = (f"Proyecto ({_txt(num['proyecto_pct'])} % del PEM virtual)", pem_virtual * pct("proyecto_pct"), "")
    honorarios = [proyecto,
                  (f"Dirección de obra ({_txt(num['do_pct'])} % del PEM virtual)", pem_virtual * pct("do_pct"), ""),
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
    return {"bloques": bloques, "total": total, "pem_virtual": pem_virtual, "pem": pem,
            "superficie": num["sup_distribuida"] + num["sup_no_distribuida"], "notas": NOTAS,
            "para_vender": bool(v["para_vender"])}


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
    if filas:
        distribuida = sum((f.m2 for f in filas if f.clase == "distribuida"), CERO)
        no_dist = sum((f.m2_computables for f in filas if f.clase in ("no_distribuida", "porches", "garaje")), CERO)
        datos.update(sup_distribuida=str(distribuida), sup_no_distribuida=str(no_dist))
        try:
            datos["pem"] = str(sup.estimar_pem(con, filas, date.today().year,
                                               exp.ficha(con, id_expediente).get("obra.calidad") or "media").pem)
        except DatoInvalido:
            pass
    if D(str(datos.get("pem") or 0)) == 0 and exp.ficha(con, id_expediente).get("obra.pem"):
        datos["pem"] = exp.ficha(con, id_expediente)["obra.pem"]
    aceptado = con.execute("SELECT base_cent, entrada FROM presupuestos WHERE expediente_id = ? AND estado = 'aceptado'"
                           " ORDER BY version DESC LIMIT 1", (id_expediente,)).fetchone()
    if aceptado and not str(datos.get("proyecto_importe") or "").strip():
        datos["proyecto_importe"] = str(D(aceptado["base_cent"]) / 100)
        tipo = (json.loads(aceptado["entrada"]).get("tipo") or "").upper()
        if tipo.endswith("_DO") or "DIRECCION" in tipo:
            # el presupuesto ya incluye la dirección de obra del arquitecto: no se cuenta dos veces
            datos.update(proyecto_con_do=True, do_pct="0")
    return datos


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
            "para_vender": r["para_vender"],
            "bloques": [{"nombre": b["nombre"], "subtotal": euros(b["subtotal"]),
                         "lineas": [{"concepto": l["concepto"], "importe": euros(l["importe"]),
                                     "nota": l["nota"] if l["nota"] not in ("presupuesto",) else "",
                                     "entra": l["entra"]} for l in b["lineas"]]} for b in r["bloques"]]}
