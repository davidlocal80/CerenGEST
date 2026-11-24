"""P6 · B6: equipos con acceso limitado. Socio A, socio B y colaboradora C con un expediente asignado.

C trabaja en su propio equipo, con su carpeta de intercambio y solo con las claves de lo suyo. El módulo `obra`
aún no tiene tablas (llegan con P9): lo que C edita en estas pruebas son sus horas (`horas`, nivel 2).
"""

import json
from datetime import date
from pathlib import Path

import pytest

from cerengest import claves, entidad
from cerengest import expedientes as exp
from cerengest import horas
from cerengest import sincronizacion as sync
from cerengest import sync_accesos as accesos
from cerengest import sync_diario as diario
from cerengest import sync_limitado as limitado
from cerengest import sync_mapa as mapa
from cerengest import sync_paquetes as paquetes
from cerengest import sync_recepcion as recepcion
from cerengest import sync_rotacion as rotacion
from cerengest import terceros as ter
from cerengest import usuarios as us
from cerengest.terceros import DatoInvalido
from conftest import equipo_nuevo

HOY = date.today().isoformat()


class Escenario:
    """Tres equipos en un mismo «PC» de prueba. Cada uno con su almacén de claves: el de C no tiene la maestra.
    Los socios sincronizan con la maestra guardada aquí (en un equipo de verdad, la leen de su almacén)."""

    def __init__(self, tmp_path: Path):
        self.dropbox = tmp_path / "Dropbox"
        self.carpeta_sync = self.dropbox / "CerenGEST"
        self.intercambio = self.dropbox / "CerenGEST carla"
        self.carpeta_sync.mkdir(parents=True)
        self.intercambio.mkdir()
        a, recuperacion = entidad.crear_entidad(tmp_path / "pcA", "ceren", "CEREN", "comunidad_bienes")
        self.maestra = claves.leer_de_almacen("ceren")
        us.crear(a, "david", "David", "socio")
        us.crear(a, "miguel", "Miguel", "socio")
        us.crear(a, "carla", "Carla", "colaborador")
        self.persona = horas.crear_persona(a, "Carla (colaboradora)")
        us.ligar_persona(a, "carla", self.persona)
        self.otra_persona = horas.crear_persona(a, "Arquitecta del estudio", coste_hora="30")
        cliente = ter.crear_tercero(a, codigo="C_001", nombre="Comunidad Calle Real 3", nif="H18000000",
                                    telefono="958000001", email="real3@example.com", es_cliente=1)
        self.e1 = exp.crear_expediente(a, "E26_001", "ITE Calle Real 3", cliente_id=cliente, categoria=None)
        self.e2 = exp.crear_expediente(a, "E26_002", "Vivienda en Monachil", cliente_id=cliente, categoria=None)
        exp.asignar_persona(a, self.e1, cliente, "promotor")
        horas.registrar(a, HOY, self.otra_persona, 3, expediente_id=self.e2, nota="parte del estudio en E2")
        us.asignar_expediente(a, "carla", self.e1)
        accesos.fijar_intercambio(a, "carla", "CerenGEST carla")
        sync.vincular(a, self.carpeta_sync, "david", nombre_dispositivo="Estudio")
        self.sinc(a)
        equipo_nuevo()
        b = entidad.unirse_a_entidad(tmp_path / "pcB", self.carpeta_sync, "ceren", recuperacion, "miguel", "Portátil")
        self.sinc(a)
        equipo_nuevo()
        self.pedido = limitado.pedir_acceso(tmp_path / "pcC", self.intercambio, "ceren", "carla", "Portátil de Carla")
        self.pcC = tmp_path / "pcC"
        self.a, self.b = a, b

    def sinc(self, con):
        informe = sync.sincronizar(con, None if entidad.es_limitada(con) else self.maestra)
        assert not [t for t in informe.avisos if "Rechazado" not in t], informe.avisos
        return informe

    def aprobar_y_crear(self):
        paquetes.aprobar(self.a, sync.configuracion(self.a), self.pedido["dispositivo"], self.pedido["codigo"],
                         quien="david")
        self.sinc(self.a)
        [pedido] = limitado.pedidos()
        assert pedido["paquete"] is not None
        self.c = limitado.crear_copia(self.pcC, "ceren", pedido["paquete"]["codigo_socio"])
        # Lo que C conserva aunque luego se lo quiten (un programa manipulado no borraría sus claves).
        self.llavero_inicial = _llavero_de_c(self)[0]
        return self.c

    def todos(self):
        for _ in range(2):
            for con in (self.a, self.b, self.c):
                self.sinc(con)

    def cerrar(self):
        for con in (self.a, self.b, getattr(self, "c", None)):
            if con is not None:
                con.close()


