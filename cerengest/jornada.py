"""Registro de jornada (P13): obligatorio para los empleados, no para los socios.

Va con las horas (módulo y compartimento «horas»), no con el personal: cada empleado ficha desde su equipo igual que
apunta sus horas a los expedientes, sin la clave de personal. Quién ficha y hasta cuándo se marca en la persona del
estudio (`personas_equipo.ficha_jornada` y `ficha_hasta`), sin ningún dato sensible; lo pone el socio desde la ficha
de personal.

Cada fichaje es una fila que no se modifica ni se borra (lo impiden disparadores de la base; hay que conservarlo
cuatro años). Salir, corregir o añadir un día olvidado crea una fila nueva que sustituye a la anterior
(`sustituye_a`): así queda el rastro. Lo vigente es lo que nadie sustituye.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from .bd import ahora, nuevo_id, transaccion, usuario_actual
from .terceros import DatoInvalido


def _persona(con, persona_id: str):
    p = con.execute("SELECT * FROM personas_equipo WHERE id = ?", (persona_id or "",)).fetchone()
    if p is None:
        raise DatoInvalido("Esa persona del estudio no existe.")
    return p


def marcar(con, persona_id: str, ficha: bool, hasta: str | None = None) -> None:
    """Si la persona ficha la jornada y hasta cuándo (su baja). Lo llama la ficha de personal."""
    _persona(con, persona_id)
    with transaccion(con):
        con.execute("UPDATE personas_equipo SET ficha_jornada = ?, ficha_hasta = ? WHERE id = ?",
                    (int(bool(ficha)), hasta or None, persona_id))


def que_fichan(con) -> list:
    return con.execute("SELECT * FROM personas_equipo WHERE ficha_jornada = 1 OR id IN (SELECT persona_id FROM jornadas)"
                       " ORDER BY nombre COLLATE NOCASE").fetchall()


def persona_que_ficha(con, usuario: str | None, hoy: date | None = None):
    """La persona del estudio del usuario que está dentro si tiene que fichar hoy (nunca un socio), o None."""
    if not usuario:
        return None
    from . import usuarios as us

    if us.es_socio(con, usuario):
        return None
    hoy = (hoy or date.today()).isoformat()
    return con.execute("""SELECT * FROM personas_equipo WHERE usuario_id = ? AND ficha_jornada = 1 AND activo = 1
                          AND (ficha_hasta IS NULL OR ficha_hasta >= ?)""", (usuario, hoy)).fetchone()


def _hora(texto, campo: str, obligatoria: bool = True) -> str | None:
    t = (texto or "").strip()
    if not t:
        if obligatoria:
            raise DatoInvalido("Escribe la hora.", campo=campo)
        return None
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t):
        raise DatoInvalido("Hora no válida (HH:MM).", campo=campo)
    return t


def vigentes(con, persona_id: str | None = None, desde: str | None = None, hasta: str | None = None) -> list:
    """Fichajes vigentes (los que ninguna corrección sustituye)."""
    sql = """SELECT j.*, p.nombre FROM jornadas j JOIN personas_equipo p ON p.id = j.persona_id
             WHERE NOT EXISTS (SELECT 1 FROM jornadas x WHERE x.sustituye_a = j.id)"""
    params: list = []
    for cond, valor in (("j.persona_id = ?", persona_id), ("j.fecha >= ?", desde), ("j.fecha <= ?", hasta)):
        if valor:
            sql += " AND " + cond
            params.append(valor)
    return con.execute(sql + " ORDER BY j.fecha, j.entrada", params).fetchall()


def abierta(con, persona_id: str, dia: str):
    return next((j for j in vigentes(con, persona_id, dia, dia) if not j["salida"]), None)


def _insertar(con, persona_id, fecha, entrada, salida, pausa, nota, sustituye_a=None, motivo=None) -> str:
    id_j = nuevo_id()
    with transaccion(con):
        con.execute("INSERT INTO jornadas (id, persona_id, fecha, entrada, salida, pausa_min, nota, sustituye_a, motivo,"
                    " usuario_id, creado) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (id_j, persona_id, fecha, entrada, salida, pausa, nota, sustituye_a, motivo, usuario_actual.get(),
                     ahora()))
    return id_j


def fichar(con, persona_id: str, momento: datetime | None = None) -> tuple[str, str]:
    """«Entrar» o «Salir» según haya o no una entrada abierta hoy. Devuelve (qué, id de la fila)."""
    momento = momento or datetime.now()
    _persona(con, persona_id)
    hoy, hora = momento.date().isoformat(), momento.strftime("%H:%M")
    j = abierta(con, persona_id, hoy)
    if j is None:
        return "entrada", _insertar(con, persona_id, hoy, hora, None, 0, None)
    if hora < j["entrada"]:
        raise DatoInvalido("La salida no puede ser anterior a la entrada.")
    return "salida", _insertar(con, persona_id, hoy, j["entrada"], hora, j["pausa_min"], j["nota"], j["id"], "salida")


def corregir(con, id_j: str, entrada: str, salida: str | None, pausa_min, motivo: str) -> str:
    """Corrige un fichaje: fila nueva que sustituye a la anterior, con el motivo (la anterior queda en el historial)."""
    j = con.execute("SELECT * FROM jornadas WHERE id = ?", (id_j,)).fetchone()
    if j is None:
        raise DatoInvalido("Ese fichaje no existe.")
    if con.execute("SELECT 1 FROM jornadas WHERE sustituye_a = ?", (id_j,)).fetchone():
        raise DatoInvalido("Ese fichaje ya está corregido: corrige el vigente.")
    motivo = (motivo or "").strip()
    if not motivo:
        raise DatoInvalido("Escribe por qué se corrige.", campo="motivo")
    e, s = _hora(entrada, "entrada"), _hora(salida, "salida", False)
    if s and s < e:
        raise DatoInvalido("La salida no puede ser anterior a la entrada.", campo="salida")
    pausa = str(pausa_min or "0").strip()
    if not pausa.isdigit():
        raise DatoInvalido("La pausa va en minutos.", campo="pausa_min")
    return _insertar(con, j["persona_id"], j["fecha"], e, s, int(pausa), j["nota"], id_j, motivo)


def anadir(con, persona_id: str, fecha: str, entrada: str, salida: str | None, pausa_min, motivo: str) -> str:
    """Un fichaje olvidado, añadido después (con su motivo)."""
    _persona(con, persona_id)
    motivo = (motivo or "").strip()
    if not motivo:
        raise DatoInvalido("Escribe por qué se añade después.", campo="motivo")
    e, s = _hora(entrada, "entrada"), _hora(salida, "salida", False)
    if s and s < e:
        raise DatoInvalido("La salida no puede ser anterior a la entrada.", campo="salida")
    try:
        dia = date.fromisoformat((fecha or "").strip()).isoformat()
    except ValueError as exc:
        raise DatoInvalido("Fecha no válida.", campo="fecha") from exc
    pausa = str(pausa_min or "0").strip()
    return _insertar(con, persona_id, dia, e, s, int(pausa) if pausa.isdigit() else 0, None, None, motivo)


def historial(con, id_j: str) -> list:
    """La cadena de versiones de un fichaje, de la más antigua a la vigente."""
    cadena = []
    j = con.execute("SELECT * FROM jornadas WHERE id = ?", (id_j,)).fetchone()
    while j is not None:
        cadena.insert(0, j)
        j = con.execute("SELECT * FROM jornadas WHERE id = ?", (j["sustituye_a"],)).fetchone() if j["sustituye_a"] else None
    return cadena


def minutos(j) -> int:
    if not j["salida"]:
        return 0
    h1, m1 = map(int, j["entrada"].split(":"))
    h2, m2 = map(int, j["salida"].split(":"))
    return max((h2 * 60 + m2) - (h1 * 60 + m1) - (j["pausa_min"] or 0), 0)


def informe_mes(con, persona_id: str, mes: str) -> dict:
    """Registro de jornada de un mes: días, horas y comparación con las horas apuntadas a expedientes."""
    p = _persona(con, persona_id)
    desde, hasta = f"{mes}-01", f"{mes}-31"
    filas = [{**dict(j), "minutos": minutos(j), "corregido": bool(j["sustituye_a"])}
             for j in vigentes(con, persona_id, desde, hasta)]
    total = sum(f["minutos"] for f in filas)
    partes = con.execute("SELECT COALESCE(SUM(horas), 0) FROM partes_horas WHERE persona_id = ? AND fecha BETWEEN ? AND ?",
                         (persona_id, desde, hasta)).fetchone()[0]
    partes_min = int(Decimal(str(partes)) * 60)
    return {"persona": p, "mes": mes, "filas": filas, "minutos": total, "partes_min": partes_min,
            "aviso": partes_min > total, "sin_salida": [f for f in filas if not f["salida"]]}


def hoy(con, persona_id: str, dia: date | None = None) -> dict:
    """Lo de hoy para la pantalla de horas: si está dentro, desde cuándo, horas fichadas y horas apuntadas."""
    dia = (dia or date.today()).isoformat()
    filas = vigentes(con, persona_id, dia, dia)
    partes = con.execute("SELECT COALESCE(SUM(horas), 0) FROM partes_horas WHERE persona_id = ? AND fecha = ?",
                         (persona_id, dia)).fetchone()[0]
    abiertaj = next((j for j in filas if not j["salida"]), None)
    return {"dentro": abiertaj is not None, "desde": abiertaj["entrada"] if abiertaj else None,
            "minutos": sum(minutos(j) for j in filas), "partes_min": int(Decimal(str(partes)) * 60)}


def _hm(minutos_: int) -> str:
    return f"{minutos_ // 60}:{minutos_ % 60:02d}"


def exportar_mes(con, persona_id: str, mes: str, carpeta: Path | str) -> tuple[Path, Path]:
    """Informe mensual para firmar (Word, del que se saca el PDF con Word) y en Excel."""
    from docx import Document
    from openpyxl import Workbook

    from .excel import anadir_fila

    r = informe_mes(con, persona_id, mes)
    p = r["persona"]
    meta = dict(con.execute("SELECT clave, valor FROM metadatos").fetchall())
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    base = carpeta / f"registro_jornada_{re.sub(r'[^A-Za-z0-9]+', '_', p['nombre'])}_{mes}"
    doc = Document()
    doc.add_heading(f"Registro de jornada · {mes[5:]}/{mes[:4]}", level=1)
    doc.add_paragraph(f"Empresa: {meta.get('nombre', '')} · NIF {meta.get('nif', '')}")
    doc.add_paragraph(f"Persona trabajadora: {p['nombre']}")
    tabla = doc.add_table(rows=1, cols=5)
    for celda, texto in zip(tabla.rows[0].cells, ("Día", "Entrada", "Salida", "Pausa (min)", "Horas")):
        celda.text = texto
    for f in r["filas"]:
        fila = tabla.add_row().cells
        for celda, texto in zip(fila, (f["fecha"][8:], f["entrada"], f["salida"] or "—", str(f["pausa_min"]),
                                       _hm(f["minutos"]) + (" (corregido)" if f["corregido"] and f["motivo"] != "salida"
                                                            else ""))):
            celda.text = texto
    doc.add_paragraph(f"Total del mes: {_hm(r['minutos'])} horas.")
    doc.add_paragraph("\nFirma de la empresa:                                Firma de la persona trabajadora:")
    docx = base.with_suffix(".docx")
    doc.save(docx)
    libro = Workbook()
    h = libro.active
    h.title = "Jornada"
    anadir_fila(h, ["Fecha", "Entrada", "Salida", "Pausa (min)", "Minutos", "Corregido", "Motivo"])
    for f in r["filas"]:
        anadir_fila(h, [f["fecha"], f["entrada"], f["salida"] or "", f["pausa_min"], f["minutos"],
                        "sí" if f["corregido"] and f["motivo"] != "salida" else "",
                        f["motivo"] if f["motivo"] != "salida" else ""])
    xlsx = base.with_suffix(".xlsx")
    libro.save(xlsx)
    return docx, xlsx
