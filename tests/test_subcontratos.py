"""P18, tarea 6: subcontratos y pedidos (M71). Importes al céntimo."""

from decimal import Decimal

import pytest

from cerengest import subcontratos as sc
from cerengest import expedientes as exp
from cerengest import operaciones as op
from cerengest import terceros as ter
from cerengest import usuarios as us
from cerengest.bd import transaccion
from cerengest.terceros import DatoInvalido
from cerengest.web import crear_app
from test_permisos import _token, como


@pytest.fixture
def estudio(con):
    op.nuevo_banco(con, "Arquia")
    calculista = ter.crear_tercero(con, nombre="Calculista Prueba", es_proveedor=1)
    topografo = ter.crear_tercero(con, nombre="Topógrafo Prueba", es_proveedor=1)
    e1 = exp.crear_expediente(con, "E26_001", "Vivienda", estado="encargo")
    e2 = exp.crear_expediente(con, "E26_002", "Otra", estado="encargo")
    with transaccion(con):
        con.execute("""INSERT INTO presupuestos (id, expediente_id, version, fecha, estado, entrada, resultado,
                       horas_total, base_cent, iva_cent, total_cent, creado, modificado)
                       VALUES ('p1', ?, 1, '2026-01-01', 'aceptado', '{"externalizado": "2000"}', '{"base": "20000"}',
                       100, 2000000, 0, 0, 'x', 'x')""", (e1,))
    return {"con": con, "e1": e1, "e2": e2, "calculista": calculista, "topografo": topografo}


def _factura(con, tercero, expediente, base, numero):
    total = (Decimal(base) * Decimal("1.21")).quantize(Decimal("0.01"))
    return op.apuntar(con, "gasto_factura", {"fecha": "2026-03-12", "tercero": tercero, "numero": numero,
                                             "total": str(total), "iva_pct": "21", "tipo_gasto": "623",
                                             "banco": "pendiente", "concepto": "Cálculo", "expediente": expediente})


def test_migracion_m71(tmp_path, monkeypatch):
    from cerengest import entidad, esquema
    from cerengest import sincronizacion as sync
    from cerengest import sync_mapa as mapa

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 70)
    con, _ = entidad.crear_entidad(tmp_path, "m71", "M71", "comunidad_bienes")
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    assert esquema.migrar(con) >= 71
    for tabla in ("subcontratos", "subcontrato_gastos"):
        assert tabla in sync.tablas_sincronizadas(con)
        assert mapa.sitio(tabla).modulo == "honorarios"
    con.close()


def test_subcontrato_con_dos_facturas_y_aviso_al_pasarse(estudio):
    """Contratado 1.500 €. Primera factura de 1.000 € de base: queda 500 €. Segunda de 600 €: se pasa en 100 € y
    avisa. El 15 % de los honorarios (10.000 €... no: 1.500 / 20.000 = 7,5 %)."""
    con, e1, calc = estudio["con"], estudio["e1"], estudio["calculista"]
    id_s = sc.crear(con, e1, calc, "Cálculo de estructura", "1.500,00", fecha="2026-02-01", estado="contratado",
                    forma_pago="A la entrega del trabajo")
    f1 = _factura(con, calc, e1, "1000", "C-1")
    assert sc.al_apuntar(con, f1) == ["Factura ligada al subcontrato «Cálculo de estructura» (se desliga desde el "
                                      "expediente)."]
    d = sc.de_expediente(con, e1)
    fila = d["filas"][0]
    assert (fila["facturado"], fila["queda"], fila["pasado"]) == (100000, 50000, False)
    f2 = _factura(con, calc, e1, "600", "C-2")
    avisos = sc.al_apuntar(con, f2)
    assert len(avisos) == 2 and "más de lo contratado" in avisos[1] and "1.600,00" in avisos[1]
    d = sc.de_expediente(con, e1)
    fila = d["filas"][0]
    assert (fila["facturado"], fila["queda"], fila["pasado"]) == (160000, -10000, True)
    assert [f["base"] for f in fila["facturas"]] == [100000, 60000]
    assert (d["contratado"], d["externalizado"], d["honorarios"], str(d["pct_honorarios"])) == (
        150000, 200000, 2000000, "7.5")
    # deshacer una factura la quita de lo facturado
    op.deshacer(con, f2)
    assert sc.facturado(con, id_s) == 100000