@pytest.fixture
def esc(tmp_path):
    e = Escenario(tmp_path)
    yield e
    e.cerrar()


def _cuenta(con, tabla, where="1 = 1", args=()):
    return con.execute(f"SELECT count(*) FROM {tabla} WHERE {where}", args).fetchone()[0]


def _llavero_de_c(esc) -> tuple[diario.Llavero, dict]:
    cfg = sync.configuracion(esc.c)
    contenido = limitado.mejor_paquete(esc.c, cfg, claves.leer_recepcion("ceren", cfg.dispositivo))
    llavero = diario.Llavero()
    for comp, epoca, clave in contenido["claves"]:
        llavero.anadir(comp, int(epoca), clave=paquetes._de64(clave))
    return llavero, contenido


def _forjar(esc, ev: dict, comp: str, **cambios):
    """Línea escrita por el equipo de C a mano (como haría un programa manipulado), con sus claves."""
    con = esc.c
    cfg = sync.configuracion(con)
    llavero, _ = _llavero_de_c(esc)
    if not llavero.conoce(comp):
        llavero = esc.llavero_inicial
    clave, etiqueta = llavero.para_escribir(comp)
    seq = int(sync._meta(con, "sync_seq") or 0) + 1
    anterior = sync._meta(con, "sync_hash") or diario.HASH_CERO
    ev = {"id": "forjado-" + str(seq), "hlc": sync._siguiente_hlc(con, cfg.dispositivo), "disp": cfg.dispositivo,
          "usr": cfg.usuario, **ev, **cambios}
    linea = diario.componer(ev, clave=clave, etiqueta=etiqueta, entidad=cfg.entidad, generacion=cfg.generacion,
                            dispositivo=cfg.dispositivo, seq=seq, hash_anterior=anterior,
                            firma=claves.leer_firma("ceren", cfg.dispositivo))
    cfg.diario_propio.parent.mkdir(parents=True, exist_ok=True)
    with open(cfg.diario_propio, "a", encoding="utf-8", newline="\n") as f:
        f.write(linea + "\n")
    sync._fijar_meta(con, "sync_seq", str(seq))
    sync._fijar_meta(con, "sync_hash", diario.hash_linea(linea))


# --- Solicitud y código --------------------------------------------------------------------------

def test_solicitud_con_codigo_que_no_coincide(esc):
    cfg = sync.configuracion(esc.a)
    [s] = paquetes.pendientes(esc.a, cfg)
    assert s["codigo"] == esc.pedido["codigo"] and s["usuario"] == "carla"
    malo = "0000 0000" if esc.pedido["codigo"] != "0000 0000" else "1111 1111"
    with pytest.raises(DatoInvalido, match="no coincide"):
        paquetes.aprobar(esc.a, cfg, esc.pedido["dispositivo"], malo, quien="david")
    assert _cuenta(esc.a, "dispositivos", "id = ?", (esc.pedido["dispositivo"],)) == 0
    # sin aprobar no hay paquete ni copia
    esc.sinc(esc.a)
    assert limitado.pedidos()[0]["paquete"] is None
    with pytest.raises(DatoInvalido):
        limitado.crear_copia(esc.pcC, "ceren", "1234 5678")
    # solo un socio aprueba
    with pytest.raises(DatoInvalido, match="Solo un socio"):
        paquetes.aprobar(esc.a, cfg, esc.pedido["dispositivo"], esc.pedido["codigo"], quien="carla")


