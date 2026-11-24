"""P20, parte 1 (tarea 4): «hoja del día» para consultar desde el móvil.

Un único archivo HTML en `<exportaciones>/Informes/<entidad>/hoja_del_dia_<usuario>.html` que se abre en el móvil
**sin conexión**: lleva los estilos dentro y no tiene programas, imágenes ni enlaces a ningún sitio. Enseña la
agenda de hoy y de la semana, lo atrasado, las tareas de la agenda, los plazos y trámites y los encargos en curso,
siempre **con lo que ve el usuario que la hace** (sus módulos y sus expedientes, como la agenda).

El archivo sale sin el cifrado de CerenGEST. Por eso, de partida, **no lleva cifras económicas**: ni los hitos de
facturación, cobros, pagos y facturas que faltan de la agenda, ni saldos. Solo un socio puede pedir que incluya el
saldo en bancos y los cobros pendientes, cada vez que la hace y con el aviso delante.
"""

from __future__ import annotations

import os
import re
from datetime import date, datetime, timedelta
from pathlib import Path

from jinja2 import Environment

from . import agenda, archivo, entidad, rutas
from . import usuarios as us
from .terceros import DatoInvalido

DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre")
# Clases de la agenda que llevan o delatan importes: fuera de la hoja salvo que un socio pida las cifras.
CLASES_ECONOMICAS = frozenset({"hito", "cobro", "pago", "recurrente"})
DIAS_SEMANA = 7
DIAS_ATRASO = 60
DIAS_PLAZOS = 60
_USUARIO = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")


def _dia_largo(d: date) -> str:
    return f"{DIAS[d.weekday()]} {d.day} de {MESES[d.month - 1]} de {d.year}"


def _fecha(iso: str | None) -> str:
    return date.fromisoformat(iso).strftime("%d/%m/%Y") if iso else ""


def _euros(cent: int) -> str:
    """Céntimos (entero) → «1.234,56 €». Sin `float`."""
    entero, dec = divmod(abs(int(cent)), 100)
    return ("-" if cent < 0 else "") + f"{entero:,}".replace(",", ".") + f",{dec:02d} €"


def ruta(con, carpeta_exportaciones, usuario: str) -> Path:
    """Dónde va la hoja de ese usuario. El nombre lo pone el programa y no sale de la carpeta de exportaciones."""
    if not carpeta_exportaciones:
        raise DatoInvalido("No hay carpeta de exportaciones configurada en este equipo.")
    if not _USUARIO.fullmatch(usuario or ""):
        raise DatoInvalido("Usuario no válido.")
    id_entidad = archivo.nombre_seguro(entidad.info(con).id) or "entidad"
    return rutas.dentro_de(carpeta_exportaciones, f"Informes/{id_entidad}/hoja_del_dia_{usuario}.html")


def datos(con, usuario: str, *, con_cifras: bool = False, hoy: date | None = None) -> dict:
    """Lo que lleva la hoja, ya filtrado por los permisos del usuario. No escribe nada."""
    hoy = hoy or date.today()
    fila = us.obtener(con, usuario)
    if fila is None or not fila["activo"]:
        raise DatoInvalido("Usuario desconocido.")
    ctx = agenda.contexto(con, usuario, hoy)
    if con_cifras and not ctx.socio:
        raise DatoInvalido("Solo un socio puede incluir cifras económicas en la hoja del día.")

    def visibles(lista):
        return [ev for ev in lista if con_cifras or ev.clase not in CLASES_ECONOMICAS]

    todo = visibles(agenda.eventos(con, hoy - timedelta(days=DIAS_ATRASO), hoy + timedelta(days=DIAS_PLAZOS),
                                   usuario, ctx=ctx))
    iso_hoy, iso_semana = hoy.isoformat(), (hoy + timedelta(days=DIAS_SEMANA)).isoformat()
    de_hoy = [ev for ev in todo if ev.cubre(iso_hoy)]
    semana = []
    for n in range(1, DIAS_SEMANA + 1):
        dia = hoy + timedelta(days=n)
        del_dia = [ev for ev in todo if ev.cubre(dia.isoformat())]
        if del_dia:
            semana.append({"dia": _dia_largo(dia), "eventos": del_dia})
    atrasado = [ev for ev in todo if ev.atrasado and ev.fecha < iso_hoy and ev.clase != "tarea"]
    tareas = [ev for ev in todo if ev.clase == "tarea" and ev.estado == "pendiente"]
    plazos = [ev for ev in todo if ev.clase in ("plazo", "tramite") and ev.estado == "pendiente"
              and ev.fecha > iso_semana]
    encargos = []
    if ctx.puede("expedientes") or ctx.puede("obra"):
        sql, params = us.filtro_expedientes(con, usuario)
        encargos = con.execute(
            "SELECT e.codigo, e.titulo, e.fecha_entrega, p.nombre AS responsable FROM expedientes e"
            " LEFT JOIN personas_equipo p ON p.id = e.responsable_id WHERE e.estado = 'encargo'" + sql
            + " ORDER BY e.fecha_entrega IS NULL, e.fecha_entrega, e.codigo", params).fetchall()
    mis_tareas = []
    if ctx.puede("obra") and ctx.persona:
        # P18: las tareas abiertas del tablero que tiene asignadas, también las que no tienen día
        from . import tareas as tar

        sql_t, params_t = us.filtro_expedientes(con, usuario, "t.expediente_id")
        mis_tareas = [{"titulo": t["titulo"], "codigo": t["codigo"] or "", "estado": tar.ESTADOS[t["estado"]],
                       "dia": _fecha(t["dia_previsto"]) if t["dia_previsto"] else "",
                       "vence": _fecha(t["vence"]) if t["vence"] else "", "vencida": tar.vencida(t, hoy)}
                      for t in tar.lista(con, sql_t, params_t, persona=ctx.persona, estados=tar.ABIERTAS)]
    cifras = None
    if con_cifras:
        from . import cobros
        from . import contabilidad as cont

        deuda = cobros.deuda(con, hoy)
        cifras = {"saldo": _euros(cont.saldo(con, "572")), "pendiente": _euros(deuda["total"]),
                  "vencido": _euros(deuda["vencido"]),
                  "facturas": [{"referencia": p["factura"]["referencia"] or "", "cliente": p["factura"]["tercero"] or "",
                                "vence": _fecha(p["vencimiento"]), "importe": _euros(p["pendiente"]),
                                "vencida": p["dias"] > 0}
                               for p in sorted(cobros.pendientes_con_vencimiento(con, hoy),
                                               key=lambda p: p["vencimiento"])]}
    return {"entidad": entidad.info(con).nombre, "usuario": fila["nombre"], "hoy": _dia_largo(hoy),
            "de_hoy": de_hoy, "semana": semana, "atrasado": atrasado, "tareas": tareas, "plazos": plazos,
            "encargos": encargos, "cifras": cifras, "ve_agenda": ctx.puede("agenda"), "mis_tareas": mis_tareas}


