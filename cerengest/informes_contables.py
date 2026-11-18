"""Informes de la contabilidad: resultado del año por meses y balance de situación (P7, tarea 1).

- Resultado: ingresos y gastos de cada mes y acumulados, con el año anterior al lado. No cuenta la
  regularización del cierre (como `ejercicios.resultado`). Debajo, el resultado fiscal: el rendimiento de la
  actividad de `modelos.rendimiento_fiscal` (la regla de lo no deducible está allí, no se repite aquí).
- Balance: abreviado del PGC de pymes. Cada cuenta va a un epígrafe por su prefijo (el más largo gana). Una
  cuenta (o un cliente o proveedor) con saldo contrario al de su naturaleza cambia de lado: un cliente con saldo
  a su favor pasa al pasivo; un banco en descubierto, también. Si no cuadra se dice cuánto y qué cuentas no
  tienen epígrafe.
"""

from __future__ import annotations

from datetime import date

from . import operaciones as op

ANC, AC, PAT, PNC, PC = "activo_no_corriente", "activo_corriente", "patrimonio", "pasivo_no_corriente", "pasivo_corriente"
MASAS = {ANC: "Activo no corriente", AC: "Activo corriente", PAT: "Patrimonio",
         PNC: "Pasivo no corriente", PC: "Pasivo corriente"}
ACTIVO = (ANC, AC)

RESULTADO_EJERCICIO = "Resultado del ejercicio (aún sin cerrar)"
RESULTADO_ANTERIOR = "Resultado de años anteriores sin cerrar"

# prefijos → (masa, epígrafe, a dónde va si el saldo es el contrario, se mira por cliente o proveedor)
_REGLAS = [
    (("20", "21", "22", "23", "28", "29"), ANC, "Inmovilizado (menos su amortización)", None, False),
    (("24", "25", "26", "27"), ANC, "Fianzas e inversiones a largo plazo", None, False),
    (("3",), AC, "Existencias", None, False),
    (("43", "44"), AC, "Clientes y otros deudores", (PC, "Clientes con saldo a su favor"), True),
    (("438",), PC, "Anticipos de clientes", (AC, "Clientes y otros deudores"), True),
    (("40", "41"), PC, "Proveedores y acreedores", (AC, "Proveedores con saldo a nuestro favor"), True),
    (("407",), AC, "Proveedores con saldo a nuestro favor", (PC, "Proveedores y acreedores"), True),
    (("460",), AC, "Clientes y otros deudores", None, False),
    (("465", "466"), PC, "Sueldos pendientes de pagar", None, False),
    (("470", "471", "472", "473"), AC, "Hacienda deudora", (PC, "Hacienda y Seguridad Social acreedoras"), False),
    (("474", "475", "476", "477", "479"), PC, "Hacienda y Seguridad Social acreedoras", (AC, "Hacienda deudora"),
     False),
    (("480",), AC, "Gastos pagados por adelantado", None, False),
    (("485",), PC, "Ingresos cobrados por adelantado", None, False),
    (("10",), PAT, "Fondo de la comunidad", None, False),
    (("11",), PAT, "Aportaciones de los socios", None, False),
    (("12",), PAT, "Resultados pendientes de repartir", None, False),
    (("557",), PAT, "Resultado y retribución de los socios", None, False),
    (("17",), PNC, "Préstamos a largo plazo", None, False),
    (("18",), PNC, "Fianzas recibidas a largo plazo", None, False),
    (("50", "51", "52"), PC, "Préstamos y otras deudas a corto plazo", None, False),
    (("53", "54"), AC, "Inversiones a corto plazo", None, False),
    (("551", "552", "553", "554"), AC, "Socios y entidades vinculadas: nos deben",
     (PC, "Socios y entidades vinculadas: les debemos"), False),
    (("555",), AC, "Partidas pendientes de aplicar", (PC, "Partidas pendientes de aplicar"), False),
    (("560", "561"), PC, "Fianzas recibidas a corto plazo", None, False),
    (("565", "566"), AC, "Fianzas entregadas a corto plazo", None, False),
    (("57",), AC, "Bancos y caja", (PC, "Bancos en descubierto"), False),
]
REGLAS = {p: (masa, ep, alt, por_tercero) for prefijos, masa, ep, alt, por_tercero in _REGLAS
          for p in prefijos}


def regla(cuenta: str):
    """(masa, epígrafe, alternativa, por tercero) de una cuenta por su prefijo más largo; None si no tiene."""
    for largo in range(len(cuenta), 0, -1):
        r = REGLAS.get(cuenta[:largo])
        if r:
            return r
    return None


def _signo(masa: str, saldo: int) -> int:
    """Saldo deudor (debe − haber) → importe en positivo según el lado del balance."""
    return saldo if masa in ACTIVO else -saldo


# --- Resultado del año ---------------------------------------------------------------------------------------------

def _por_meses(con, anio: int) -> dict[int, tuple[int, int]]:
    filas = con.execute(
        f"""SELECT CAST(substr(a.fecha, 6, 2) AS INTEGER) AS mes,
                   SUM(CASE WHEN ap.cuenta LIKE '7%' THEN ap.haber_cent - ap.debe_cent ELSE 0 END) AS ingresos,
                   SUM(CASE WHEN ap.cuenta LIKE '6%' THEN ap.debe_cent - ap.haber_cent ELSE 0 END) AS gastos
            FROM apuntes ap JOIN asientos a ON a.id = ap.asiento_id
            WHERE (ap.cuenta LIKE '6%' OR ap.cuenta LIKE '7%') AND substr(a.fecha, 1, 4) = ?
              AND {op.SIN_REGULARIZACION}
            GROUP BY mes""", (str(anio),)).fetchall()
    return {f["mes"]: (f["ingresos"], f["gastos"]) for f in filas}