def test_ligar_a_mano_y_errores(estudio):
    con, e1, e2, calc, topo = (estudio[k] for k in ("con", "e1", "e2", "calculista", "topografo"))
    a = sc.crear(con, e1, calc, "Estructura", "1000")
    b = sc.crear(con, e1, calc, "Instalaciones", "800")
    f = _factura(con, calc, e1, "500", "C-1")
    assert "varios subcontratos" in sc.al_apuntar(con, f)[0]          # con dos, no se liga solo
    assert [o["id"] for o in sc.candidatas(con, b)] == [f]
    sc.ligar(con, b, f)
    assert sc.candidatas(con, a) == [] and sc.facturado(con, b) == 50000
    with pytest.raises(DatoInvalido, match="ya está ligada"):
        sc.ligar(con, a, f)
    otra = _factura(con, topo, e1, "100", "T-1")
    with pytest.raises(DatoInvalido, match="otro proveedor"):
        sc.ligar(con, a, otra)
    de_otro_exp = _factura(con, calc, e2, "100", "C-9")
    with pytest.raises(DatoInvalido, match="otro expediente"):
        sc.ligar(con, a, de_otro_exp)
    assert sc.al_apuntar(con, otra) == []                             # sin subcontrato: nada
    with pytest.raises(DatoInvalido, match="desliga antes"):
        sc.cambiar_estado(con, b, "anulado")
    ligado = sc.facturas(con, b)[0]["ligado"]
    sc.desligar(con, ligado)
    sc.cambiar_estado(con, b, "anulado")
    with pytest.raises(DatoInvalido, match="anulado"):
        sc.ligar(con, b, f)
    with pytest.raises(Exception, match="no se borran"):
        with transaccion(con):
            con.execute("DELETE FROM subcontratos WHERE id = ?", (b,))
    for args, campo in [((e1, "", "x", "100"), "tercero_id"), ((e1, calc, " ", "100"), "concepto"),
                        ((e1, calc, "x", ""), "importe"), ((e1, calc, "x", "0"), "importe"),
                        ((e1, calc, "x", "12,345"), "importe")]:
        with pytest.raises(DatoInvalido) as ex:
            sc.crear(con, *args)
        assert ex.value.campo == campo


def test_hoja_de_pedido_rellena_su_plantilla(estudio, tmp_path):
    from docx import Document

    from cerengest import documentos as docs
    from cerengest.plantillas_ejemplo import crear_si_faltan

    con, calc = estudio["con"], estudio["calculista"]
    e1 = estudio["e2"]                          # (el otro tiene un presupuesto de prueba incompleto)
    crear_si_faltan(tmp_path / "plantillas")
    assert docs.PLANTILLA_PEDIDO not in [p.name for p in docs.plantillas_disponibles(tmp_path / "plantillas")]
    id_s = sc.crear(con, e1, calc, "Cálculo de estructura", "1.500", forma_pago="A la entrega del trabajo",
                    nota="Incluye visita a obra")
    archivos = docs.generar(con, tmp_path / "plantillas" / docs.PLANTILLA_PEDIDO, e1, tmp_path / "salida", pdf=False,
                            id_subcontrato=id_s)
    texto = "\n".join(p.text for p in Document(archivos[0]).paragraphs)
    for trozo in ("Calculista Prueba", "Cálculo de estructura", "1.500,00 € más el IVA", "A la entrega del trabajo",
                  "Incluye visita a obra", "E26_002"):
        assert trozo in texto, trozo
    assert archivos[0].name.startswith("E26_002_pedido_Calculista_Prueba")
    with pytest.raises(DatoInvalido, match="no es de este expediente"):
        docs.generar(con, tmp_path / "plantillas" / docs.PLANTILLA_PEDIDO,
                     exp.crear_expediente(con, "E26_003", "Una tercera"), tmp_path / "salida",
                     pdf=False, id_subcontrato=id_s)


# --- Pantallas y permisos -------------------------------------------------------------------------------------------