def test_codigo_del_socio_que_no_coincide(esc):
    paquetes.aprobar(esc.a, sync.configuracion(esc.a), esc.pedido["dispositivo"], esc.pedido["codigo"])
    esc.sinc(esc.a)
    [p] = limitado.pedidos()
    malo = "0000 0000" if p["paquete"]["codigo_socio"] != "0000 0000" else "1111 1111"
    with pytest.raises(DatoInvalido, match="no coincide"):
        limitado.crear_copia(esc.pcC, "ceren", malo)
    assert not entidad.ruta_entidad(esc.pcC, "ceren").exists()


def test_un_socio_no_entra_por_solicitud(esc):
    pedido = limitado.pedir_acceso(esc.pcC / "otro", esc.intercambio, "ceren", "miguel", "Otro")
    with pytest.raises(DatoInvalido, match="carpeta de intercambio"):
        paquetes.aprobar(esc.a, sync.configuracion(esc.a), pedido["dispositivo"], pedido["codigo"])


# --- Copia parcial ---------------------------------------------------------------------------------

def test_c_ve_su_expediente_y_nada_mas(esc):
    c = esc.aprobar_y_crear()
    assert entidad.es_limitada(c)
    assert [f[0] for f in c.execute("SELECT id FROM expedientes")] == [esc.e1]
    # (las bolsas y el plan de cuentas son datos iniciales del esquema: iguales en todos los equipos)
    for tabla in ("terceros", "asientos", "apuntes", "operaciones", "presupuestos", "proformas", "iva_lineas"):
        assert _cuenta(c, tabla) == 0, tabla
    # partes de horas: el de E2 no le llega
    assert _cuenta(c, "partes_horas", "expediente_id = ?", (esc.e2,)) == 0
    # contactos del expediente en lugar de la ficha del cliente
    contactos = c.execute("SELECT papel, nombre, telefono FROM expediente_contactos").fetchall()
    assert [tuple(f) for f in contactos] == [("Promotor", "Comunidad Calle Real 3", "958000001")]
    # datos comunes del paquete, sin costes
    assert _cuenta(c, "personas_equipo") == _cuenta(esc.a, "personas_equipo")
    assert _cuenta(c, "personas_equipo", "coste_hora_cent IS NOT NULL") == 0
    assert _cuenta(c, "usuarios", "contrasena IS NOT NULL AND id <> 'carla'") == 0
    assert claves.leer_de_almacen("ceren") is None          # este equipo no tiene la maestra


def test_c_no_descifra_nada_ajeno(esc):
    esc.aprobar_y_crear()
    horas.registrar(esc.a, HOY, esc.otra_persona, 1, expediente_id=esc.e1, nota="del estudio en E1")
    esc.todos()
    llavero, contenido = _llavero_de_c(esc)
    assert "maestra" not in contenido
    suyos = accesos.compartimentos_de(esc.a, "carla")
    assert {c for c, _, _ in contenido["claves"]} == suyos
    assert not any(c.startswith(("mod:contabilidad", "mod:clientes", "mod:configuracion", "admin"))
                   for c, _, _ in contenido["claves"])
    leidas = ajenas = 0
    for ruta in esc.dropbox.rglob("*.cglog"):
        for texto in ruta.read_text(encoding="utf-8").splitlines():
            linea = diario.partir(texto)
            hallado = llavero.buscar(linea.etiqueta)
            if hallado is None:
                ajenas += 1
                continue
            assert hallado[0] in suyos
            leidas += 1
    assert leidas and ajenas > leidas


def test_lo_que_escribe_c_llega_a_los_dos_socios(esc):
    c = esc.aprobar_y_crear()
    id_parte = horas.registrar(c, HOY, esc.persona, 2, expediente_id=esc.e1, nota="visita de Carla")
    esc.todos()
    for socio in (esc.a, esc.b):
        assert socio.execute("SELECT nota FROM partes_horas WHERE id = ?", (id_parte,)).fetchone()[0] == \
            "visita de Carla"
        assert recepcion.avisos(socio, clase="acceso") == []
    # y lo del estudio en E1 llega a C
    otro = horas.registrar(esc.b, HOY, esc.otra_persona, 1, expediente_id=esc.e1, nota="de Miguel")
    esc.todos()
    assert _cuenta(c, "partes_horas", "id = ?", (otro,)) == 1