def resultado_mensual(con, anio: int, hoy: date | None = None) -> dict:
    """Ingresos, gastos y resultado de cada mes y acumulados, con el año anterior al lado, y el resultado fiscal."""
    from . import modelos

    hoy = hoy or date.today()
    actual, anterior = _por_meses(con, anio), _por_meses(con, anio - 1)
    hasta_mes = hoy.month if anio == hoy.year else 12
    meses, acum, acum_ant = [], 0, 0
    tot_ing = tot_gas = 0
    for m in range(1, 13):
        ing, gas = actual.get(m, (0, 0))
        ing_a, gas_a = anterior.get(m, (0, 0))
        acum_ant += ing_a - gas_a
        if m > hasta_mes and not ing and not gas:
            meses.append({"mes": m, "futuro": True, "anterior": ing_a - gas_a, "anterior_acumulado": acum_ant})
            continue
        acum += ing - gas
        tot_ing += ing
        tot_gas += gas
        meses.append({"mes": m, "futuro": False, "ingresos": ing, "gastos": gas, "resultado": ing - gas,
                      "acumulado": acum, "anterior": ing_a - gas_a, "anterior_acumulado": acum_ant})
    fiscal = modelos.rendimiento_fiscal(con, f"{anio}-01-01", f"{anio}-12-31")
    resultado = tot_ing - tot_gas
    return {
        "anio": anio, "meses": meses, "ingresos": tot_ing, "gastos": tot_gas, "resultado": resultado,
        "anterior": acum_ant,
        "fiscal": {
            "resultado_contable": resultado,
            "otros_ingresos": fiscal["otros_ingresos"],          # intereses y demás: no son de la actividad
            "no_deducible": tot_gas - fiscal["gastos"],          # gastos que no restan en el IRPF
            "rendimiento": fiscal["rendimiento"],
        },
    }


# --- Balance de situación ------------------------------------------------------------------------------------------

def balance(con, fecha: str) -> dict:
    """Balance abreviado a una fecha (incluida). Activo = patrimonio + pasivo, o se dice la diferencia."""
    anio = fecha[:4]
    nombres = dict(con.execute("SELECT codigo, nombre FROM cuentas").fetchall())
    terceros = dict(con.execute("SELECT id, nombre FROM terceros").fetchall())
    filas = con.execute(
        """SELECT ap.cuenta, ap.tercero_id, substr(a.fecha, 1, 4) < ? AS anterior,
                  SUM(ap.debe_cent - ap.haber_cent) AS saldo
           FROM apuntes ap JOIN asientos a ON a.id = ap.asiento_id
           WHERE a.fecha <= ? GROUP BY ap.cuenta, ap.tercero_id, anterior""", (anio, fecha)).fetchall()

    # Saldos: por cuenta; en las cuentas «por tercero», por cuenta y cliente o proveedor.
    saldos: dict[tuple, int] = {}
    resultado = {False: 0, True: 0}            # cuentas 6 y 7: del año / de años anteriores sin cerrar
    for f in filas:
        cuenta = f["cuenta"]
        if cuenta[0] in "67":
            resultado[bool(f["anterior"])] += f["saldo"]
            continue
        r = regla(cuenta)
        clave = (cuenta, f["tercero_id"] if r and r[3] else None)
        saldos[clave] = saldos.get(clave, 0) + f["saldo"]

    masas = {m: {} for m in MASAS}           # masa → epígrafe → lista de cuentas
    sin_epigrafe = []

    def poner(masa, epigrafe, linea):
        masas[masa].setdefault(epigrafe, []).append(linea)

    for (cuenta, tercero), saldo in sorted(saldos.items(), key=lambda x: (x[0][0], terceros.get(x[0][1]) or "")):
        if not saldo:
            continue
        r = regla(cuenta)
        nombre = nombres.get(cuenta, cuenta)
        if tercero:
            nombre = f"{nombre}: {terceros.get(tercero, '¿?')}"
        if r is None:
            sin_epigrafe.append({"cuenta": cuenta, "nombre": nombre, "saldo": saldo})
            continue
        masa, epigrafe, alternativa, _ = r
        importe = _signo(masa, saldo)
        if importe < 0 and alternativa:
            masa, epigrafe = alternativa
            importe = _signo(masa, saldo)
        poner(masa, epigrafe, {"cuenta": cuenta, "nombre": nombre, "tercero_id": tercero, "importe": importe})

    for anterior, etiqueta in ((True, RESULTADO_ANTERIOR), (False, RESULTADO_EJERCICIO)):
        if resultado[anterior]:
            poner(PAT, etiqueta, {"cuenta": "6/7", "nombre": "Ingresos menos gastos", "tercero_id": None,
                                  "importe": -resultado[anterior]})

    salida, totales = {}, {}
    for masa, epigrafes in masas.items():
        lista = [{"nombre": ep, "importe": sum(c["importe"] for c in cuentas), "cuentas": cuentas}
                 for ep, cuentas in epigrafes.items()]
        totales[masa] = sum(e["importe"] for e in lista)
        salida[masa] = {"nombre": MASAS[masa], "epigrafes": lista, "total": totales[masa]}
    activo = totales[ANC] + totales[AC]
    patrimonio_pasivo = totales[PAT] + totales[PNC] + totales[PC]
    return {"fecha": fecha, "masas": salida, "activo": activo, "patrimonio_pasivo": patrimonio_pasivo,
            "diferencia": activo - patrimonio_pasivo, "sin_epigrafe": sin_epigrafe}


def fecha_balance(anio: int, hoy: date | None = None) -> str:
    """31/12 del año elegido, o hoy si es el año en curso."""
    hoy = hoy or date.today()
    return hoy.isoformat() if anio == hoy.year else f"{anio}-12-31"
