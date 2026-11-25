"""Bolsas: cuentas del PGC agrupadas con nombre y palabras llanas; bancos y socios."""

from __future__ import annotations

import re
from decimal import Decimal
from ..bd import transaccion
from ..terceros import DatoInvalido
from .calculo import _p

D = Decimal


# --- Bolsas -------------------------------------------------------------------------------------

# clase → (palabra al debe, palabra al haber, saldo deudor, saldo acreedor)
PALABRAS = {
    "banco": ("entra", "sale", "hay", "en descubierto"),
    "clientes": ("nos deben", "nos pagan", "nos deben", "les debemos"),
    "suplidos": ("adelantado por el cliente", "recibido o facturado", "el cliente nos debe", "tenemos del cliente"),
    "proveedores": ("les pagamos", "les debemos", "nos deben", "les debemos"),
    "socio": ("retira", "aporta", "nos debe", "le debemos"),
    "hacienda": ("a nuestro favor", "a pagar", "nos debe", "le debemos"),
    "gastos": ("gastado", "gasto anulado", "gastado", "—"),
    "ingresos": ("ingreso anulado", "ganado", "—", "ganado"),
    "otros": ("debe", "haber", "saldo deudor", "saldo acreedor"),
    # P15, entidad de una persona física: lo personal (fuera de la actividad) y lo que comparte con otra persona
    "titular": ("sale para lo personal", "entra de lo personal", "gastado en lo personal", "ingresado de lo personal"),
    "compartidos": ("me deben", "me pagan", "me deben", "les debo"),
}
# Bolsas de la clase «otros»: palabras llanas en lugar de «saldo deudor / acreedor».
FRASES_OTRAS = {
    "fondo": ("pérdidas acumuladas", "patrimonio de los socios"),
    "equipos": ("valor de los equipos", "—"),
    "otras": ("pendiente de aclarar", "pendiente de aclarar"),
    "inversiones": ("lo invertido", "—"),          # P25
}
CLASES = {"banco": "Bancos y caja", "clientes": "Clientes", "suplidos": "Tasas de clientes",
          "proveedores": "Proveedores", "socio": "Socios", "hacienda": "Hacienda", "gastos": "Gastos",
          "ingresos": "Ingresos", "titular": "Lo personal", "compartidos": "Gastos compartidos", "otros": "Otras"}
# En la entidad de una persona física no hay socios: el fondo es su patrimonio (P15).
FRASES_PERSONA = {"fondo": ("pérdidas acumuladas", "patrimonio y resultados acumulados")}
TIPO_PERSONA = "persona_fisica"
# P25: pareja, familia o grupo sin NIF, solo para organizarse. Sus miembros son bolsas de la clase «socio» (con su
# porcentaje y su cuenta corriente); lo común pasa por la 550, como lo personal de una persona.
TIPO_GRUPO = "grupo"
FRASES_GRUPO = {"fondo": ("pérdidas acumuladas", "patrimonio común")}


def _tipo(con) -> str | None:
    fila = con.execute("SELECT valor FROM metadatos WHERE clave = 'tipo'").fetchone()
    return fila[0] if fila else None


def es_persona(con) -> bool:
    """La entidad es de una persona física (su actividad y su casa), no de la comunidad."""
    return _tipo(con) == TIPO_PERSONA


def es_grupo(con) -> bool:
    """P25: la entidad es de una pareja, una familia o un grupo sin NIF (sin actividad ni modelos)."""
    return _tipo(con) == TIPO_GRUPO


def frases_otras(con) -> dict:
    tipo = _tipo(con)
    if tipo == TIPO_PERSONA:
        return {**FRASES_OTRAS, **FRASES_PERSONA}
    if tipo == TIPO_GRUPO:
        return {**FRASES_OTRAS, **FRASES_GRUPO}
    return FRASES_OTRAS