def test_lo_que_c_no_puede_tocar_se_rechaza_en_a_y_b(esc):
    c = esc.aprobar_y_crear()
    esc.todos()
    bueno = horas.registrar(c, HOY, esc.persona, 1, expediente_id=esc.e1, nota="bueno")
    sync.sincronizar(c, None)
    comp = mapa.nombre("horas", esc.e1)
    # a) un parte de otro expediente, con la clave de E1
    _forjar(esc, {"tabla": "partes_horas", "op": "upsert", "pk": {"id": "p-forjado"},
                  "valores": {"id": "p-forjado", "fecha": HOY, "persona_id": esc.persona, "expediente_id": esc.e2,
                              "tipo": "TECNICO", "horas": 5, "creado": HOY}}, comp)
    # b) un asiento contable, con la clave de E1
    _forjar(esc, {"tabla": "asientos", "op": "upsert", "pk": {"id": "as-forjado"},
                  "valores": {"id": "as-forjado", "fecha": HOY, "concepto": "forjado"}}, comp)
    # c) el expediente (solo tiene consulta en expedientes)
    _forjar(esc, {"tabla": "expedientes", "op": "upsert", "pk": {"id": esc.e1}, "valores": {"titulo": "cambiado"}},
            mapa.nombre("expedientes", esc.e1))
    # d) cambiar un parte ajeno de E1 para pasarlo a E2
    estudio = horas.registrar(esc.a, HOY, esc.otra_persona, 1, expediente_id=esc.e1, nota="del estudio")
    esc.sinc(esc.a)
    esc.sinc(c)
    _forjar(esc, {"tabla": "partes_horas", "op": "upsert", "pk": {"id": estudio},
                  "valores": {"expediente_id": esc.e2}}, comp)
    # e) y uno legítimo después: el archivo sigue avanzando
    despues = horas.registrar(c, HOY, esc.persona, 1, expediente_id=esc.e1, nota="después")
    sync.sincronizar(c, None)
    for socio in (esc.a, esc.b):
        sync.sincronizar(socio, esc.maestra)
        assert _cuenta(socio, "partes_horas", "id = 'p-forjado'") == 0
        assert _cuenta(socio, "asientos", "id = 'as-forjado'") == 0
        assert socio.execute("SELECT titulo FROM expedientes WHERE id = ?", (esc.e1,)).fetchone()[0] != "cambiado"
        assert socio.execute("SELECT expediente_id FROM partes_horas WHERE id = ?", (estudio,)).fetchone()[0] == esc.e1
        assert _cuenta(socio, "partes_horas", "id IN (?, ?)", (bueno, despues)) == 2
        rechazos = recepcion.avisos(socio, clase="acceso")
        # (dos rechazos con el mismo texto quedan en un solo aviso)
        assert {a["tabla"] for a in rechazos} == {"partes_horas", "asientos", "expedientes"},             [a["texto"] for a in rechazos]
        assert all("carla" in a["texto"] for a in rechazos)


def test_evento_a_nombre_de_otro_usuario_se_rechaza(esc):
    esc.aprobar_y_crear()
    esc.todos()
    _forjar(esc, {"tabla": "partes_horas", "op": "upsert", "pk": {"id": "p-ajeno"},
                  "valores": {"id": "p-ajeno", "fecha": HOY, "persona_id": esc.persona, "expediente_id": esc.e1,
                              "tipo": "TECNICO", "horas": 1, "creado": HOY}},
            mapa.nombre("horas", esc.e1), usr="miguel")
    for socio in (esc.a, esc.b):
        informe = sync.sincronizar(socio, esc.maestra)
        assert any("otro usuario" in t for t in informe.avisos)
        assert _cuenta(socio, "partes_horas", "id = 'p-ajeno'") == 0


