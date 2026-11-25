"""Reparto de una pareja o familia (P25): lo que pone cada miembro, lo que le toca y lo que va a su renta.

- **Lo común** (cuenta 550) son los gastos menos los ingresos del grupo. A cada miembro le toca su porcentaje (el de
  su bolsa) o, si el gasto es de un proyecto con su propio reparto, el de ese proyecto (`proyectos.porcentajes`).
- **Lo que ha puesto** cada miembro es lo que ha entrado en su cuenta corriente (551x): aportaciones al banco común y
  gastos pagados de su bolsillo, menos lo que se ha llevado.
- **Saldo:** lo puesto menos lo que le toca. Positivo, el grupo se lo debe; negativo, lo debe él. Se reparte al
  céntimo: el último miembro de cada reparto se lleva el redondeo, como en la comunidad (`ejercicios._reparto`).
- **Para la renta** (pregunta 6 de la ronda, a confirmar con la asesoría): los intereses y dividendos de las cuentas
  comunes (ingresos con el tratamiento «capital mobiliario») y las ganancias y pérdidas de lo vendido se reparten por
  el porcentaje de cada miembro y se le publican por el vínculo con su entidad (`imputaciones.publicar`), una vez al
  año. No hay ningún modelo: cada miembro lo lleva a su renta.
"""

from __future__ import annotations

import json
from decimal import ROUND_HALF_UP, Decimal

from . import operaciones as op
from .terceros import DatoInvalido

CUENTA_COMUN = "550"


def miembros(con, *, todos: bool = False) -> list:
    """Los miembros del grupo (bolsas de la clase «socio»), con porcentaje."""
    return [m for m in op.bolsas(con, "socio", todas=todos) if todos or m["participacion"]]


def _cuenta(miembro) -> str:
    return miembro["cuentas"].split("|")[0]


def repartir(total: int, porcentajes: dict[str, Decimal]) -> dict[str, int]:
    """`total` (céntimos) repartido por porcentajes (código → %), al céntimo: el último se lleva el redondeo."""
    codigos = list(porcentajes)
    salida, repartido = {}, 0
    for i, codigo in enumerate(codigos):
        if i == len(codigos) - 1:
            parte = total - repartido
        else:
            parte = int((Decimal(total) * porcentajes[codigo] / 100).quantize(Decimal(1), ROUND_HALF_UP))
        salida[codigo] = parte
        repartido += parte
    return salida


def porcentajes(con) -> dict[str, Decimal]:
    """El porcentaje de cada miembro (el de su bolsa)."""
    return {m["codigo"]: Decimal(m["participacion"]) for m in miembros(con)}


def comprobar(con) -> None:
    pct = porcentajes(con)
    if not pct:
        raise DatoInvalido("Da de alta a los miembros con su porcentaje (Configuración → Plan de cuentas).")
    if sum(pct.values()) != 100:
        raise DatoInvalido("Los porcentajes de los miembros deben sumar el 100 % (Configuración → Plan de cuentas).")


def _comun_por_reparto(con, desde: str, hasta: str) -> dict[str | None, int]:
    """Lo común (gastos menos ingresos, cuenta 550) del periodo, por proyecto con reparto propio (None: el resto)."""
    propios = _con_reparto_propio(con)
    salida: dict[str | None, int] = {}
    for f in con.execute(
            """SELECT ap.debe_cent - ap.haber_cent AS neto, o.datos FROM apuntes ap
               JOIN asientos a ON a.id = ap.asiento_id
               LEFT JOIN operaciones o ON o.asiento_id IN (a.id, a.anula_a)
               WHERE ap.cuenta = ? AND a.fecha BETWEEN ? AND ?""", (CUENTA_COMUN, desde, hasta)):
        proyecto = json.loads(f["datos"]).get("proyecto") if f["datos"] else None
        clave = proyecto if proyecto in propios else None
        salida[clave] = salida.get(clave, 0) + f["neto"]
    return salida


def _con_reparto_propio(con) -> set[str]:
    """Proyectos con su propio reparto entre los miembros."""
    from . import proyectos

    return proyectos.con_reparto_propio(con)