BOLSAS_INICIALES = [
    # codigo, nombre, clase, cuentas
    ("banco", "Banco", "banco", "572"),
    ("caja", "Caja (efectivo)", "banco", "570"),
    ("clientes", "Clientes", "clientes", "430|438"),
    ("suplidos", "Tasas y provisiones de clientes", "suplidos", "4400"),
    ("proveedores", "Proveedores y colaboradores", "proveedores", "400|410"),
    ("hacienda_iva", "Hacienda: IVA", "hacienda", "472|477|4750|4709|4700"),
    ("hacienda_ret", "Hacienda: retenciones", "hacienda", "473|4751"),
    ("gastos", "Gastos", "gastos", "6"),
    ("ingresos", "Ingresos", "ingresos", "7"),
    ("fondo", "Fondo de la comunidad y resultados", "otros", "1"),
    ("equipos", "Equipos y mobiliario", "otros", "2"),
    ("otras", "Otras cuentas", "otros", "4|5"),
]

CUENTAS_NUEVAS = [
    ("118", "Aportaciones de los socios", "patrimonio"),
    ("438", "Anticipos de clientes", "pasivo"),
    ("6291", "Gastos de representación", "gasto"),
    ("6292", "Gastos de manutención en desplazamientos", "gasto"),
    ("6295", "Gastos de vehículos", "gasto"),
    ("678", "Gastos excepcionales y donaciones", "gasto"),
    ("4400", "Deudores por suplidos y provisiones de clientes", "activo"),
    ("206", "Aplicaciones informáticas", "activo"),
    ("2806", "Amortización acumulada de aplicaciones informáticas", "activo"),
    ("214", "Utillaje", "activo"),
    ("2814", "Amortización acumulada de utillaje", "activo"),
    ("215", "Otras instalaciones", "activo"),
    ("2815", "Amortización acumulada de otras instalaciones", "activo"),
    ("4700", "HP deudora por IVA a devolver", "activo"),
    ("668", "Diferencias negativas de cambio", "gasto"),
    # P7: tipos de operación nuevos (préstamos, intereses, venta de equipos, fianzas, multas)
    ("170", "Deudas a largo plazo con entidades de crédito", "pasivo"),
    ("520", "Deudas a corto plazo con entidades de crédito", "pasivo"),
    ("662", "Intereses de deudas", "gasto"),
    ("769", "Otros ingresos financieros", "ingreso"),
    ("671", "Pérdidas procedentes del inmovilizado material", "gasto"),
    ("771", "Beneficios procedentes del inmovilizado material", "ingreso"),
    ("260", "Fianzas constituidas a largo plazo", "activo"),
    ("565", "Fianzas constituidas a corto plazo", "activo"),
    ("180", "Fianzas recibidas a largo plazo", "pasivo"),
    ("560", "Fianzas recibidas a corto plazo", "pasivo"),
    ("768", "Diferencias positivas de cambio", "ingreso"),
]

def sembrar(con) -> None:
    con.executemany("INSERT OR IGNORE INTO cuentas (codigo, nombre, tipo) VALUES (?, ?, ?)", CUENTAS_NUEVAS)
    con.executemany(
        "INSERT OR IGNORE INTO bolsas (codigo, nombre, clase, cuentas, orden) VALUES (?, ?, ?, ?, ?)",
        [(c, n, k, cu, (i + 1) * 10) for i, (c, n, k, cu) in enumerate(BOLSAS_INICIALES)])


def bolsas(con, clase: str | None = None, *, todas: bool = False):
    sql, params = "SELECT * FROM bolsas WHERE 1 = 1", []
    if not todas:
        sql += " AND activa = 1"
    if clase:
        sql += " AND clase = ?"
        params.append(clase)
    return con.execute(sql + " ORDER BY orden, nombre", params).fetchall()


def _bolsa(con, codigo: str):
    b = con.execute("SELECT * FROM bolsas WHERE codigo = ?", (codigo,)).fetchone()
    if b is None:
        raise DatoInvalido("Esa bolsa no existe.")
    return b


def _cuenta_de(bolsa) -> str:
    """Cuenta en la que se apunta una bolsa (su primer prefijo)."""
    return bolsa["cuentas"].split("|")[0]