def test_quitar_el_expediente_y_asignar_otro(esc):
    c = esc.aprobar_y_crear()
    esc.todos()
    us.quitar_expediente(esc.a, "carla", esc.e1, quien="david")
    epoca = max(accesos.epocas(esc.a, mapa.nombre("horas", esc.e1)))
    assert epoca == 2
    esc.todos()
    nuevo = horas.registrar(esc.b, HOY, esc.otra_persona, 1, expediente_id=esc.e1, nota="después de quitárselo")
    esc.todos()
    assert _cuenta(c, "partes_horas", "id = ?", (nuevo,)) == 0
    # lo nuevo del expediente va con la clave de la época 2, que C no tiene
    llavero, _ = _llavero_de_c(esc)
    assert not llavero.conoce(mapa.nombre("horas", esc.e1))
    # lo que escriba ahora C en E1 se rechaza (ya no lo tiene asignado)
    _forjar(esc, {"tabla": "partes_horas", "op": "upsert", "pk": {"id": "p-tarde"},
                  "valores": {"id": "p-tarde", "fecha": HOY, "persona_id": esc.persona, "expediente_id": esc.e1,
                              "tipo": "TECNICO", "horas": 1, "creado": HOY}}, mapa.nombre("horas", esc.e1))
    sync.sincronizar(esc.a, esc.maestra)
    assert _cuenta(esc.a, "partes_horas", "id = 'p-tarde'") == 0
    assert any("asignado" in a["texto"] for a in recepcion.avisos(esc.a, clase="acceso"))
    # asignarle E2: lo recibe entero (el expediente y su parte de antes)
    us.asignar_expediente(esc.a, "carla", esc.e2, quien="david")
    esc.todos()
    assert _cuenta(c, "expedientes", "id = ?", (esc.e2,)) == 1
    assert _cuenta(c, "partes_horas", "expediente_id = ? AND nota = 'parte del estudio en E2'", (esc.e2,)) == 1


def test_baja_del_equipo_de_c(esc):
    c = esc.aprobar_y_crear()
    esc.todos()
    accesos.dar_de_baja_equipo(esc.a, sync.configuracion(c).dispositivo, quien="david")
    esc.sinc(esc.a)
    informe = sync.sincronizar(c, None)
    assert any("retirado" in t for t in informe.avisos)
    _forjar(esc, {"tabla": "partes_horas", "op": "upsert", "pk": {"id": "p-baja"},
                  "valores": {"id": "p-baja", "fecha": HOY, "persona_id": esc.persona, "expediente_id": esc.e1,
                              "tipo": "TECNICO", "horas": 1, "creado": HOY}}, mapa.nombre("horas", esc.e1))
    sync.sincronizar(esc.a, esc.maestra)
    assert _cuenta(esc.a, "partes_horas", "id = 'p-baja'") == 0


# --- Rotación de la maestra con tres equipos --------------------------------------------------------

def test_rotacion_de_la_maestra_con_tres_equipos(esc):
    c = esc.aprobar_y_crear()
    esc.todos()
    texto = rotacion.preparar(esc.a, quien="david")
    with pytest.raises(DatoInvalido):
        rotacion.confirmar(esc.a, esc.maestra, "ZZZZ", quien="david")
    resultado = rotacion.confirmar(esc.a, esc.maestra, texto.rsplit("-", 1)[1], quien="david")
    assert resultado["generacion"] == 2 and resultado["sin_paquete"] == []
    nueva = claves.desde_recuperacion(texto)
    anterior, esc.maestra = esc.maestra, nueva
    assert sync.configuracion(esc.a).generacion == 2
    assert esc.a.execute("SELECT clave FROM claves_anteriores WHERE generacion = 1").fetchone()[0] == anterior.hex()
    # B encuentra su paquete, termina la generación 1 y pasa a la 2 con la maestra nueva
    informe = sync.sincronizar(esc.b, anterior)
    assert informe.generacion_nueva == 2 and informe.maestra == nueva
    assert sync.configuracion(esc.b).generacion == 2
    # C recibe su paquete nuevo en la generación 2
    esc.sinc(c)
    assert sync.configuracion(c).generacion == 2
    parte = horas.registrar(c, HOY, esc.persona, 1, expediente_id=esc.e1, nota="tras la rotación")
    otro = horas.registrar(esc.b, HOY, esc.otra_persona, 2, expediente_id=esc.e1, nota="de B tras la rotación")
    esc.todos()
    assert _cuenta(esc.a, "partes_horas", "id IN (?, ?)", (parte, otro)) == 2
    assert _cuenta(esc.b, "partes_horas", "id = ?", (parte,)) == 1
    assert _cuenta(c, "partes_horas", "id = ?", (otro,)) == 1
    # la generación nueva no se lee con la maestra anterior
    for ruta in (esc.carpeta_sync / "ceren" / "g2").rglob("*.cglog"):
        viejo = diario.llavero_de_socio(esc.a, anterior)
        for texto_linea in ruta.read_text(encoding="utf-8").splitlines():
            assert viejo.buscar(diario.partir(texto_linea).etiqueta) is None