_PLANTILLA = """<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>Hoja del día · {{ d.entidad }}</title>
<style>
:root { --fondo: #f6f5f1; --panel: #fff; --texto: #1f1f1d; --suave: #6b6a65; --borde: #dddbd3; --rojo: #a32d2d; }
@media (prefers-color-scheme: dark) {
  :root { --fondo: #1c1c1a; --panel: #262624; --texto: #ecebe6; --suave: #a3a29b; --borde: #3a3a37; --rojo: #f09595; }
}
body { margin: 0; padding: 14px; font: 16px/1.45 system-ui, "Segoe UI", Roboto, sans-serif; background: var(--fondo);
  color: var(--texto); }
h1 { font-size: 20px; margin: 0; } h2 { font-size: 16px; margin: 22px 0 6px; } h3 { font-size: 14px; margin: 12px 0 4px;
  color: var(--suave); font-weight: 600; } h3::first-letter { text-transform: uppercase; }
.sub { color: var(--suave); font-size: 13px; margin: 2px 0 0; }
ul { list-style: none; margin: 0; padding: 0; background: var(--panel); border: 1px solid var(--borde);
  border-radius: 8px; }
li { padding: 8px 12px; border-top: 1px solid var(--borde); overflow-wrap: anywhere; } li:first-child { border-top: 0; }
.hora { font-variant-numeric: tabular-nums; font-weight: 600; } .clase { color: var(--suave); font-size: 12px; }
.hecho { text-decoration: line-through; color: var(--suave); } .rojo { color: var(--rojo); }
.vacio { color: var(--suave); font-size: 14px; margin: 4px 0; }
.cifras { display: flex; gap: 8px; flex-wrap: wrap; } .cifras div { flex: 1 1 130px; background: var(--panel);
  border: 1px solid var(--borde); border-radius: 8px; padding: 8px 12px; } .cifras strong { display: block; font-size: 18px; }
.aviso { border: 1px solid var(--rojo); border-radius: 8px; padding: 8px 12px; font-size: 13px; margin-top: 10px; }
footer { margin-top: 26px; color: var(--suave); font-size: 12px; }
</style>
</head>
<body>
{% macro linea(ev, con_fecha=false) %}<li class="{{ 'hecho' if ev.estado == 'hecha' or ev.tachado }}">
  {% if con_fecha %}<span class="hora">{{ fecha(ev.fecha) }}</span> {% endif %}{% if ev.hora_inicio %}<span class="hora">{{ ev.hora_inicio }}{% if ev.hora_fin %}–{{ ev.hora_fin }}{% endif %}</span> {% endif %}{{ ev.titulo }}
  <span class="clase">· {{ ev.nombre_clase }}{% if ev.atrasado %} · <span class="rojo">atrasado</span>{% endif %}</span>
  {% if ev.lugar %}<div class="sub">{{ ev.lugar }}</div>{% endif %}{% if ev.detalle %}<div class="sub">{{ ev.detalle }}</div>{% endif %}</li>{% endmacro %}
<h1>Hoja del día</h1>
<p class="sub">{{ d.entidad }} · {{ d.hoy }}</p>
<p class="sub">Hecha el {{ hecha }} para {{ d.usuario }}. Es una copia: lo que cambie después no sale aquí.</p>
{% if d.cifras %}<p class="aviso">Esta hoja lleva cifras económicas y no va cifrada. Bórrala del móvil cuando no la necesites.</p>{% endif %}

<h2>Hoy</h2>
{% if d.de_hoy %}<ul>{% for ev in d.de_hoy %}{{ linea(ev) }}{% endfor %}</ul>{% else %}<p class="vacio">Nada anotado para hoy.</p>{% endif %}

{% if d.atrasado %}<h2 class="rojo">Atrasado</h2>
<ul>{% for ev in d.atrasado %}{{ linea(ev, true) }}{% endfor %}</ul>{% endif %}

<h2>Los próximos 7 días</h2>
{% for dia in d.semana %}<h3>{{ dia.dia }}</h3>
<ul>{% for ev in dia.eventos %}{{ linea(ev) }}{% endfor %}</ul>
{% else %}<p class="vacio">Nada anotado.</p>{% endfor %}

<h2>Tareas</h2>
{% if d.tareas %}<ul>{% for ev in d.tareas %}{{ linea(ev, true) }}{% endfor %}</ul>{% else %}<p class="vacio">Sin tareas pendientes en la agenda.</p>{% endif %}
{% if d.mis_tareas %}<h3>Mis tareas del tablero</h3>
<ul>{% for t in d.mis_tareas %}<li{% if t.vencida %} class="rojo"{% endif %}>{% if t.codigo %}<strong>{{ t.codigo }}</strong> {% endif %}{{ t.titulo }} · {{ t.estado | lower }}{% if t.dia %} · para el {{ t.dia }}{% endif %}{% if t.vence %} · vence el {{ t.vence }}{% endif %}</li>{% endfor %}</ul>{% endif %}

<h2>Plazos y trámites (más adelante)</h2>
{% if d.plazos %}<ul>{% for ev in d.plazos %}{{ linea(ev, true) }}{% endfor %}</ul>{% else %}<p class="vacio">Ninguno en los próximos dos meses.</p>{% endif %}

<h2>Encargos en curso</h2>
{% if d.encargos %}<ul>{% for e in d.encargos %}<li><strong>{{ e.codigo }}</strong> {{ e.titulo }}
  <div class="sub">{% if e.fecha_entrega %}Entrega: {{ fecha(e.fecha_entrega) }}{% else %}Sin fecha de entrega{% endif %}{% if e.responsable %} · {{ e.responsable }}{% endif %}</div></li>{% endfor %}</ul>
{% else %}<p class="vacio">Ninguno.</p>{% endif %}

{% if d.cifras %}<h2>Cifras</h2>
<div class="cifras"><div>Saldo en bancos<strong>{{ d.cifras.saldo }}</strong></div>
  <div>Pendiente de cobro<strong>{{ d.cifras.pendiente }}</strong></div>
  <div>De ello, vencido<strong class="{{ 'rojo' if d.cifras.facturas | selectattr('vencida') | list }}">{{ d.cifras.vencido }}</strong></div></div>
{% if d.cifras.facturas %}<h3>Cobros pendientes</h3>
<ul>{% for f in d.cifras.facturas %}<li>{{ f.referencia }} · {{ f.cliente }} <span class="hora">{{ f.importe }}</span>
  <div class="sub {{ 'rojo' if f.vencida }}">{{ 'Venció' if f.vencida else 'Vence' }} el {{ f.vence }}</div></li>{% endfor %}</ul>{% endif %}
{% endif %}

<footer>CerenGEST · archivo sin el cifrado de CerenGEST{% if not d.cifras %}; no lleva cifras económicas{% endif %}.</footer>
</body>
</html>
"""