def cuenta_resultado(socio) -> str:
    """Cuenta de retribución y resultado de un socio (557x): sueldos, pagos a cuenta y su parte del
    beneficio. La 551x es su cuenta corriente: lo que adelanta o cobra por CEREN, préstamos..."""
    partes = socio["cuentas"].split("|")
    return partes[1] if len(partes) > 1 else partes[0]


def _cuenta_resultado_nueva(con, nombre: str) -> str:
    return _nueva_subcuenta(con, "557", f"Retribución y resultado de {nombre}", "pasivo")


def _cuenta_aportaciones_nueva(con, nombre: str) -> str:
    return _nueva_subcuenta(con, "118", f"Aportaciones de {nombre}", "patrimonio")


def cuentas_aportaciones_socios(con) -> None:
    """Socios sin cuenta de aportaciones (lo que pagan de su bolsillo y CEREN no les devuelve): se les crea."""
    for s in bolsas(con, "socio", todas=True):
        if not s["cuenta_aportaciones"]:
            con.execute("UPDATE bolsas SET cuenta_aportaciones = ? WHERE codigo = ?",
                        (_cuenta_aportaciones_nueva(con, s["nombre"]), s["codigo"]))


def separar_cuentas_socios(con) -> None:
    """Socios dados de alta con una sola cuenta: se les añade la de retribución y resultado."""
    for s in bolsas(con, "socio", todas=True):
        if "|" not in s["cuentas"]:
            con.execute("UPDATE bolsas SET cuentas = ? WHERE codigo = ?",
                        (f"{s['cuentas']}|{_cuenta_resultado_nueva(con, s['nombre'])}", s["codigo"]))


def bolsa_de_cuenta(cuenta: str, lista) -> dict | None:
    mejor, largo = None, -1
    for b in lista:
        for p in b["cuentas"].split("|"):
            if cuenta.startswith(p) and len(p) > largo:
                mejor, largo = b, len(p)
    return mejor


def _nueva_subcuenta(con, raiz: str, nombre: str, tipo: str) -> str:
    usadas = {f[0] for f in con.execute("SELECT codigo FROM cuentas WHERE codigo LIKE ?", (raiz + "_",))}
    for n in range(1, 10):
        if f"{raiz}{n}" not in usadas:
            codigo = f"{raiz}{n}"
            con.execute("INSERT INTO cuentas (codigo, nombre, tipo) VALUES (?, ?, ?)", (codigo, nombre, tipo))
            return codigo
    raise DatoInvalido("No caben más cuentas de ese tipo (máximo 9).")


def _codigo_bolsa(nombre: str, prefijo: str) -> str:
    import unicodedata

    t = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode().lower()
    return prefijo + re.sub(r"[^a-z0-9]+", "_", t).strip("_")


def nuevo_banco(con, nombre: str) -> str:
    """Añade un banco (o tarjeta, o caja) como bolsa con su propia subcuenta 572x."""
    nombre = (nombre or "").strip()
    if not nombre:
        raise DatoInvalido("Escribe el nombre del banco.")
    codigo = _codigo_bolsa(nombre, "banco_")
    if con.execute("SELECT 1 FROM bolsas WHERE codigo = ?", (codigo,)).fetchone():
        raise DatoInvalido(f"Ya existe el banco {nombre}.")
    with transaccion(con):
        cuenta = _nueva_subcuenta(con, "572", f"Banco {nombre}", "activo")
        con.execute("INSERT INTO bolsas (codigo, nombre, clase, cuentas, orden) VALUES (?, ?, 'banco', ?, 5)",
                    (codigo, nombre, cuenta))
    return codigo


def _participacion(texto) -> str | None:
    t = (str(texto) if texto is not None else "").strip().replace("%", "").replace(",", ".")
    if not t:
        return None
    try:
        v = D(t)
    except Exception as exc:
        raise DatoInvalido(f"Participación: «{texto}» no es un porcentaje.") from exc
    if not 0 < v <= 100:
        raise DatoInvalido("La participación debe estar entre 0 y 100 %.")
    return format(v.normalize(), "f")