@pytest.fixture
def web(tmp_path, copia_demo, entrar):
    con, rec = copia_demo(tmp_path)
    app = crear_app(con, rec, carpeta_recibidos=tmp_path / "recibidos")
    yield app, con
    con.close()


def test_pantalla_alta_y_aviso_al_apuntar_la_factura(web, entrar):
    app, con = web
    c = entrar(app)
    e1 = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_001'").fetchone()[0]
    prov = ter.crear_tercero(con, nombre="Colaborador de la pantalla", es_proveedor=1)
    url = f"/expedientes/{e1}?bloque=presupuestos"
    assert "Subcontratos y pedidos" in c.get(url).get_data(as_text=True)
    t = _token(c, url)
    r = c.post(f"/expedientes/{e1}/subcontratos", data={"_token": t, "tercero_id": prov, "concepto": "Topografía",
                                                         "importe": "300", "estado": "contratado"})
    assert r.status_code == 302
    id_s = con.execute("SELECT id FROM subcontratos WHERE concepto = 'Topografía'").fetchone()[0]
    r = c.post("/contabilidad/operacion/gasto_factura",
               data={"_token": t, "accion": "apuntar", "fecha": "2026-03-12", "tercero": prov, "numero": "TP-1",
                     "total": "484", "iva_pct": "21", "tipo_gasto": "623", "banco": "pendiente",
                     "concepto": "Levantamiento", "expediente": e1}, follow_redirects=True)
    html = r.get_data(as_text=True)
    assert "Factura ligada al subcontrato" in html and "más de lo contratado" in html
    assert sc.facturado(con, id_s) == 40000
    r = c.post(f"/subcontratos/{id_s}", data={"_token": t, "accion": "estado_terminado"})
    assert r.status_code == 302 and sc.obtener(con, id_s)["estado"] == "terminado"
    assert c.post(f"/subcontratos/{id_s}", data={"_token": t, "accion": "desligar", "ligado": "no"}).status_code == 404


def test_un_colaborador_no_ve_produccion_ni_subcontratos(web, entrar):
    """Criterio de aceptación (con test_tareas): ve y mueve las tareas de su expediente, pero no la producción ni los
    subcontratos."""
    from cerengest import tareas

    app, con = web
    e1 = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_001'").fetchone()[0]
    prov = ter.crear_tercero(con, nombre="Colaborador", es_proveedor=1)
    id_s = sc.crear(con, e1, prov, "Estructura", "100")
    us.crear(con, "colab", "Colaborador", "colaborador")
    us.asignar_expediente(con, "colab", e1)
    id_t = tareas.crear(con, "Suya", expediente_id=e1)
    c = como(app, entrar, "colab")
    assert c.get("/encargos/tareas").status_code == 200
    t = _token(c, f"/encargos/tarea/{id_t}")
    assert c.post(f"/encargos/tarea/{id_t}", data={"_token": t, "accion": "mover", "estado": "en_curso"}).status_code == 302
    assert c.get("/contabilidad/produccion").status_code == 403
    assert c.get("/contabilidad/produccion/informe").status_code == 403
    assert c.post(f"/subcontratos/{id_s}", data={"_token": t, "accion": "estado_contratado"}).status_code == 403
    assert "Subcontratos y pedidos" not in c.get(f"/expedientes/{e1}").get_data(as_text=True)


def test_la_misma_factura_ligada_en_dos_equipos_da_la_misma_fila(estudio):
    """Repaso de noviembre (M2): el enlace lleva un id fijo por factura; ligada en dos equipos sin conexión, al
    sincronizar es la misma fila (gana la última) y no choca con «una factura, un subcontrato»."""
    from cerengest.bd import id_fijo

    con, e1, calc = estudio["con"], estudio["e1"], estudio["calculista"]
    a = sc.crear(con, e1, calc, "Estructura", "1000")
    f = _factura(con, calc, e1, "500", "C-1")
    sc.ligar(con, a, f)
    assert con.execute("SELECT id FROM subcontrato_gastos").fetchone()[0] == id_fijo("subcontrato_gasto", f)
    sc.desligar(con, id_fijo("subcontrato_gasto", f))
    sc.ligar(con, a, f)                                               # se puede volver a ligar
    assert sc.facturado(con, a) == 50000