def test_rotacion_sin_el_socio_dado_de_baja(esc):
    us.desactivar(esc.a, "miguel", quien="david")
    esc.sinc(esc.a)
    texto = rotacion.preparar(esc.a, quien="david")
    resultado = rotacion.confirmar(esc.a, esc.maestra, texto.rsplit("-", 1)[1], quien="david")
    assert resultado["generacion"] == 2
    assert not list((esc.carpeta_sync / "ceren" / "g1" / "_accesos").glob("*.cgacc"))
    informe = sync.sincronizar(esc.b, esc.maestra)
    assert informe.generacion_nueva is None and sync.configuracion(esc.b).generacion == 1


# --- Periodos de acceso --------------------------------------------------------------------------

def test_periodos_de_acceso(esc, monkeypatch):
    # El reloj avanza una milésima en cada lectura: «antes» queda siempre antes del cambio de permisos. Con el reloj de
    # verdad, las dos lecturas caían a veces en la misma milésima y la prueba fallaba de vez en cuando.
    from datetime import datetime, timedelta
    from itertools import count

    inicio, paso = datetime.fromisoformat(accesos.momento()), count(1)
    monkeypatch.setattr(accesos, "momento",
                        lambda: (inicio + timedelta(milliseconds=next(paso))).isoformat(timespec="milliseconds"))
    antes = accesos.momento()
    us.cambiar(esc.a, "carla", niveles={"expedientes": 1, "horas": 1}, quien="david")
    comp = mapa.nombre("horas", esc.e1)
    assert accesos.podia_editar(esc.a, "carla", comp, antes) is None
    assert "edición" in accesos.podia_editar(esc.a, "carla", comp, accesos.momento())
    assert "asignado" in accesos.podia_editar(esc.a, "carla", mapa.nombre("horas", esc.e2), antes)
    assert accesos.podia_editar(esc.a, "carla", "mod:contabilidad", antes)
    periodos = esc.a.execute("SELECT * FROM accesos_periodos WHERE usuario_id = 'carla' ORDER BY desde").fetchall()
    assert len(periodos) >= 2 and periodos[-1]["hasta"] is None
    assert json.loads(periodos[-1]["niveles"]) == {"expedientes": 1, "horas": 1}