def participaciones(con) -> dict:
    """Suma de las participaciones de los socios activos y aviso si no llega o pasa del 100 %."""
    socios = bolsas(con, "socio")
    suma = sum((D(s["participacion"]) for s in socios if s["participacion"]), D(0))
    faltan = [s["nombre"] for s in socios if not s["participacion"]]
    aviso = None
    if faltan:
        aviso = "Falta la participación de " + ", ".join(faltan) + "."
    elif socios and suma != 100:
        aviso = f"Las participaciones suman {_p(suma / 100)} %, no el 100 %."
    return {"suma": suma, "aviso": aviso}


def nuevo_socio(con, nombre: str, participacion=None) -> str:
    nombre = (nombre or "").strip()
    if es_persona(con):
        raise DatoInvalido("La entidad de una persona física no tiene socios.")
    if not nombre:
        raise DatoInvalido("Escribe el nombre del socio.")
    participacion = _participacion(participacion)
    if participacion is None:
        raise DatoInvalido("Indica la participación del socio en la comunidad (por ejemplo, 50 %).")
    codigo = _codigo_bolsa(nombre, "socio_")
    if con.execute("SELECT 1 FROM bolsas WHERE codigo = ?", (codigo,)).fetchone():
        raise DatoInvalido(f"Ya existe el socio {nombre}.")
    with transaccion(con):
        cuenta = _nueva_subcuenta(con, "551", f"Cuenta corriente con {nombre}", "activo")
        cuenta = f"{cuenta}|{_cuenta_resultado_nueva(con, nombre)}"
        con.execute("INSERT INTO bolsas (codigo, nombre, clase, cuentas, orden, participacion, cuenta_aportaciones)"
                    " VALUES (?, ?, 'socio', ?, 50, ?, ?)",
                    (codigo, nombre, cuenta, participacion, _cuenta_aportaciones_nueva(con, nombre)))
    return codigo


def cambiar_bolsa(con, codigo: str, *, nombre: str | None = None, activa: bool | None = None,
                  participacion=None, nif: str | None = None, nombre_fiscal: str | None = None,
                  domicilio: str | None = None, cp: str | None = None) -> None:
    b = _bolsa(con, codigo)
    with transaccion(con):
        if b["clase"] == "socio" and domicilio is not None:
            con.execute("UPDATE bolsas SET domicilio = ? WHERE codigo = ?", (domicilio.strip() or None, codigo))
        if b["clase"] == "socio" and cp is not None:
            if cp.strip() and not re.fullmatch(r"\d{5}", cp.strip()):
                raise DatoInvalido(f"Código postal de {b['nombre']}: cinco cifras.")
            con.execute("UPDATE bolsas SET cp = ? WHERE codigo = ?", (cp.strip() or None, codigo))
        if b["clase"] == "socio" and nif is not None:
            from .. import nif as nifmod

            valor = None
            if nif.strip():
                try:
                    valor = nifmod.validar(nif).valor
                except nifmod.NifInvalido as exc:
                    raise DatoInvalido(f"NIF de {b['nombre']}: {exc}") from exc
            con.execute("UPDATE bolsas SET nif = ? WHERE codigo = ?", (valor, codigo))
        if b["clase"] == "socio" and nombre_fiscal is not None:
            con.execute("UPDATE bolsas SET nombre_fiscal = ? WHERE codigo = ?", (nombre_fiscal.strip() or None, codigo))
        if participacion is not None and b["clase"] == "socio":
            con.execute("UPDATE bolsas SET participacion = ? WHERE codigo = ?", (_participacion(participacion), codigo))
        if nombre is not None:
            if not nombre.strip():
                raise DatoInvalido("El nombre no puede quedar vacío.")
            con.execute("UPDATE bolsas SET nombre = ? WHERE codigo = ?", (nombre.strip(), codigo))
        if activa is not None:
            con.execute("UPDATE bolsas SET activa = ? WHERE codigo = ?", (int(activa), codigo))
