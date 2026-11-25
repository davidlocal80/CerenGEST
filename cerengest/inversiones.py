"""Inversiones (P25): un depósito, un fondo, unas acciones, un plan de pensiones… de una persona o de una pareja o
familia. CerenGEST las apunta; no recomienda nada (regla 4 de la fase).

- **Lo que se mete y lo que se saca** pasa por el banco, como cualquier movimiento: «Meto dinero en una inversión»
  (`inversion_aporta`) y «Saco dinero de una inversión» (`inversion_retira`). Lo invertido está en la cuenta 250
  («Inversiones financieras»; bolsa «Inversiones»); cada operación lleva su inversión en sus datos.
- **Al sacar dinero, la ganancia o la pérdida la escribe la persona** con el dato del banco (ronda de definición,
  pregunta 4): el programa no hace el cálculo de lo vendido (qué participaciones salen primero, lo que costaron…).
  Lo que sale de lo invertido es lo que entra más la retención menos la ganancia; la diferencia con lo que entra va a
  lo personal (550), como cualquier ingreso o gasto de casa.
- **Rendimientos** (dividendos, intereses): son ingresos de casa con el tratamiento «capital mobiliario», que pueden
  llevar la inversión de la que salen.
- **El valor** a una fecha se anota a mano: no mueve la contabilidad.
- **Para la renta:** las ganancias y pérdidas de lo sacado en el año (en una pareja o familia se reparten a cada
  miembro con sus intereses y dividendos) y lo aportado en el año a planes de pensiones, con su aviso.
"""

from __future__ import annotations

import json

from . import operaciones as op
from .bd import ahora, nuevo_id, transaccion
from .terceros import DatoInvalido

CUENTA = "250"
BOLSA = "inversiones"
CLASES = {"deposito": "Depósito o cuenta remunerada", "fondo": "Fondo de inversión", "acciones": "Acciones",
          "plan_pensiones": "Plan de pensiones", "otra": "Otra"}
ESTADOS = {"abierta": "Abierta", "cerrada": "Cerrada"}


def existe_en(con) -> bool:
    return op.es_persona(con) or op.es_grupo(con)


def preparar(con) -> None:
    """La cuenta y la bolsa de las inversiones (entidad de una persona o de una pareja o familia). Se puede repetir."""
    with transaccion(con):
        con.execute("INSERT OR IGNORE INTO cuentas (codigo, nombre, tipo) VALUES (?, 'Inversiones financieras', "
                    "'activo')", (CUENTA,))
        con.execute("INSERT OR IGNORE INTO bolsas (codigo, nombre, clase, cuentas, orden) VALUES (?, 'Inversiones',"
                    " 'otros', ?, 57)", (BOLSA, CUENTA))


# --- Inversiones -----------------------------------------------------------------------------------------------------

def crear(con, nombre: str, clase: str, entidad: str | None = None, proyecto: str | None = None,
          notas: str | None = None) -> str:
    if not existe_en(con):
        raise DatoInvalido("Las inversiones son de la entidad de una persona o de una pareja o familia.")
    nombre = (nombre or "").strip()
    if not nombre:
        raise DatoInvalido("Escribe el nombre de la inversión.", campo="nombre")
    if clase not in CLASES:
        raise DatoInvalido("Elige qué clase de inversión es.", campo="clase")
    proyecto = (proyecto or "").strip() or None
    if proyecto and not con.execute("SELECT 1 FROM proyectos WHERE id = ?", (proyecto,)).fetchone():
        raise DatoInvalido("Ese proyecto no existe.", campo="proyecto")
    preparar(con)
    id_i = nuevo_id()
    with transaccion(con):
        if con.execute("SELECT 1 FROM inversiones WHERE lower(nombre) = lower(?)", (nombre,)).fetchone():
            raise DatoInvalido(f"Ya hay una inversión «{nombre}».", campo="nombre")
        con.execute("INSERT INTO inversiones (id, nombre, clase, entidad, proyecto_id, notas, creado)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (id_i, nombre, clase, (entidad or "").strip() or None, proyecto, (notas or "").strip() or None,
                     ahora()))
    return id_i


def obtener(con, id_i: str):
    i = con.execute("SELECT * FROM inversiones WHERE id = ?", (id_i,)).fetchone()
    if i is None:
        raise DatoInvalido("Esa inversión no existe.", campo="inversion")
    return i


def cerrar(con, id_i: str, cerrada: bool = True) -> None:
    obtener(con, id_i)
    with transaccion(con):
        con.execute("UPDATE inversiones SET estado = ? WHERE id = ?", ("cerrada" if cerrada else "abierta", id_i))


def abiertas(con) -> list:
    if not existe_en(con):
        return []
    return con.execute("SELECT id, nombre FROM inversiones WHERE estado = 'abierta' ORDER BY nombre").fetchall()


def leer(con, valor: str | None, *, obligatoria: bool) -> str | None:
    """La inversión elegida en un formulario (abierta), o None si no es obligatoria y no se ha elegido."""
    valor = (valor or "").strip()
    if not valor:
        if obligatoria:
            raise DatoInvalido("Elige la inversión (se crean en Economía → Inversiones).", campo="inversion")
        return None
    i = obtener(con, valor)
    if i["estado"] != "abierta":
        raise DatoInvalido(f"La inversión «{i['nombre']}» está cerrada.", campo="inversion")
    return valor