def test_migracion_m40(tmp_path, monkeypatch):
    from cerengest import esquema

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 39)
    con, _ = entidad.crear_entidad(tmp_path, "m40", "M40", "comunidad_bienes")
    us.crear(con, "david", "David", "socio")
    con.execute("INSERT INTO usuarios (id, nombre, creado, perfil, alcance, activo) VALUES"
                " ('carla', 'Carla', 'x', 'colaborador', 'asignados', 1)")
    con.execute("INSERT INTO usuario_permisos (usuario_id, modulo, nivel) VALUES ('carla', 'horas', 2)")
    sync.vincular(con, tmp_path / "Dropbox", "david")
    con.execute("INSERT INTO sync_avisos (momento, clase, texto) VALUES ('x', 'reloj', 'aviso de antes')")
    versiones = con.execute("SELECT count(*) FROM sync_versiones").fetchone()[0]
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    esquema.migrar(con)
    assert con.execute("SELECT activo FROM dispositivos").fetchone()[0] == 1
    periodos = {f["usuario_id"]: f for f in con.execute("SELECT * FROM accesos_periodos")}
    assert set(periodos) == {"david", "carla"} and periodos["carla"]["expedientes"] == "[]"
    assert json.loads(periodos["carla"]["niveles"]) == {"horas": 2}
    assert con.execute("SELECT texto FROM sync_avisos").fetchone()[0] == "aviso de antes"
    # el orden de llegada de las versiones sigue contando desde las que ya había
    con.execute("INSERT INTO sync_versiones (tabla, pk, columna, hlc) VALUES ('t', 'p', 'c', 'h')")
    assert con.execute("SELECT orden FROM sync_versiones WHERE tabla = 't'").fetchone()[0] == versiones + 1
    # la captura de cambios ignora las tablas locales nuevas
    assert con.execute("SELECT count(*) FROM sync_cambios WHERE tabla LIKE 'sync_%'").fetchone()[0] == 0
    con.close()


def test_agenda_en_la_copia_del_colaborador(esc):
    """P17: a C le llegan las anotaciones de su expediente y los festivos; no las generales ni las de E2."""
    from datetime import date

    from cerengest import agenda
    from cerengest import agenda_anotaciones as an
    from cerengest import personas

    socio = agenda.contexto(esc.a, "david")
    an.guardar(esc.a, {"titulo": "Visita con Carla", "fecha": "2026-06-10", "expediente_id": esc.e1,
                       "participantes": [esc.persona]}, socio)
    an.guardar(esc.a, {"titulo": "Reunión del estudio", "fecha": "2026-06-10"}, socio)
    an.guardar(esc.a, {"titulo": "Obra de E2", "fecha": "2026-06-10", "expediente_id": esc.e2}, socio)
    personas.anadir_festivo(esc.a, "2026-06-11", "Fiesta local")
    exp.cambiar_planificacion(esc.a, esc.e1, fecha_entrega="2026-06-12")
    esc.sinc(esc.a)
    c = esc.aprobar_y_crear()
    esc.todos()
    assert [f[0] for f in c.execute("SELECT titulo FROM agenda_eventos")] == ["Visita con Carla"]
    assert _cuenta(c, "agenda_participantes") == 1
    lista = agenda.eventos(c, date(2026, 6, 1), date(2026, 6, 30), "carla")
    assert [(ev.fecha, ev.clase) for ev in lista] == [("2026-06-10", "reunion"), ("2026-06-11", "festivo"),
                                                       ("2026-06-12", "entrega")]
    # los socios cambian la anotación y a C le llega el cambio
    id_a = esc.a.execute("SELECT id FROM agenda_eventos WHERE titulo = 'Visita con Carla'").fetchone()[0]
    an.guardar(esc.a, {"titulo": "Visita con Carla (cambiada)", "fecha": "2026-06-15", "expediente_id": esc.e1,
                       "participantes": [esc.persona]}, socio, id_a)
    esc.todos()
    assert c.execute("SELECT titulo, fecha FROM agenda_eventos").fetchone()[:] == ("Visita con Carla (cambiada)",
                                                                                   "2026-06-15")


def test_expediente_cambiado_antes_de_darselo(esc):
    """P6 (encontrado en P17): el reenvío de una fila cuyos campos tienen sellos distintos la crea entera en C."""
    exp.cambiar_planificacion(esc.a, esc.e1, fecha_entrega="2026-06-12")     # «modificado» con un sello más nuevo
    esc.sinc(esc.a)
    c = esc.aprobar_y_crear()
    esc.todos()
    fila = c.execute("SELECT codigo, fecha_entrega, modificado FROM expedientes").fetchone()
    assert fila["codigo"] == "E26_001" and fila["fecha_entrega"] == "2026-06-12" and fila["modificado"]
