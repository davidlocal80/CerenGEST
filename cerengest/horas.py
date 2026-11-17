"""Equipo y partes de horas (sustituye a las hojas EQUIPO, PARTES HORAS y RESUMEN HORAS).

- Cada parte: día, persona, expediente o actividad (GESTION, COMERCIAL, FORMACION),
  tipo de trabajo y horas. En un expediente el tipo es TÉCNICO, IMPREVISTO o VIAJE;
  en una actividad es siempre GESTIÓN.
- Por expediente: horas reales frente a las del presupuesto aceptado.
- Calibración: en los expedientes terminados, cuánto se desvían de media las horas
  reales de las presupuestadas en cada tipo de encargo, para afinar las plantillas.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from .bd import ahora, nuevo_id, transaccion
from .expedientes import leer_numero
from .terceros import DatoInvalido

TIPOS_EXPEDIENTE = ("TECNICO", "IMPREVISTO", "VIAJE")
ETIQUETAS_TIPO = {"TECNICO": "Técnico", "IMPREVISTO": "Imprevisto", "VIAJE": "Viaje", "GESTION": "Gestión"}


def _numero(texto, campo: str) -> float:
    try:
        return float(leer_numero(str(texto)))
    except Exception as exc:
        raise DatoInvalido(f"{campo}: «{texto}» no es un número.") from exc


def _centimos(texto, campo: str) -> int:
    """Importe en euros escrito por el usuario → céntimos, redondeando al céntimo hacia arriba en el medio."""
    try:
        valor = leer_numero(str(texto))
    except Exception as exc:
        raise DatoInvalido(f"{campo}: «{texto}» no es un número.") from exc
    return int((valor * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


# --- Equipo ---------------------------------------------------------------------------

def crear_persona(con, nombre: str, rol: str | None = None, horas_semana=40, coste_hora=None,
                  usuario_id: str | None = None) -> str:
    if not (nombre or "").strip():
        raise DatoInvalido("El nombre es obligatorio.")
    coste = None
    if coste_hora not in (None, ""):
        coste = _centimos(coste_hora, "Coste por hora")
    id_p = nuevo_id()
    with transaccion(con):
        con.execute(
            "INSERT INTO personas_equipo (id, nombre, rol, horas_semana, coste_hora_cent, usuario_id, creado)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (id_p, nombre.strip(), rol or None, _numero(horas_semana or 40, "Horas por semana"), coste,
             usuario_id, ahora()))
    return id_p


def modificar_persona(con, id_persona: str, *, rol=None, horas_semana=None, coste_hora=None, activo=None) -> None:
    cambios = {}
    if rol is not None:
        cambios["rol"] = rol or None
    if horas_semana not in (None, ""):
        cambios["horas_semana"] = _numero(horas_semana, "Horas por semana")
    if coste_hora is not None:
        cambios["coste_hora_cent"] = _centimos(coste_hora, "Coste por hora") if coste_hora != "" else None
    if activo is not None:
        cambios["activo"] = 1 if activo else 0
    if not cambios:
        return
    with transaccion(con):
        con.execute(f"UPDATE personas_equipo SET {', '.join(f'{c} = ?' for c in cambios)} WHERE id = ?",
                    [*cambios.values(), id_persona])


def equipo(con, solo_activos: bool = True):
    sql = "SELECT * FROM personas_equipo" + (" WHERE activo = 1" if solo_activos else "")
    return con.execute(sql + " ORDER BY nombre COLLATE NOCASE").fetchall()


# --- Partes ---------------------------------------------------------------------------

def registrar(con, fecha: str, persona_id: str, horas, *, expediente_id: str | None = None,
              actividad: str | None = None, tipo: str = "TECNICO", nota: str | None = None) -> str:
    try:
        dia = date.fromisoformat(fecha)
    except (TypeError, ValueError) as exc:
        raise DatoInvalido("La fecha debe ser AAAA-MM-DD.") from exc
    if dia > date.today():
        raise DatoInvalido("No se pueden apuntar horas de días futuros.")
    h = _numero(horas, "Horas")
    if not 0 < h <= 24:
        raise DatoInvalido("Las horas deben estar entre 0 y 24.")
    if bool(expediente_id) == bool(actividad):
        raise DatoInvalido("Elige un expediente o una actividad (gestión, comercial, formación), no ambos.")
    if expediente_id:
        if tipo not in TIPOS_EXPEDIENTE:
            raise DatoInvalido("En un expediente el trabajo es técnico, imprevisto o viaje.")
        if not con.execute("SELECT 1 FROM expedientes WHERE id = ?", (expediente_id,)).fetchone():
            raise DatoInvalido("No existe ese expediente.")
    else:
        tipo = "GESTION"
        if not con.execute("SELECT 1 FROM actividades WHERE codigo = ? AND activo = 1", (actividad,)).fetchone():
            raise DatoInvalido("Actividad desconocida.")
    if not con.execute("SELECT 1 FROM personas_equipo WHERE id = ?", (persona_id,)).fetchone():
        raise DatoInvalido("Persona desconocida.")
    ya = con.execute("SELECT COALESCE(SUM(horas), 0) FROM partes_horas WHERE persona_id = ? AND fecha = ?",
                     (persona_id, fecha)).fetchone()[0]
    if ya + h > 24:
        raise DatoInvalido(f"Ese día ya tiene {ya:g} h apuntadas: no puede pasar de 24.")
    id_parte = nuevo_id()
    with transaccion(con):
        con.execute(
            "INSERT INTO partes_horas (id, fecha, persona_id, expediente_id, actividad, tipo, horas, nota, creado)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (id_parte, fecha, persona_id, expediente_id or None, actividad or None, tipo, h, nota or None, ahora()))
    return id_parte


def borrar(con, id_parte: str) -> None:
    with transaccion(con):
        con.execute("DELETE FROM partes_horas WHERE id = ?", (id_parte,))


def partes(con, *, persona_id: str | None = None, mes: str | None = None, expediente_id: str | None = None,
           limite: int = 200):
    sql = """SELECT ph.*, pe.nombre AS persona, e.codigo, e.titulo
             FROM partes_horas ph JOIN personas_equipo pe ON pe.id = ph.persona_id
             LEFT JOIN expedientes e ON e.id = ph.expediente_id WHERE 1 = 1"""
    params: list = []
    if persona_id:
        sql += " AND ph.persona_id = ?"
        params.append(persona_id)
    if mes:
        sql += " AND substr(ph.fecha, 1, 7) = ?"
        params.append(mes)
    if expediente_id:
        sql += " AND ph.expediente_id = ?"
        params.append(expediente_id)
    return con.execute(sql + " ORDER BY ph.fecha DESC, ph.creado DESC LIMIT ?", [*params, limite]).fetchall()


# --- Comparativas -----------------------------------------------------------------------

def _aceptado(con, id_expediente: str):
    return con.execute("SELECT * FROM presupuestos WHERE expediente_id = ? AND estado = 'aceptado'"
                       " ORDER BY version DESC LIMIT 1", (id_expediente,)).fetchone()


def _presupuestadas(con, id_expediente: str) -> dict[str, float] | None:
    p = _aceptado(con, id_expediente)
    if not p:
        return None
    r = json.loads(p["resultado"])
    return {"TECNICO": float(r["horas_tecnicas"]), "IMPREVISTO": float(r["horas_imprevistos"]),
            "VIAJE": float(r["horas_viaje"])}


def _rentables(con, id_expediente: str) -> dict[str, float | None]:
    """Horas que se pueden dedicar para que el encargo aceptado salga rentable,
    con el coste hora actual del despacho."""
    from decimal import Decimal

    from . import calculadora as calc

    p = _aceptado(con, id_expediente)
    if not p:
        return {"horas_equilibrio": None, "horas_con_beneficio": None}
    r, entrada = json.loads(p["resultado"]), json.loads(p["entrada"])
    disponible = (Decimal(r["base"]) - Decimal(r["kilometraje"]) - Decimal(r["rc"])
                  - Decimal(entrada.get("externalizado", "0")))
    cfg = calc.cargar_config(con, date.today().year)
    return {k: (float(v) if v is not None else None) for k, v in calc.horas_rentables(cfg, disponible).items()}


def de_expediente(con, id_expediente: str) -> dict:
    """Horas reales por tipo frente a las del presupuesto aceptado, y su coste."""
    reales = {t: 0.0 for t in TIPOS_EXPEDIENTE}
    coste_cent = 0
    for f in con.execute(
        """SELECT ph.tipo, SUM(ph.horas) AS h, SUM(ph.horas * COALESCE(pe.coste_hora_cent, 0)) AS c
           FROM partes_horas ph JOIN personas_equipo pe ON pe.id = ph.persona_id
           WHERE ph.expediente_id = ? GROUP BY ph.tipo""", (id_expediente,)):
        reales[f["tipo"]] = f["h"]
        coste_cent += int(Decimal(str(f["c"])).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    presup = _presupuestadas(con, id_expediente)
    total_real = sum(reales.values())
    total_presup = sum(presup.values()) if presup else None
    return {
        "reales": reales, "presupuestadas": presup, "total_real": total_real, "total_presupuestado": total_presup,
        "consumido": (total_real / total_presup) if total_presup else None, "coste_cent": coste_cent,
        **_rentables(con, id_expediente),
    }


def calibracion(con) -> list[dict]:
    """Por tipo de encargo, en expedientes terminados o archivados con presupuesto aceptado."""
    por_tipo: dict[str, dict] = {}
    filas = con.execute(
        """SELECT e.id, json_extract(p.entrada, '$.tipo') AS tipo, p.horas_total
           FROM expedientes e JOIN presupuestos p ON p.expediente_id = e.id AND p.estado = 'aceptado'
           WHERE e.estado IN ('terminado', 'archivado')""").fetchall()
    for f in filas:
        real = con.execute("SELECT COALESCE(SUM(horas), 0) FROM partes_horas WHERE expediente_id = ?",
                           (f["id"],)).fetchone()[0]
        d = por_tipo.setdefault(f["tipo"], {"tipo": f["tipo"], "expedientes": 0, "presupuestadas": 0.0, "reales": 0.0})
        d["expedientes"] += 1
        d["presupuestadas"] += f["horas_total"]
        d["reales"] += real
    resultado = []
    for d in sorted(por_tipo.values(), key=lambda x: x["tipo"]):
        factor = d["reales"] / d["presupuestadas"] if d["presupuestadas"] else None
        if factor is None or d["reales"] == 0:
            consejo = "Faltan partes de horas en estos expedientes."
        elif factor > 1.1:
            consejo = f"Se tarda un {round((factor - 1) * 100)} % más de lo presupuestado: sube las horas de la plantilla."
        elif factor < 0.9:
            consejo = f"Se tarda un {round((1 - factor) * 100)} % menos: la plantilla está holgada."
        else:
            consejo = "La plantilla está bien ajustada."
        resultado.append({**d, "factor": factor, "consejo": consejo})
    return resultado


def resumen_mensual(con, anio: int) -> list[dict]:
    """Por persona y mes: horas en encargos y en gestión, y % de producción del año."""
    personas = {p["id"]: p["nombre"] for p in equipo(con, solo_activos=False)}
    datos: dict[str, dict] = {}
    for f in con.execute(
        """SELECT persona_id, CAST(substr(fecha, 6, 2) AS INTEGER) AS mes,
                  SUM(CASE WHEN expediente_id IS NOT NULL THEN horas ELSE 0 END) AS encargos,
                  SUM(CASE WHEN expediente_id IS NULL THEN horas ELSE 0 END) AS gestion
           FROM partes_horas WHERE substr(fecha, 1, 4) = ? GROUP BY persona_id, mes""", (str(anio),)):
        d = datos.setdefault(f["persona_id"], {"persona": personas.get(f["persona_id"], "?"),
                                                "encargos": [0.0] * 12, "gestion": [0.0] * 12})
        d["encargos"][f["mes"] - 1] = f["encargos"]
        d["gestion"][f["mes"] - 1] = f["gestion"]
    for d in datos.values():
        enc, ges = sum(d["encargos"]), sum(d["gestion"])
        d["total_encargos"], d["total_gestion"] = enc, ges
        d["pct_produccion"] = enc / (enc + ges) if enc + ges else None
    return sorted(datos.values(), key=lambda d: d["persona"])