def anotar_valor(con, id_i: str, fecha: str, valor: str, nota: str | None = None) -> str:
    from . import contabilidad as cont
    from . import fechas

    obtener(con, id_i)
    fecha = fechas.leer(fecha, "fecha", hoy_si_falta=True)
    valor_cent = cont.a_centimos(valor) if (valor or "").strip() else -1
    if valor_cent < 0:
        raise DatoInvalido("Escribe lo que vale (en euros).", campo="valor")
    id_v = nuevo_id()
    with transaccion(con):
        con.execute("INSERT INTO inversion_valores (id, inversion_id, fecha, valor_cent, nota, creado)"
                    " VALUES (?, ?, ?, ?, ?, ?)", (id_v, id_i, fecha, valor_cent, (nota or "").strip() or None, ahora()))
    return id_v


def valores(con, id_i: str) -> list:
    return con.execute("SELECT * FROM inversion_valores WHERE inversion_id = ? ORDER BY fecha DESC, creado DESC",
                       (id_i,)).fetchall()


# --- Lo que ha pasado en cada una ------------------------------------------------------------------------------------

def movimientos(con, id_i: str) -> list[dict]:
    """Aportaciones, retiradas y rendimientos vigentes de una inversión, lo más reciente primero."""
    salida = []
    for o in con.execute("""SELECT * FROM operaciones WHERE estado = 'activa'
                            AND tipo IN ('inversion_aporta', 'inversion_retira', 'ingreso_personal')
                            AND json_extract(datos, '$.inversion') = ? ORDER BY fecha DESC, creado DESC""", (id_i,)):
        d = json.loads(o["datos"])
        salida.append({"id": o["id"], "fecha": o["fecha"], "tipo": o["tipo"], "concepto": o["concepto"],
                       "importe": o["importe_cent"], "invertido": int(d.get("invertido_cent") or 0),
                       "ganancia": int(d.get("ganancia_cent") or 0), "retencion": int(d.get("retencion_cent") or 0),
                       "integro": int(d.get("integro_cent") or 0)})
    return salida


def resumen(con, id_i: str) -> dict:
    """Lo aportado, lo retirado, lo que queda invertido (al coste), el último valor anotado, la ganancia o pérdida de
    lo sacado y los rendimientos cobrados (íntegros)."""
    i = obtener(con, id_i)
    movs = movimientos(con, id_i)
    aportado = sum(m["importe"] for m in movs if m["tipo"] == "inversion_aporta")
    retirado = sum(m["importe"] for m in movs if m["tipo"] == "inversion_retira")
    sale_de_lo_invertido = sum(m["invertido"] for m in movs if m["tipo"] == "inversion_retira")
    ultimo = con.execute("SELECT * FROM inversion_valores WHERE inversion_id = ? ORDER BY fecha DESC, creado DESC"
                         " LIMIT 1", (id_i,)).fetchone()
    return {"inversion": i, "movimientos": movs, "aportado": aportado, "retirado": retirado,
            "invertido": aportado - sale_de_lo_invertido,
            "ganancias": sum(m["ganancia"] for m in movs if m["tipo"] == "inversion_retira"),
            "rendimientos": sum(m["integro"] for m in movs if m["tipo"] == "ingreso_personal"),
            "valor": ultimo["valor_cent"] if ultimo else None, "valor_fecha": ultimo["fecha"] if ultimo else None}


def lista(con, *, todas: bool = False) -> list[dict]:
    if not existe_en(con):
        return []
    sql = "SELECT id FROM inversiones" + ("" if todas else " WHERE estado = 'abierta'")
    return [resumen(con, f[0]) for f in con.execute(sql + " ORDER BY nombre")]


def ganancias_del_anio(con, ejercicio: int) -> dict:
    """Ganancias y pérdidas (en positivo) de lo sacado de las inversiones en el año, y lo aportado a planes de
    pensiones. Importes en céntimos."""
    ganancias = perdidas = 0
    if not existe_en(con):
        return {"ganancias": 0, "perdidas": 0, "planes_pensiones": 0, "detalle": []}
    detalle = []
    for o in con.execute("""SELECT o.*, i.nombre FROM operaciones o JOIN inversiones i
                            ON i.id = json_extract(o.datos, '$.inversion')
                            WHERE o.tipo = 'inversion_retira' AND o.estado = 'activa' AND substr(o.fecha, 1, 4) = ?
                            ORDER BY o.fecha""", (str(int(ejercicio)),)):
        g = int(json.loads(o["datos"]).get("ganancia_cent") or 0)
        ganancias += max(g, 0)
        perdidas += max(-g, 0)
        detalle.append({"fecha": o["fecha"], "inversion": o["nombre"], "importe": o["importe_cent"], "ganancia": g})
    planes = con.execute("""SELECT COALESCE(SUM(o.importe_cent), 0) FROM operaciones o JOIN inversiones i
                            ON i.id = json_extract(o.datos, '$.inversion')
                            WHERE o.tipo = 'inversion_aporta' AND o.estado = 'activa' AND i.clase = 'plan_pensiones'
                            AND substr(o.fecha, 1, 4) = ?""", (str(int(ejercicio)),)).fetchone()[0]
    return {"ganancias": ganancias, "perdidas": perdidas, "planes_pensiones": planes, "detalle": detalle}