def _porcentajes_de(con, proyecto: str | None) -> dict[str, Decimal]:
    from . import proyectos

    return proyectos.porcentajes(con, proyecto)


def reparto(con, desde: str, hasta: str) -> dict:
    """Por miembro: lo puesto, lo que le toca de lo común y el saldo. {"miembros": [...], "comun", "avisos"}."""
    avisos = []
    pct = porcentajes(con)
    if not pct or sum(pct.values()) != 100:
        avisos.append("Los porcentajes de los miembros deben sumar el 100 % (Configuración → Plan de cuentas).")
    toca = dict.fromkeys(pct, 0)
    comun = _comun_por_reparto(con, desde, hasta)
    for proyecto, importe in comun.items():
        reparto_de = _porcentajes_de(con, proyecto) if proyecto else pct
        for codigo, parte in repartir(importe, reparto_de).items():
            toca[codigo] = toca.get(codigo, 0) + parte
    filas = []
    for m in miembros(con, todos=True):
        puesto = -op._movimiento(con, [_cuenta(m)], desde, hasta)
        if not puesto and m["codigo"] not in toca:
            continue
        le_toca = toca.get(m["codigo"], 0)
        filas.append({"miembro": m, "participacion": m["participacion"], "puesto": puesto, "toca": le_toca,
                      "saldo": puesto - le_toca})
    return {"miembros": filas, "comun": sum(comun.values()), "avisos": avisos}


# --- Para la renta de cada miembro ---------------------------------------------------------------------------------

def para_la_renta(con, ejercicio: int) -> dict:
    """Lo del grupo que va a la renta de sus miembros en el año: íntegro y retenciones de intereses y dividendos, y
    ganancias y pérdidas de lo vendido (inversiones). Importes en céntimos."""
    integro = retenciones = 0
    for f in con.execute("SELECT datos FROM operaciones WHERE tipo = 'ingreso_personal' AND estado = 'activa'"
                         " AND substr(fecha, 1, 4) = ?", (str(int(ejercicio)),)):
        d = json.loads(f["datos"])
        if (d.get("tratamiento") or "") == "capital_mobiliario":
            integro += int(d.get("integro_cent") or 0)
            retenciones += int(d.get("retencion_cent") or 0)
    from . import inversiones

    ventas = inversiones.ganancias_del_anio(con, ejercicio)
    return {"integro": integro, "retenciones": retenciones, "ganancias": ventas["ganancias"],
            "perdidas": ventas["perdidas"]}


def datos_imputacion(con, socio: str, ejercicio: int, periodo: str) -> dict:
    """Lo que el grupo atribuye a un miembro para su renta en un año (solo el año completo)."""
    from . import grupo

    if periodo != "0A":
        raise DatoInvalido("Una pareja o familia publica lo de cada miembro una vez, con el año completo.",
                           campo="periodo")
    comprobar(con)
    ejercicio = int(ejercicio)
    bolsa = op._bolsa(con, socio)
    pct = porcentajes(con)
    if socio not in pct:
        raise DatoInvalido(f"{bolsa['nombre']} no tiene porcentaje en el grupo.", campo="socio")
    total = para_la_renta(con, ejercicio)
    suyo = {clave: repartir(importe, pct)[socio] for clave, importe in total.items()}
    nombre = con.execute("SELECT valor FROM metadatos WHERE clave = 'nombre'").fetchone()
    return {
        "clase": "imputacion", "version": 1, "tipo": "capital_mobiliario",
        "comunidad": {"nif": grupo.identificador(con) or "", "nombre": nombre[0] if nombre else ""},
        "socio": {"nif": (bolsa["nif"] or "").upper(), "nombre": bolsa["nombre_fiscal"] or bolsa["nombre"]},
        "ejercicio": ejercicio, "periodo": periodo, "desde": f"{ejercicio}-01-01", "hasta": f"{ejercicio}-12-31",
        "participacion": str(pct[socio]), **suyo, "ejercicio_cerrado": False,
    }