def html(d: dict, hecha: datetime | None = None) -> str:
    entorno = Environment(autoescape=True)          # todo lo que viene de la base va escapado
    return entorno.from_string(_PLANTILLA).render(d=d, fecha=_fecha,
                                                  hecha=(hecha or datetime.now()).strftime("%d/%m/%Y a las %H:%M"))


def generar(con, usuario: str, carpeta_exportaciones, *, con_cifras: bool = False, hoy: date | None = None) -> Path:
    """Rehace la hoja del día de ese usuario (sustituye a la anterior). Devuelve la ruta."""
    destino = ruta(con, carpeta_exportaciones, usuario)
    texto = html(datos(con, usuario, con_cifras=con_cifras, hoy=hoy))
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = destino.with_name(destino.name + ".tmp")
    temporal.write_text(texto, encoding="utf-8")
    os.replace(temporal, destino)                   # o la hoja nueva entera o la anterior: nunca una a medias
    return destino


def estado(con, carpeta_exportaciones, usuario: str) -> dict:
    """Dónde está la hoja de ese usuario y cuándo se hizo (para la pantalla). Solo lee."""
    try:
        destino = ruta(con, carpeta_exportaciones, usuario)
    except DatoInvalido:
        return {"ruta": None, "hecha": None}
    hecha = datetime.fromtimestamp(destino.stat().st_mtime) if destino.is_file() else None
    return {"ruta": destino, "hecha": hecha}
