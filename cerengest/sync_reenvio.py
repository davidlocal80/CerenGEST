"""Reenvío a las carpetas de intercambio de los colaboradores (P6 · B3).

Un colaborador no ve la carpeta de sincronización (decisión de David del 17/11/2026): cada equipo de socio le
escribe, en su carpeta de intercambio, un diario propio solo con lo de sus compartimentos:

    <intercambio>/<entidad>/g<generación>/<usuario socio>/<equipo socio>.cglog

Las líneas no se pueden copiar sueltas de un diario a otro (van encadenadas y atadas a su archivo), así que lo
reenviado se saca del **estado** de la base: cada fila que ha cambiado (por orden de llegada a este equipo,
`sync_versiones.orden`, venga de quien venga) se reenvía con el sello de cada campo, de modo que el colaborador
aplica «gana el más reciente» igual que los demás. Un compartimento recién dado se reenvía entero. Las líneas
llevan el canal «a:<usuario>» en sus datos asociados.
"""

from __future__ import annotations

import json

from . import sync_diario as diario
from . import sync_mapa as mapa
from .bd import nuevo_id, transaccion
from .sincronizacion import (_clave_primaria, _comprobar_diario_propio, _columnas, _pk_texto, _versiones,
                             EXTENSION_DIARIO, ErrorSincronizacion, Config, ultima_linea)

HLC_INICIAL = "000000000000000-000000-inicial"     # filas sin versión (datos iniciales)


def _ruta(cfg: Config, carpeta) -> "Path":   # noqa: F821
    return carpeta / cfg.entidad / f"g{cfg.generacion}" / cfg.usuario / f"{cfg.dispositivo}{EXTENSION_DIARIO}"


def _usuario_de(con, hlc: str, cache: dict) -> tuple[str, str | None]:
    disp = hlc.split("-", 2)[2]
    if disp not in cache:
        fila = con.execute("SELECT usuario_id FROM dispositivos WHERE id = ?", (disp,)).fetchone()
        cache[disp] = fila[0] if fila else None
    return disp, cache[disp]


def _eventos_fila(con, tabla: str, pk: dict, fila: dict | None, cache: dict) -> list[dict]:
    """Eventos que dejan la fila como está aquí: uno por cada sello de sus campos (o la baja)."""
    versiones = _versiones(con, tabla, _pk_texto(pk))
    if fila is None:
        if "*" not in versiones:
            return []
        disp, usr = _usuario_de(con, versiones["*"], cache)
        return [{"tabla": tabla, "op": "borrar", "pk": pk, "hlc": versiones["*"], "id": nuevo_id(), "disp": disp,
                 "usr": usr}]
    por_sello: dict[str, dict] = {}
    for columna, valor in fila.items():
        sello = versiones.get(columna)
        if sello is None:
            if versiones:
                continue
            sello = HLC_INICIAL
        por_sello.setdefault(sello, {})[columna] = valor
    eventos = []
    for n, (sello, valores) in enumerate(sorted(por_sello.items())):
        disp, usr = _usuario_de(con, sello, cache)
        if n == 0 and len(por_sello) > 1:
            # El primero lleva la fila entera: si el destino aún no la tiene, la crea con todas sus columnas
            # obligatorias (p. ej. un expediente cambiado después de crearlo: su «modificado» lleva un sello más
            # nuevo). Los siguientes, con su sello, dejan cada campo con el suyo («gana el más reciente»).
            valores = {c: v for c, v in fila.items() if c in versiones or not versiones}
        eventos.append({"tabla": tabla, "op": "upsert", "pk": pk, "valores": valores, "hlc": sello, "id": nuevo_id(),
                        "disp": disp, "usr": usr})
    return eventos


def _filas_del_compartimento(con, comp: str) -> list[tuple[str, dict]]:
    modulo, expediente = mapa.partes(comp)
    resultado = []
    for tabla in mapa.tablas_del_modulo(modulo):
        sitio = mapa.sitio(tabla)
        if sitio.expediente is None:
            continue
        if expediente is None:
            if not sitio.opcional:
                continue
            sql, args = f"SELECT * FROM {tabla} WHERE {sitio.expediente} IS NULL", []
        elif "→" in sitio.expediente:
            columna, padre = sitio.expediente.split("→")
            sql = f"SELECT * FROM {tabla} WHERE {columna} IN (SELECT id FROM {padre} WHERE expediente_id = ?)"
            args = [expediente]
        else:
            sql, args = f"SELECT * FROM {tabla} WHERE {sitio.expediente} = ?", [expediente]
        resultado += [(tabla, dict(f)) for f in con.execute(sql, args).fetchall()]
    return resultado


def _comp_de_baja(con, tabla: str, pk_txt: str) -> str | None:
    """Compartimento de una fila ya borrada, por lo que el historial guarda de ella."""
    fila = con.execute("SELECT antes FROM sync_historial WHERE tabla = ? AND pk = ? AND op = 'baja'"
                       " ORDER BY seq DESC LIMIT 1", (tabla, pk_txt)).fetchone()
    return mapa.compartimento_de(con, tabla, json.loads(fila[0])) if fila and fila[0] else None


def eventos_para(con, usuario: str, comps: set[str], nuevos: set[str], desde_orden: int) -> list[tuple[dict, str]]:
    """(evento, compartimento) que hay que reenviar: los compartimentos nuevos enteros y, de los demás, lo que ha
    cambiado aquí después de `desde_orden`."""
    cache: dict = {}
    pks: dict[str, list[str]] = {}
    eventos: list[tuple[dict, str]] = []
    for comp in sorted(nuevos):
        for tabla, fila in _filas_del_compartimento(con, comp):
            pk_cols = pks.setdefault(tabla, _clave_primaria(con, tabla))
            eventos += [(ev, comp) for ev in _eventos_fila(con, tabla, {c: fila[c] for c in pk_cols}, fila, cache)]
    viejos = comps - nuevos
    if viejos:
        for tabla, pk_txt in con.execute("SELECT DISTINCT tabla, pk FROM sync_versiones WHERE orden > ?",
                                         (desde_orden,)).fetchall():
            if tabla not in mapa.MAPA or mapa.sitio(tabla).expediente is None and not mapa.sitio(tabla).opcional:
                continue
            if mapa.sitio(tabla).modulo == mapa.ADMIN:
                continue
            pk = json.loads(pk_txt)
            pk_cols = pks.setdefault(tabla, _clave_primaria(con, tabla))
            where = " AND ".join(f"{c} = ?" for c in pk_cols)
            actual = con.execute(f"SELECT * FROM {tabla} WHERE {where}", [pk.get(c) for c in pk_cols]).fetchone()
            fila = dict(actual) if actual else None
            comp = mapa.compartimento_de(con, tabla, fila) if fila else _comp_de_baja(con, tabla, pk_txt)
            if comp in viejos:
                eventos += [(ev, comp) for ev in _eventos_fila(con, tabla, pk, fila, cache)]
    eventos.sort(key=lambda x: x[0]["hlc"])
    return eventos


def reenviar(con, cfg: Config, llavero: diario.Llavero, firma: bytes) -> tuple[int, list[str]]:
    """Escribe en la carpeta de intercambio de cada colaborador lo nuevo de sus compartimentos. Devuelve (líneas
    escritas, avisos)."""
    from . import sync_accesos, usuarios
    from .sync_recepcion import avisar

    total, avisos = 0, []
    orden_actual = con.execute("SELECT coalesce(max(orden), 0) FROM sync_versiones").fetchone()[0]
    for usuario, carpeta in sync_accesos.intercambios(con, cfg.carpeta):
        if not carpeta.is_dir():
            continue
        fila_u = usuarios.obtener(con, usuario)
        hay_equipo = con.execute("SELECT 1 FROM dispositivos WHERE usuario_id = ? AND activo = 1", (usuario,)
                                 ).fetchone()
        if not fila_u or not fila_u["activo"] or fila_u["perfil"] == "socio" or not hay_equipo:
            continue
        estado = con.execute("SELECT * FROM sync_reenvios WHERE usuario = ?", (usuario,)).fetchone()
        if estado is None or estado["generacion"] != cfg.generacion:
            with transaccion(con):
                con.execute("DELETE FROM sync_reenvio_compartimentos WHERE usuario = ?", (usuario,))
                con.execute("INSERT OR REPLACE INTO sync_reenvios (usuario, generacion, seq, hash, orden)"
                            " VALUES (?, ?, 0, ?, 0)", (usuario, cfg.generacion, diario.HASH_CERO))
            estado = con.execute("SELECT * FROM sync_reenvios WHERE usuario = ?", (usuario,)).fetchone()
        ruta = _ruta(cfg, carpeta)
        destino = Config(cfg.entidad, carpeta, cfg.usuario, cfg.dispositivo, cfg.generacion)
        try:
            _comprobar_diario_propio(destino, estado["seq"], estado["hash"])
        except ErrorSincronizacion:
            texto = (f"El diario que este equipo escribe en la carpeta de intercambio de {usuario} no es el que dejó: "
                     "no se le reenvía nada. Avisa a quien lleve CerenGEST.")
            avisos.append(texto)
            avisar(con, "archivo", texto, archivo=f"x:{usuario}/{cfg.usuario}/{ruta.name}")
            continue
        comps = sync_accesos.compartimentos_de(con, usuario)
        hechos = {f[0] for f in con.execute("SELECT compartimento FROM sync_reenvio_compartimentos WHERE usuario = ?",
                                            (usuario,))}
        nuevos = comps - hechos
        eventos = eventos_para(con, usuario, comps, nuevos, estado["orden"])
        seq, anterior = estado["seq"], estado["hash"]
        lineas = []
        for ev, comp in eventos:
            clave, etiqueta = llavero.para_escribir(comp)
            seq += 1
            linea = diario.componer(ev, clave=clave, etiqueta=etiqueta, entidad=cfg.entidad,
                                    generacion=cfg.generacion, dispositivo=cfg.dispositivo, seq=seq,
                                    hash_anterior=anterior, firma=firma, canal=f"a:{usuario}")
            anterior = diario.hash_linea(linea)
            lineas.append(linea)
        with transaccion(con):
            if lineas:
                ruta.parent.mkdir(parents=True, exist_ok=True)
                with open(ruta, "a", encoding="utf-8", newline="\n") as f:
                    f.write("".join(l + "\n" for l in lineas))
            con.execute("UPDATE sync_reenvios SET seq = ?, hash = ?, orden = ? WHERE usuario = ?",
                        (seq, anterior, orden_actual, usuario))
            con.executemany("INSERT OR IGNORE INTO sync_reenvio_compartimentos (usuario, compartimento) VALUES (?, ?)",
                            [(usuario, c) for c in nuevos])
            # Lo que ya no tiene se olvida: si se le vuelve a dar, se le reenvía entero.
            for c in hechos - comps:
                con.execute("DELETE FROM sync_reenvio_compartimentos WHERE usuario = ? AND compartimento = ?",
                            (usuario, c))
        total += len(lineas)
    return total, avisos
