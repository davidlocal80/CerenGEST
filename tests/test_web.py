"""Recorre las pantallas con la entidad de demostración (sin navegador)."""

import json
import re
from datetime import date
from decimal import Decimal as D

import pytest

from cerengest.web import crear_app


@pytest.fixture
def cliente(tmp_path, copia_demo, entrar):
    con, recuperacion = copia_demo(tmp_path)
    app = crear_app(con, recuperacion, carpeta_recibidos=tmp_path / "recibidos")
    c = entrar(app)
    yield c, con
    con.close()


def _token(html: str) -> str:
    return re.search(r'name="_token" value="([^"]+)"', html).group(1)


def _get(c, url):
    r = c.get(url, headers={"Host": "127.0.0.1"})
    assert r.status_code == 200, (url, r.status_code, r.get_data(as_text=True)[:500])
    return r.get_data(as_text=True)


SCRIPT_EN_LINEA = re.compile(r"<script(?![^>]*\bsrc=)[^>]*>", re.I)
MANEJADOR_EN_LINEA = re.compile(r"<[^>]*\son[a-z]+\s*=[^>]*>", re.I)


def _get_seguro(c, url):
    """Como _get, y además comprueba las cabeceras de seguridad y que no haya JavaScript en la página."""
    r = c.get(url, headers={"Host": "127.0.0.1"})
    assert r.status_code == 200, (url, r.status_code)
    csp = r.headers.get("Content-Security-Policy", "")
    assert "script-src 'self'" in csp and "frame-ancestors 'none'" in csp and "object-src 'none'" in csp, url
    assert r.headers["X-Content-Type-Options"] == "nosniff" and r.headers["X-Frame-Options"] == "DENY", url
    assert r.headers["Referrer-Policy"] == "same-origin" and r.headers["Cache-Control"] == "no-store", url
    html = r.get_data(as_text=True)
    assert not SCRIPT_EN_LINEA.search(html), (url, SCRIPT_EN_LINEA.search(html).group(0))
    assert not MANEJADOR_EN_LINEA.search(html), (url, MANEJADOR_EN_LINEA.search(html).group(0)[:200])
    return html


def test_todas_las_pantallas(cliente):
    c, con = cliente
    _get = _get_seguro
    for url in ["/", "/terceros", "/personas", "/personas?anio=2027", "/expedientes", "/contabilidad", "/contabilidad/resumen", "/contabilidad/resumen?anio=2025", "/ayuda/importacion", "/ayuda/paneles", "/presupuestos",
                "/calculadora", "/calculadora?tipo=PROYECTO_DO", "/horas", "/encargos/tareas", "/encargos/tareas?vista=lista&mias=1", "/encargos/semana", "/encargos/semana?semana=2026-12-31", "/agenda/ausencias", "/agenda/ausencias?anio=2025", "/contabilidad/produccion", "/contabilidad/produccion?mes=2026-01", "/contabilidad/produccion/informe", "/contabilidad/produccion/informe?desde=2025-01&hasta=2026-12", "/calibracion", "/estudio", "/costes-obras", "/contabilidad/diario", "/contabilidad/libros", "/contabilidad/remesas", "/contabilidad/cobros", "/contabilidad/pagos", "/contabilidad/prevision", "/contabilidad/presupuesto", "/personal", "/configuracion/proteccion-datos", "/contabilidad/libros?cuenta=572",
                "/contabilidad/internacional", "/contabilidad/bancos", "/contabilidad/bancos?estado=", "/contabilidad/facturas/extension",
                "/contabilidad/iva?libro=recibidas", "/contabilidad/modelos", "/contabilidad/modelos/303/2026/2T",
                "/contabilidad/modelos/111/2026/2T", "/contabilidad/modelos/349/2026/2T", "/contabilidad/modelos/390/2026/0A", "/contabilidad/modelos/190/2026/0A", "/contabilidad/modelos/184/2026/0A", "/contabilidad/modelos/347/2026/0A", "/contabilidad/bolsas", "/configuracion/plan-de-cuentas",
                "/usuarios", "/usuarios/david", "/actividad", "/actividad?usuario=david&tabla=terceros", "/mi-contrasena",
                "/sincronizacion", "/tareas-del-anio", "/ayuda/gestion", "/ayuda/configuracion", "/usuarios/equipos", "/copias", "/agenda", "/agenda/hoja", "/agenda?vista=semana",
                "/agenda?vista=lista", "/agenda?vista=dia", "/agenda?vista=semanas2", "/agenda?vista=semanas4",
                "/agenda?vista=trimestre", "/agenda?vista=anio", "/agenda?vista=trimestre&fecha=2026-12-31", "/agenda?vista=mes&fecha=2026-02-10",
                "/agenda?vista=lista&desde=2026-01-01&hasta=2026-12-31", "/agenda/anotacion/nueva",
                "/contabilidad/modelos/calendario/2026", "/correos", "/correos?dias=30", "/fotos", "/whatsapp", "/movil", "/encargos/visitas-movil", "/horas/movil", "/horas/movil?mes=2026-10", "/encargos", "/encargos/plazos", "/encargos/obras", "/encargos/rc", "/encargos/rc?anio=2026",
                "/panel", "/ayuda/paneles", "/panel/rentabilidad", "/panel/rentabilidad?estado=terminados",
                "/panel/comercial", "/panel/comercial?anio=2026", "/panel/comercial?anio=2019", "/panel/informes",
                "/panel/pantalla", "/panel/pantalla?cifras=1",
                "/contabilidad/modelos/imputaciones", "/contabilidad/modelos/imputaciones?anio=2025",
                "/claude", "/claude?estado=confirmada", "/claude?estado=descartada", "/claude?lecturas=1", "/ayuda/claude",
                "/oportunidades", "/oportunidades/perdidas", "/oportunidades/perdidas?anio=2026", "/terceros?tipo=posibles", "/curriculum", "/curriculum?orden=pem&tipo_cliente=particular&desde=2020", "/panel/preguntar"]:
        _get(c, url)
    for (id_e,) in con.execute("SELECT id FROM expedientes"):
        for b in ("datos", "seguimiento", "presupuestos", "planificacion"):
            _get(c, f"/expedientes/{id_e}?bloque={b}")
        _get(c, f"/expedientes/{id_e}/presupuesto/nuevo")
        _get(c, f"/entregas/{id_e}")
        _get(c, f"/encargos/{id_e}/diario")
        _get(c, f"/encargos/{id_e}/libro")
        _get(c, f"/expedientes/{id_e}/informe-cliente")
    for (id_p,) in con.execute("SELECT id FROM presupuestos"):
        _get(c, f"/presupuestos/{id_p}")
    for (id_f,) in con.execute("SELECT id FROM operaciones WHERE tipo = 'factura_emitida' AND estado = 'activa'"):
        _get(c, f"/contabilidad/facturas/{id_f}/facturae")
        _get(c, f"/contabilidad/facturas/rectificar/{id_f}")               # P23
    from cerengest.demo import completar_demo_p23, completar_demo_p26

    completar_demo_p23(con)
    id_e = completar_demo_p26(con)                                        # P26: nómina por cantidades
    _get(c, f"/personal/{id_e}")
    _get(c, f"/personal/{id_e}/nomina?mes=2026-03&horas_extra_h=6&km=120&dietas_media=2&horas_compensadas_h=1"
            "&dietas_completa=1&a_mano_teletrabajo=10&motivo_teletrabajo=acuerdo")
    _get(c, "/personal/tablas?convenio=oficinas_sa&anio=2026")
    _get(c, "/agenda/ausencias")
    for (id_p,) in con.execute("SELECT id FROM personas_equipo"):
        _get(c, f"/agenda/ausencias?persona={id_p}")
    for url in ("/contabilidad/facturas", "/contabilidad/facturas/registro",
                "/contabilidad/facturas/registro?comprobar=1&anio=2025"):
        _get(c, url)
    for (id_p,) in con.execute("SELECT id FROM proformas WHERE estado = 'emitida'"):
        _get(c, f"/contabilidad/facturas/expedir/{id_p}")
    for (id_x,) in con.execute("SELECT id FROM facturas_expedidas"):
        _get(c, f"/contabilidad/facturas/expedida/{id_x}")
    for (id_a,) in con.execute("SELECT id FROM agenda_eventos"):
        _get(c, f"/agenda/anotacion/{id_a}")
    # Lo estático sí se guarda en caché, pero lleva igualmente las demás cabeceras.
    r = c.get("/static/formularios.js", headers={"Host": "127.0.0.1"})
    assert r.status_code == 200 and "no-store" not in r.headers.get("Cache-Control", "")
    assert r.headers["X-Content-Type-Options"] == "nosniff"


def test_modelos_con_comuneros_y_perceptores(cliente):
    """Las tablas de registros de cada modelo (comuneros del 184, perceptores del 190) se pintan."""
    from cerengest import operaciones as op

    c, con = cliente
    socios = op.bolsas(con, "socio")
    for s in socios:
        op.cambiar_bolsa(con, s["codigo"], participacion=str(100 / len(socios)))
    if not socios:
        op.nuevo_socio(con, "Socio", 100)
    html = _get(c, "/contabilidad/modelos/184/2026/0A")
    assert "Comuneros" in html
    _get(c, "/contabilidad/modelos?anio=2026")
    cliente = con.execute("SELECT id FROM terceros WHERE es_cliente = 1 LIMIT 1").fetchone()[0]
    op.apuntar(con, "factura_emitida", {"fecha": "2026-03-01", "numero": "F26_900", "tercero": cliente,
                                        "concepto": "Proyecto", "base": "5000", "iva_pct": "21", "ret_pct": "0"})
    assert "Declarados" in _get(c, "/contabilidad/modelos/347/2026/0A")


def test_modelo_presentado_y_abierto_para_rectificar(cliente):
    from cerengest import documentos as docs
    from cerengest import modelos as md
    from cerengest import operaciones as op

    c, con = cliente
    docs.guardar_datos_estudio(con, nif="E12345674")
    cliente_id = con.execute("SELECT id FROM terceros WHERE es_cliente = 1 LIMIT 1").fetchone()[0]
    op.apuntar(con, "factura_emitida", {"fecha": "2026-04-10", "numero": "F26_901", "tercero": cliente_id,
                                        "concepto": "Proyecto", "base": "1000", "iva_pct": "21", "ret_pct": "0"})
    id_p = md.autorizar(con, "303", 2026, "2T", "I")
    assert "Descargar el fichero" in _get(c, "/contabilidad/modelos/303/2026/2T")
    md.registrar_presentacion(con, id_p, "3030000000099", "2026-07-15")
    assert "Abrir para rectificar" in _get(c, "/contabilidad/modelos/303/2026/2T")
    md.abrir_rectificacion(con, id_p, "Prueba")
    html = _get(c, "/contabilidad/modelos/303/2026/2T")
    assert "Abierto para rectificar" in html and "Cancelar la rectificación" in html
    assert "abierto para rectificar" in _get(c, "/contabilidad/modelos?anio=2026")


def test_aviso_de_presupuesto_sin_respuesta(cliente):
    c, _ = cliente
    assert "sin respuesta" in _get(c, "/")


def test_otro_host_rechazado(cliente):
    c, _ = cliente
    assert c.get("/", headers={"Host": "malo.example.com"}).status_code == 403


def test_presupuesto_desde_la_pantalla(cliente):
    """Presupuesto por tareas: salen marcadas las que sugiere el tipo; cada una con su cantidad."""
    from cerengest import calculadora as calc

    c, con = cliente
    cfg = calc.cargar_config(con, date.today().year)
    id_e = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_003'").fetchone()[0]
    html = _get(c, f"/expedientes/{id_e}/presupuesto/nuevo?tipo=IEE_ITE&modo=tareas")
    token = _token(html)
    claves = re.search(r'name="_tareas" value="([^"]*)"', html).group(1).split(",")
    marcadas = re.findall(r'name="t_incluir:([^"]+)" value="1" checked', html)
    assert set(marcadas) == set(cfg.tipos["IEE_ITE"].sugeridas) and set(marcadas) <= set(claves)
    cantidad = {"viviendas + locales": "10", "m²": "1.400"}
    datos = {"_token": token, "modo": "tareas", "tipo": "IEE_ITE", "km_ida": "120", "_tareas": ",".join(claves)}
    for k in marcadas:
        datos[f"t_incluir:{k}"] = "1"
        datos[f"t_cantidad:{k}"] = cantidad.get(cfg.catalogo[k].unidad, "")
    r = c.post(f"/expedientes/{id_e}/presupuesto", headers={"Host": "127.0.0.1"}, data=datos)
    assert r.status_code == 302
    id_p = r.headers["Location"].rsplit("/", 1)[1]
    p = con.execute("SELECT * FROM presupuestos WHERE id = ?", (id_p,)).fetchone()
    esperado = calc.calcular(cfg, calc.Entrada(tipo="IEE_ITE", km_ida=D(120), tareas=[
        calc.tarea_de_catalogo(cfg.catalogo[k], D(cantidad.get(cfg.catalogo[k].unidad, "0").replace(".", "")))
        for k in marcadas]))
    assert p["horas_total"] == pytest.approx(float(esperado.total_horas))
    assert p["base_cent"] == calc.centimos(esperado.base)

    # Quitar una tarea, corregir otra a mano y añadir una línea libre
    html = _get(c, f"/presupuestos/{id_p}")
    quitada, corregida = marcadas[0], marcadas[1]
    datos.update({"libre_nombre:1": "Planos de patologías", "libre_horas:1": "5", f"t_horas:{corregida}": "7"})
    del datos[f"t_incluir:{quitada}"]
    c.post(f"/presupuestos/{id_p}/recalcular", headers={"Host": "127.0.0.1"}, data=datos)
    p = con.execute("SELECT * FROM presupuestos WHERE id = ?", (id_p,)).fetchone()
    lineas = {l["tarea"]: float(l["horas_finales"]) for l in json.loads(p["resultado"])["lineas"]}
    assert cfg.catalogo[quitada].nombre not in lineas and lineas["Planos de patologías"] == 5
    assert lineas[cfg.catalogo[corregida].nombre] == 7
    html = _get(c, f"/presupuestos/{id_p}")
    assert f'name="t_incluir:{quitada}" value="1" checked' not in html
    assert f'name="t_incluir:{corregida}" value="1" checked' in html

    for accion in ("enviar", "aceptar"):
        assert c.post(f"/presupuestos/{id_p}/{accion}", headers={"Host": "127.0.0.1"},
                      data={"_token": token}).status_code == 302
    assert con.execute("SELECT estado FROM expedientes WHERE id = ?", (id_e,)).fetchone()[0] == "encargo"


def test_sin_token_rechazado(cliente):
    c, con = cliente
    id_e = con.execute("SELECT id FROM expedientes LIMIT 1").fetchone()[0]
    r = c.post(f"/expedientes/{id_e}/presupuesto", headers={"Host": "127.0.0.1"}, data={"tipo": "IEE_ITE"})
    assert r.status_code == 403


def test_editar_catalogo_y_precios(cliente):
    c, con = cliente
    html = _get(c, "/calculadora?tipo=INFORME")
    assert 'id="catalogo"' in html and "Factor de actualización" in html
    token = _token(html)
    c.post("/calculadora/tarea", headers={"Host": "127.0.0.1"}, data={
        "_token": token, "categoria": "INFORMES", "nombre": "Fotografías", "unidad": "fotos",
        "horas_fijas": "1,5", "horas_unidad": "0,1"})
    fila = con.execute("SELECT * FROM catalogo_tareas WHERE nombre = 'Fotografías'").fetchone()
    assert (fila["horas_fijas"], fila["horas_unidad"], fila["unidad"], fila["categoria"]) == (1.5, 0.1, "fotos", "INFORMES")
    c.post("/calculadora/tarea", headers={"Host": "127.0.0.1"}, data={"_token": token, "id": fila["id"], "quitar": "1"})
    assert con.execute("SELECT activo FROM catalogo_tareas WHERE id = ?", (fila["id"],)).fetchone()[0] == 0
    # precios del año junto al factor
    c.post("/calculadora/parametros", headers={"Host": "127.0.0.1"}, data={
        "_token": token, "anio": "2027", "tarifa_manual": "55", "factor_actualizacion": "1,05",
        "precio_tipo": "CEE_PISO", "precio_fijo:CEE_PISO": "130", "precio_unidad:CEE_PISO": ""})
    from cerengest import calculadora as calc

    cfg = calc.cargar_config(con, 2027)
    assert (cfg.p["tarifa_manual"], cfg.factor, cfg.tipos["CEE_PISO"].precio_fijo) == (55, D("1.05"), 130)
    # P26: un solo precio por tipo. Los certificados de vivienda no tienen unidades: ni casilla por unidad ni código
    html = c.get("/calculadora?anio=2027", headers={"Host": "127.0.0.1"}).get_data(as_text=True)
    assert "CEE_PISO: € por unidad" not in html and 'name="precio_unidad:CEE_PISO"' not in html
    assert html.count('name="precio_fijo:CEE_PISO"') == 1
    # un tipo de precio cerrado con unidades lleva su casilla rotulada con ellas, junto al precio fijo
    c.post("/calculadora/tipo", headers={"Host": "127.0.0.1"}, data={
        "_token": token, "codigo": "CEE_BLOQUE", "descripcion": "Certificado energético de edificio",
        "viajes_defecto": "1", "grupo_fases": "TRABAJO", "metodo": "precio", "unidades": "viviendas + locales"})
    c.post("/calculadora/parametros", headers={"Host": "127.0.0.1"}, data={
        "_token": token, "anio": "2027", "precio_tipo": ["CEE_PISO", "CEE_BLOQUE"], "precio_fijo:CEE_PISO": "130",
        "precio_fijo:CEE_BLOQUE": "200", "precio_unidad:CEE_BLOQUE": "15"})
    html = c.get("/calculadora?anio=2027", headers={"Host": "127.0.0.1"}).get_data(as_text=True)
    assert "+ € por cada una (viviendas + locales)" in html and "CEE_BLOQUE:" not in html
    tipos = calc.cargar_config(con, 2027).tipos
    assert (tipos["CEE_BLOQUE"].precio_fijo, tipos["CEE_BLOQUE"].precio_unidad, tipos["CEE_PISO"].precio_fijo) == (
        200, 15, 130)
    # sugerencias de un tipo
    sugerida = next(iter(cfg.catalogo))
    c.post("/calculadora/tipo", headers={"Host": "127.0.0.1"}, data={
        "_token": token, "codigo": "INFORME", "descripcion": "Informe técnico", "viajes_defecto": "2",
        "grupo_fases": "TRABAJO", "metodo": "tareas", "_sugeridas": "1", "sugerida": sugerida})
    assert calc.cargar_config(con, 2027).tipos["INFORME"].sugeridas == [sugerida]


def test_apuntar_horas_desde_la_pantalla(cliente):
    from datetime import date

    c, con = cliente
    token = _token(_get(c, "/horas"))
    persona = con.execute("SELECT id FROM personas_equipo LIMIT 1").fetchone()[0]
    id_e = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_001'").fetchone()[0]
    antes = con.execute("SELECT count(*) FROM partes_horas").fetchone()[0]
    c.post("/horas", headers={"Host": "127.0.0.1"}, data={
        "_token": token, "fecha": date.today().isoformat(), "persona_id": persona, "destino": f"e:{id_e}",
        "tipo": "IMPREVISTO", "horas": "2,5"})
    c.post("/horas", headers={"Host": "127.0.0.1"}, data={
        "_token": token, "fecha": date.today().isoformat(), "persona_id": persona, "destino": "a:FORMACION",
        "horas": "1"})
    assert con.execute("SELECT count(*) FROM partes_horas").fetchone()[0] == antes + 2
    assert "Calibración" in _get(c, "/horas")


def test_generar_documento_desde_el_expediente(tmp_path, copia_demo, entrar):
    from cerengest.plantillas_ejemplo import crear_si_faltan

    con, _ = copia_demo(tmp_path / "datos")
    crear_si_faltan(tmp_path / "plantillas")
    app = crear_app(con, carpeta_plantillas=tmp_path / "plantillas", carpeta_documentos=tmp_path / "docs")
    c = entrar(app)
    id_e = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_002'").fetchone()[0]
    html = _get(c, f"/expedientes/{id_e}")
    assert "hoja_encargo.docx" in html
    r = c.post(f"/expedientes/{id_e}/documento", headers={"Host": "127.0.0.1"},
               data={"_token": _token(html), "plantilla": "hoja_encargo.docx"})
    assert r.status_code == 302
    assert list((tmp_path / "docs" / "E26_002").glob("*.docx"))
    assert c.post(f"/expedientes/{id_e}/documento", headers={"Host": "127.0.0.1"},
                  data={"_token": _token(html), "plantilla": "../secreto.docx"}).status_code == 404
    con.close()


def _filas(*filas):
    """Campos del formulario de «Superficies y usos» (P3C)."""
    datos = {"s_n": str(len(filas))}
    for i, (tipologia, clase, m2) in enumerate(filas):
        datos.update({f"s_tipologia:{i}": tipologia, f"s_clase:{i}": clase, f"s_intervencion:{i}": "obra_nueva",
                      f"s_m2:{i}": m2})
    return datos


def test_presupuesto_por_superficie_con_importe_definitivo(cliente):
    from cerengest import superficies as sup

    c, con = cliente
    id_e = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_001'").fetchone()[0]
    html = _get(c, f"/expedientes/{id_e}/presupuesto/nuevo")
    assert "Estimación por PEM y superficies" in html and "Superficies y usos" in html and "Estimación del PEM" in html
    assert "uso_tip:0" not in html and "tipologia_alta" not in html          # ya no se piden aquí
    token = _token(html)
    datos = {"_token": token, "modo": "superficie", "tipo": "PROYECTO_DO", "km_ida": "15", "fuente_horas": "baja",
             **_filas(("VIV_UNI_AISLADA", "distribuida", "176,4"), ("VIV_UNI_AISLADA", "garaje", "20"))}
    r = c.post(f"/expedientes/{id_e}/presupuesto", headers={"Host": "127.0.0.1"}, data=datos)
    assert r.status_code == 302
    # las superficies cambiadas en el presupuesto quedan en el expediente
    assert [(f.clase, f.m2) for f in sup.filas(con, id_e)] == [("distribuida", D("176.4")), ("garaje", 20)]
    id_p = r.headers["Location"].rsplit("/", 1)[1]
    entrada = json.loads(con.execute("SELECT entrada FROM presupuestos WHERE id = ?", (id_p,)).fetchone()[0])
    assert entrada["tipologia_alta"] == "Unifamiliar aislada" and entrada["usos"][1]["uso"] == "Aparcamiento"
    from cerengest import expedientes as exp
    assert D(exp.ficha(con, id_e)["obra.pem"]) == D(entrada["pem"])   # PEM estimado, en la ficha
    html = _get(c, f"/presupuestos/{id_p}")
    assert "Estimación alta" in html and "Estimación baja" in html and "PEM estimado" in html
    c.post(f"/presupuestos/{id_p}/recalcular", headers={"Host": "127.0.0.1"},
           data={**datos, "fuente_horas": "propias", "horas_propias": "300", "importe_definitivo": "16.500"})
    p = con.execute("SELECT * FROM presupuestos WHERE id = ?", (id_p,)).fetchone()
    assert p["base_cent"] == 1650000
    assert "Ajuste al importe definitivo" in _get(c, f"/presupuestos/{id_p}")


def test_pem_dentro_del_presupuesto_y_comparacion_con_el_colegio(cliente):
    from cerengest import expedientes as exp
    from cerengest import superficies as sup

    c, con = cliente
    id_e = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_001'").fetchone()[0]
    exp.fijar_dato(con, id_e, "emplazamiento.municipio", "Villacastín")
    exp.fijar_dato(con, id_e, "emplazamiento.provincia", "Segovia")
    html = _get(c, f"/expedientes/{id_e}/presupuesto/nuevo")
    datos = {"_token": _token(html), "modo": "superficie", "tipo": "PROYECTO_DO", "fuente_horas": "baja",
             "accion": "calcular", "calidad": "media", "pem_modulo:0": "1.700",
             **_filas(("VIV_UNI_AISLADA", "distribuida", "182,30"), ("VIV_UNI_AISLADA", "porches", "40"))}
    r = c.post(f"/expedientes/{id_e}/presupuesto", headers={"Host": "127.0.0.1"}, data=datos)
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and "Referencia COACYLE (colegio de la obra)" in html and "Referencia COAL" in html
    # el cálculo de cada colegio y las fuentes de referencia con sus enlaces
    assert "módulo del Catastro 2026 de Villacastin" in html and "Cuadro de estimación de costes" in html
    assert "De dónde salen las referencias" in html and 'href="https://info.cype.com/' in html
    est = sup.estimar_pem(con, sup.filas(con, id_e), date.today().year, "media", {0: D(1700)})
    assert est.lineas[0]["importe"] == D("309910.00") and est.lineas[0]["escrito"]   # 182,30 × 1.700
    assert docs_euros(est.pem) in html
    # la pantalla antigua del PEM lleva a las superficies del expediente
    r = c.get(f"/expedientes/{id_e}/pem", headers={"Host": "127.0.0.1"})
    assert r.status_code == 302 and "#superficies" in r.headers["Location"]


def docs_euros(valor):
    from cerengest import documentos

    return documentos.euros(valor)


def test_apuntar_coste_de_obra(cliente):
    c, con = cliente
    id_e = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_001'").fetchone()[0]
    html = _get(c, f"/costes-obras?expediente={id_e}")
    assert "Costes reales de obras" in html
    c.post("/costes-obras", headers={"Host": "127.0.0.1"}, data={
        "_token": _token(html), "expediente_id": id_e, "fecha": "2025-09", "municipio": "Villacastín",
        "provincia": "Segovia", "tipologia": "VIV_UNI_AISLADA", "calidad": "media", "superficie": "200",
        "importe": "380.800", "tipo_importe": "PEC", "iva_pct": "10", "origen": "adjudicación"})
    assert con.execute("SELECT count(*) FROM obras_coste").fetchone()[0] == 1
    assert "1.600,00 €" in _get(c, "/costes-obras")   # 380.800 / 1,19 / 200


def test_tipo_de_encargo_desplegable(cliente):
    c, con = cliente
    html = _get(c, "/expedientes")
    assert '<option value="ITE_IEE">ITE-IEE</option>' in html
    c.post("/expedientes/nuevo", headers={"Host": "127.0.0.1"}, data={
        "_token": _token(html), "codigo": "E26_050", "titulo": "Certificación BREEAM", "categoria": "BREEAM"})
    id_e, categoria = con.execute("SELECT id, categoria FROM expedientes WHERE codigo = 'E26_050'").fetchone()
    assert categoria == "BREEAM"
    assert "E26_050" in _get(c, "/expedientes?categoria=BREEAM")
    assert "E26_050" not in _get(c, "/expedientes?categoria=CEE")
    html = _get(c, f"/expedientes/{id_e}")
    c.post(f"/expedientes/{id_e}/categoria", headers={"Host": "127.0.0.1"},
           data={"_token": _token(html), "categoria": "CONCURSOS"})
    assert con.execute("SELECT categoria FROM expedientes WHERE id = ?", (id_e,)).fetchone()[0] == "CONCURSOS"
    html = _get(c, "/estudio")
    c.post("/categorias", headers={"Host": "127.0.0.1"}, data={"_token": _token(html), "nueva": "Interiorismo"})
    assert "Interiorismo" in _get(c, "/expedientes")


def test_proforma_desde_hito(cliente):
    c, con = cliente
    id_e = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_002'").fetchone()[0]
    h = con.execute("SELECT id FROM hitos_facturacion WHERE expediente_id = ? AND estado = 'pendiente' ORDER BY orden",
                    (id_e,)).fetchone()[0]
    html = _get(c, f"/expedientes/{id_e}?bloque=presupuestos")
    assert "Facturas proforma" in html and "proforma/nueva" not in html      # P3B: solo desde Facturación
    html = _get(c, f"/expedientes/{id_e}/proforma/nueva")
    assert f'value="{h}"' in html                                          # se elige el hito ahí
    html = _get(c, f"/expedientes/{id_e}/proforma/nueva?hito={h}")
    assert "P26_001" in html
    r = c.post(f"/expedientes/{id_e}/proforma", headers={"Host": "127.0.0.1"}, data={
        "_token": _token(html), "hito_id": h, "fecha": "2026-11-13", "concepto": "Estudio previo",
        "base": "87,00", "iva_pct": "21", "suplidos": ""})
    assert r.headers["Location"].endswith("/contabilidad/facturas")
    p = con.execute("SELECT * FROM proformas").fetchone()
    assert p["total_cent"] == 8700 + 1827
    html = _get(c, f"/expedientes/{id_e}")
    c.post(f"/proformas/{p['id']}", headers={"Host": "127.0.0.1"},
           data={"_token": _token(html), "accion": "factura", "factura": "F26_070"})
    assert con.execute("SELECT estado FROM hitos_facturacion WHERE id = ?", (h,)).fetchone()[0] == "facturado"


def test_contabilidad_para_no_contables(cliente):
    c, con = cliente
    from cerengest import operaciones as op
    from cerengest import persona

    for url in ["/contabilidad", "/contabilidad/movimientos", "/contabilidad/movimientos?bolsa=banco",
                "/contabilidad/diario", "/contabilidad/libros", "/contabilidad/libros?cuenta=572", "/contabilidad/bolsas"] + [f"/contabilidad/operacion/{t}" for t in persona.tipos_operacion(con)]:   # (P15) los de esta entidad
        _get(c, url)
    assert "Banco principal" in _get(c, "/contabilidad/resumen")
    html = _get(c, "/contabilidad")
    assert "¿Qué ha pasado?" in html and "Más operaciones" in html
    id_e = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_001'").fetchone()[0]
    datos = {"_token": _token(html), "fecha": "2026-11-14", "numero": "F26_090", "expediente": id_e,
             "base": "1.000,00", "iva_pct": "21", "ret_pct": "15", "suplidos": "", "tercero": "", "concepto": ""}
    # ver cómo queda: no guarda nada
    r = c.post("/contabilidad/operacion/factura_emitida", headers={"Host": "127.0.0.1"}, data={**datos, "accion": "previa"})
    html = r.get_data(as_text=True)
    assert "Así queda" in html and "nos deben" in html and "1.060,00" in html
    assert con.execute("SELECT count(*) FROM operaciones WHERE referencia = 'F26_090'").fetchone()[0] == 0
    c.post("/contabilidad/operacion/factura_emitida", headers={"Host": "127.0.0.1"}, data={**datos, "accion": "apuntar"})
    id_f = con.execute("SELECT id FROM operaciones WHERE referencia = 'F26_090'").fetchone()[0]
    assert "F26_090" in _get(c, "/contabilidad")
    html = _get(c, "/contabilidad/movimientos?bolsa=clientes")
    assert "nos deben" in html
    c.post(f"/contabilidad/operaciones/{id_f}/deshacer", headers={"Host": "127.0.0.1"},
           data={"_token": _token(html), "motivo": "prueba"})
    assert con.execute("SELECT estado FROM operaciones WHERE id = ?", (id_f,)).fetchone()[0] == "deshecha"
    # bancos y socios
    c.post("/contabilidad/bolsas", headers={"Host": "127.0.0.1"},
           data={"_token": _token(html), "accion": "banco", "nombre": "Arquia"})
    assert "Arquia" in _get(c, "/contabilidad/operacion/traspaso")


def test_asiento_manual_varias_lineas_con_iva_y_retencion(cliente):
    c, con = cliente
    html = _get(c, "/contabilidad/diario")
    assert "Rellenar líneas" in html and 'list="lista-cuentas"' in html
    base = {"_token": _token(html), "fecha": "2026-11-14", "concepto": "Factura de un aparejador"}
    # 1.000 de base + 21 % IVA − 15 % retención = 1.060 a pagar
    lineas = {"cuenta": ["623", "472", "4751", "410"], "debe": ["1.000,00", "210,00", "", ""],
              "haber": ["", "", "150,00", "1.060,00"]}
    c.post("/contabilidad/asiento", headers={"Host": "127.0.0.1"}, data={**base, **lineas})
    a = con.execute("SELECT id FROM asientos WHERE concepto = 'Factura de un aparejador'").fetchone()
    assert a is not None
    filas = con.execute("SELECT cuenta, debe_cent, haber_cent FROM apuntes WHERE asiento_id = ? ORDER BY linea",
                        (a[0],)).fetchall()
    assert [tuple(f) for f in filas] == [("623", 100000, 0), ("472", 21000, 0), ("4751", 0, 15000), ("410", 0, 106000)]
    # descuadrado: no se guarda
    n = con.execute("SELECT count(*) FROM asientos").fetchone()[0]
    r = c.post("/contabilidad/asiento", headers={"Host": "127.0.0.1"}, follow_redirects=True,
               data={**base, "concepto": "mal", "cuenta": ["623", "410"], "debe": ["100", ""], "haber": ["", "90"]})
    assert con.execute("SELECT count(*) FROM asientos").fetchone()[0] == n
    assert "error" in r.get_data(as_text=True)


def test_operaciones_ofrecen_cada_banco_y_socio(cliente):
    c, con = cliente
    from cerengest import operaciones as op

    op.nuevo_banco(con, "Arquia")
    op.nuevo_socio(con, "Miguel", "50")
    for tipo in ("cobro", "provision_tasas", "pago_proveedor", "impuesto_303"):
        html = _get(c, f"/contabilidad/operacion/{tipo}")
        assert "Arquia" in html and "Miguel" in html, tipo
    assert "Lo cobró Miguel directamente" in _get(c, "/contabilidad/operacion/cobro")
    # el socio cobra una factura: se apunta en su cuenta corriente (551x)
    id_e = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_001'").fetchone()[0]
    id_f = op.apuntar(con, "factura_emitida", {"fecha": "2026-11-14", "numero": "F26_091", "expediente": id_e,
                                                 "base": "100", "iva_pct": "21", "ret_pct": "0"})
    plan = op.preparar(con, "cobro", {"fecha": "2026-11-14", "factura": id_f, "banco": "socio_miguel"})
    assert plan.lineas[0].cuenta.startswith("551")


def test_iva_por_tipos_bienes_y_participacion(cliente):
    c, con = cliente
    from cerengest import operaciones as op

    html = _get(c, "/contabilidad/bolsas")
    assert "Participación" in html
    tok = _token(html)
    c.post("/contabilidad/bolsas", headers={"Host": "127.0.0.1"},
           data={"_token": tok, "accion": "socio", "nombre": "Miguel"})
    assert not any(b["nombre"] == "Miguel" for b in op.bolsas(con, "socio"))      # sin participación no se crea
    c.post("/contabilidad/bolsas", headers={"Host": "127.0.0.1"},
           data={"_token": tok, "accion": "socio", "nombre": "Miguel", "participacion": "50"})
    assert any(b["nombre"] == "Miguel" and b["participacion"] == "50" for b in op.bolsas(con, "socio"))
    # gasto con varios tipos de IVA desde el formulario
    html = _get(c, "/contabilidad/operacion/gasto_factura")
    assert "lineas_base" in html
    banco = op.bolsas(con, "banco")[0]["codigo"]
    c.post("/contabilidad/operacion/gasto_factura", headers={"Host": "127.0.0.1"},
           data={"_token": tok, "accion": "apuntar", "fecha": "2026-11-14", "concepto": "Ferretería", "total": "",
                 "iva_pct": "21", "ret_pct": "0", "tipo_gasto": "600", "grupo": "comunes", "banco": banco,
                 "lineas_base": ["100", "50", ""], "lineas_pct": ["21", "10", "4"]})
    o = con.execute("SELECT id, importe_cent FROM operaciones WHERE concepto = 'Ferretería'").fetchone()
    assert o["importe_cent"] == 17600
    assert con.execute("SELECT count(*) FROM iva_lineas WHERE operacion_id = ?", (o["id"],)).fetchone()[0] == 2
    html = _get(c, "/contabilidad/iva?anio=2026")
    assert "Bienes de inversión" in html and "Al 21 %" in html
    assert "Ferretería" in _get(c, "/contabilidad/iva?anio=2026&libro=recibidas")
    # bien de inversión y amortización
    c.post("/contabilidad/operacion/gasto_factura", headers={"Host": "127.0.0.1"},
           data={"_token": tok, "accion": "apuntar", "fecha": "2026-01-01", "concepto": "Plotter", "total": "2.420",
                 "iva_pct": "21", "ret_pct": "0", "tipo_gasto": "217", "grupo": "comunes", "banco": banco})
    html = _get(c, "/contabilidad/bienes?anio=2026")
    assert "Plotter" in html and "Apuntar las amortizaciones de 2026" in html
    c.post("/contabilidad/bienes", headers={"Host": "127.0.0.1"},
           data={"_token": tok, "anio": "2026", "accion": "amortizar"})
    assert op.plan_amortizacion(con, 2026)["apuntada"]
    assert "Amortizaciones del año" in _get(c, "/contabilidad/movimientos")


def test_buscador_de_terceros(cliente):
    c, con = cliente
    from cerengest import terceros as ter

    ter.crear_tercero(con, nombre="José Pérez Martín", nif="12345678Z", municipio="Ogíjares", es_cliente=1)
    for i in range(30):
        ter.crear_tercero(con, nombre=f"Cliente número {i:02d}", es_cliente=1)
    r = c.get("/terceros/buscar?q=perez ogij", headers={"Host": "127.0.0.1"}).get_json()
    assert [x["nombre"] for x in r] == ["José Pérez Martín"]
    assert c.get("/terceros/buscar?q=12345678", headers={"Host": "127.0.0.1"}).get_json()[0]["nif"] == "12345678Z"
    assert len(c.get("/terceros/buscar?q=cliente", headers={"Host": "127.0.0.1"}).get_json()) == 15
    html = _get(c, "/expedientes")
    assert "buscador" in html and "Cliente número 05" not in html          # ya no hay desplegable con todos


def test_expediente_con_cliente_nuevo(cliente):
    c, con = cliente
    from cerengest import terceros as ter

    html = _get(c, "/expedientes")
    base = {"_token": _token(html), "titulo": "Reforma de cocina", "categoria": "EDIFICACION", "cliente_id": "",
            "cliente_nuevo": "1", "nuevo_nombre": "Laura Gómez Ruiz", "nuevo_nif": "87654321x",
            "nuevo_telefono": "600111222", "nuevo_municipio": "Salamanca"}
    c.post("/expedientes/nuevo", headers={"Host": "127.0.0.1"}, data={**base, "codigo": "E26_101"})
    e = con.execute("SELECT e.id, e.cliente_id, t.nombre, t.nif, t.es_cliente FROM expedientes e"
                    " JOIN terceros t ON t.id = e.cliente_id WHERE e.codigo = 'E26_101'").fetchone()
    assert (e["nombre"], e["nif"], e["es_cliente"]) == ("Laura Gómez Ruiz", "87654321X", 1)
    assert con.execute("SELECT papel FROM expediente_personas WHERE expediente_id = ?", (e["id"],)).fetchone()[0] == "promotor"
    # mismo NIF otra vez: no se duplica ni se crea el expediente
    r = c.post("/expedientes/nuevo", headers={"Host": "127.0.0.1"}, follow_redirects=True,
               data={**base, "codigo": "E26_102", "nuevo_nombre": "Laura G."})
    assert "Ya existe «Laura Gómez Ruiz»" in r.get_data(as_text=True)
    assert con.execute("SELECT count(*) FROM expedientes WHERE codigo = 'E26_102'").fetchone()[0] == 0
    assert con.execute("SELECT count(*) FROM terceros WHERE nif = '87654321X'").fetchone()[0] == 1
    # código repetido: tampoco queda el cliente nuevo a medias
    c.post("/expedientes/nuevo", headers={"Host": "127.0.0.1"},
           data={**base, "codigo": "E26_101", "nuevo_nombre": "Otro Cliente", "nuevo_nif": ""})
    assert con.execute("SELECT count(*) FROM terceros WHERE nombre = 'Otro Cliente'").fetchone()[0] == 0
    assert ter.buscar(con, "laura")[0]["nombre"] == "Laura Gómez Ruiz"


def test_alta_con_error_conserva_lo_escrito(cliente):
    """Si el alta falla, la pantalla vuelve con todo lo escrito y la casilla que falla marcada."""
    c, con = cliente
    html = _get(c, "/expedientes")
    base = {"_token": _token(html), "codigo": "E26_201", "titulo": "Reforma en Oporto", "categoria": "EDIFICACION",
            "cliente_id": "", "cliente_nuevo": "1", "nuevo_nombre": "Ana Sousa", "nuevo_nif": "C1234567",
            "nuevo_tipo_identificador": "nif", "nuevo_pais": "PT", "nuevo_telefono": "+351 900 000 000"}
    r = c.post("/expedientes/nuevo", headers={"Host": "127.0.0.1"}, data=base)
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert "no corresponde a un NIF" in html
    for texto in ("Reforma en Oporto", "Ana Sousa", "C1234567", "+351 900 000 000", 'value="PT"'):
        assert texto in html
    assert 'name="cliente_nuevo" value="1"' in html and "con-error" in html
    assert con.execute("SELECT count(*) FROM expedientes WHERE codigo = 'E26_201'").fetchone()[0] == 0
    # con pasaporte, se crea
    r = c.post("/expedientes/nuevo", headers={"Host": "127.0.0.1"},
               data={**base, "nuevo_tipo_identificador": "pasaporte"})
    assert r.status_code == 302
    t = con.execute("SELECT t.* FROM expedientes e JOIN terceros t ON t.id = e.cliente_id"
                    " WHERE e.codigo = 'E26_201'").fetchone()
    assert (t["nif"], t["tipo_identificador"], t["pais"]) == ("C1234567", "pasaporte", "PT")
    # sin identificador también
    c.post("/expedientes/nuevo", headers={"Host": "127.0.0.1"},
           data={**base, "codigo": "E26_202", "nuevo_nombre": "Rui Costa", "nuevo_nif": ""})
    assert con.execute("SELECT t.nif FROM expedientes e JOIN terceros t ON t.id = e.cliente_id"
                       " WHERE e.codigo = 'E26_202'").fetchone()[0] is None
    # alta directa de cliente con error: vuelve con lo escrito y el panel abierto
    html = _get(c, "/terceros")
    r = c.post("/terceros/nuevo", headers={"Host": "127.0.0.1"},
               data={"_token": _token(html), "nombre": "Pedro Gil", "nif": "12345678A", "telefono": "699",
                     "tipo_identificador": "nif", "pais": "ES", "es_cliente": "on"})
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and "Pedro Gil" in html and "12345678A" in html and "<details class=\"panel\" open>" in html
    # la ficha también conserva lo escrito si falla
    id_t = t["id"]
    html = _get(c, f"/terceros/{id_t}")
    assert "(pasaporte)" in html
    r = c.post(f"/terceros/{id_t}", headers={"Host": "127.0.0.1"},
               data={"_token": _token(html), "nombre": "Ana Sousa Lima", "nif": "X", "tipo_identificador": "nif_iva",
                     "pais": "PT"})
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and "Ana Sousa Lima" in html
    assert con.execute("SELECT nombre FROM terceros WHERE id = ?", (id_t,)).fetchone()[0] == "Ana Sousa"


def test_presupuesto_enviado_guarda_el_documento(tmp_path, copia_demo, entrar):
    import io

    from cerengest import presupuestos as pres

    con, recuperacion = copia_demo(tmp_path / "datos")
    app = crear_app(con, recuperacion, carpeta_plantillas=tmp_path / "plantillas", carpeta_documentos=tmp_path / "docs")
    c = entrar(app)
    try:
        fila = con.execute("SELECT expediente_id FROM presupuestos WHERE estado = 'borrador' LIMIT 1").fetchone()
        id_e = fila[0] if fila else con.execute("SELECT id FROM expedientes LIMIT 1").fetchone()[0]
        codigo = con.execute("SELECT codigo FROM expedientes WHERE id = ?", (id_e,)).fetchone()[0]
        assert "Nuevo presupuesto" in _get(c, f"/expedientes/{id_e}?bloque=presupuestos")
        id_p = con.execute("SELECT id FROM presupuestos WHERE estado = 'borrador' AND expediente_id = ?",
                           (id_e,)).fetchone()
        if id_p is None:
            from cerengest import calculadora as calc
            cfg = calc.cargar_config(con, 2026)
            id_p = pres.crear(con, id_e, calc.Entrada(tipo=next(iter(cfg.tipos)), modo="superficie"))
        else:
            id_p = id_p[0]
        html = _get(c, f"/presupuestos/{id_p}")
        assert "Marcar como enviado y guardar lo que se envió" in html
        # un archivo que no es PDF ni Word: no se envía nada
        c.post(f"/presupuestos/{id_p}/envio", content_type="multipart/form-data",
               data={"_token": _token(html), "fecha": "2026-11-14", "documento": "adjunto",
                     "archivo": (io.BytesIO(b"hola"), "notas.txt")})
        assert con.execute("SELECT estado FROM presupuestos WHERE id = ?", (id_p,)).fetchone()[0] == "borrador"
        c.post(f"/presupuestos/{id_p}/envio", content_type="multipart/form-data",
               data={"_token": _token(html), "fecha": "2026-11-14", "documento": "adjunto",
                     "archivo": (io.BytesIO(b"%PDF-1.4 retocado"), "Presupuesto final.pdf")})
        p = con.execute("SELECT * FROM presupuestos WHERE id = ?", (id_p,)).fetchone()
        assert p["estado"] == "enviado" and p["fecha_envio"] == "2026-11-14" and p["documento_enviado_id"]
        d = con.execute("SELECT * FROM documentos WHERE id = ?", (p["documento_enviado_id"],)).fetchone()
        assert d["archivo"].startswith(f"{codigo}_presupuesto_enviado_v") and d["archivo"].endswith(".pdf")
        assert (tmp_path / "docs" / codigo / d["archivo"]).read_bytes() == b"%PDF-1.4 retocado"
        html = _get(c, f"/presupuestos/{id_p}")
        assert "Documento enviado:" in html and d["archivo"] in html
        assert "abrir" in _get(c, f"/expedientes/{id_e}?bloque=presupuestos")
    finally:
        con.close()


def test_cierre_y_reapertura_del_ejercicio(cliente):
    c, con = cliente
    from cerengest import ejercicios as ej
    from cerengest import operaciones as op

    socios = op.bolsas(con, "socio")
    for s in socios:
        op.cambiar_bolsa(con, s["codigo"], participacion=str(100 / len(socios)))
    id_e = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_001'").fetchone()[0]
    op.apuntar(con, "factura_emitida", {"fecha": "2025-06-01", "numero": "F25_001", "expediente": id_e,
                                        "base": "1.000,00", "iva_pct": "21", "ret_pct": "15"})
    html = _get(c, "/contabilidad/cierre?anio=2025")
    assert "Cerrar el ejercicio 2025" in html and "He revisado los avisos" in html and "1.000,00" in html
    datos = {"_token": _token(html), "anio": "2025", "accion": "cerrar"}
    c.post("/contabilidad/cierre", headers={"Host": "127.0.0.1"}, data=datos)
    assert ej.estado(con, 2025) == "abierto"                       # sin marcar «revisado» no cierra
    c.post("/contabilidad/cierre", headers={"Host": "127.0.0.1"}, data={**datos, "revisado": "1"})
    assert ej.estado(con, 2025) == "cerrado"
    html = _get(c, "/contabilidad/cierre?anio=2025")
    assert "2025: cerrado" in html and "Reabrir 2025" in html
    assert "cierre del ejercicio" in _get(c, "/contabilidad/movimientos")
    c.post("/contabilidad/cierre", headers={"Host": "127.0.0.1"},
           data={"_token": _token(html), "anio": "2025", "accion": "reabrir", "motivo": "Prueba"})
    assert ej.estado(con, 2025) == "abierto"
    assert "Prueba" in _get(c, "/contabilidad/cierre?anio=2025")


def test_facturas_y_api_de_la_extension(cliente):
    c, con = cliente
    from cerengest import aeat_extension as aeat
    from cerengest import proformas as pf

    id_e = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_001'").fetchone()[0]
    id_p = pf.crear(con, id_e, concepto="Proyecto básico", base_cent=100000, iva_pct=21, ret_pct=15,
                    suplidos_cent=2910, fecha="2026-11-13")
    html = _get(c, "/contabilidad/facturas")
    assert "Proformas pendientes de facturar" in html and pf.obtener(con, id_p)["numero"] in html
    # sin clave, la API no responde
    assert c.get("/api/aeat/proformas", headers={"Host": "127.0.0.1"}).status_code == 401
    cab = {"Host": "127.0.0.1", "X-CerenGEST-Clave": aeat.clave(con)}
    datos = c.get("/api/aeat/proformas", headers=cab).get_json()
    assert any(p["id"] == id_p for p in datos["proformas"])
    ficha = c.get(f"/api/aeat/proformas/{id_p}", headers=cab).get_json()
    assert ficha["lineas"][0]["importe_unitario"] == "1000,00" and ficha["lineas"][0]["tipo_iva"] == "21,0"
    assert ficha["retencion"]["importe"] == "150,00" and ficha["suplidos"] == "29,10"
    assert ficha["factura"]["descripcion"].startswith("E26_001")
    assert ficha["emisor"]["persona"] == "J" and ficha["emisor"]["nombre"]
    # cambiar la clave invalida la anterior
    c.post("/contabilidad/facturas", headers={"Host": "127.0.0.1"}, data={"_token": _token(html), "accion": "nueva_clave"})
    assert c.get("/api/aeat/proformas", headers=cab).status_code == 401


def test_pagina_de_la_extension_dice_si_conecta(cliente):
    """P16: Facturas emitidas → Extensión, con los pasos, la carpeta de este equipo y si la extensión conecta."""
    c, con = cliente
    from cerengest import aeat_extension as aeat

    html = _get(c, "/contabilidad/facturas")
    assert "Cómo instalarla y comprobar que conecta" in html and aeat.clave(con) not in html
    html = _get(c, "/contabilidad/facturas/extension")
    assert "Todavía no ha conectado" in html and "chrome://extensions" in html and "Cargar descomprimida" in html
    assert str(aeat.carpeta()) in html and (aeat.carpeta() / "manifest.json").exists()
    assert aeat.clave(con) in html and "No encuentro la extensión" not in html
    antes = con.total_changes
    # La extensión llama con una clave que no es: se dice; con la buena: conecta. Nada de eso se guarda.
    c.get("/api/aeat/proformas", headers={"Host": "127.0.0.1", "X-CerenGEST-Clave": "otra"})
    assert "con una clave que no es la de" in _get(c, "/contabilidad/facturas/extension")
    c.get("/api/aeat/proformas", headers={"Host": "127.0.0.1", "X-CerenGEST-Clave": aeat.clave(con)})
    html = _get(c, "/contabilidad/facturas/extension")
    assert "Sí: la extensión ha pedido datos a CerenGEST por última vez hoy a las" in html
    assert con.total_changes == antes
    # Cambiar la clave desde aquí: la anterior deja de valer y la pantalla lo dice en la siguiente llamada.
    vieja = aeat.clave(con)
    r = c.post("/contabilidad/facturas/extension/clave", headers={"Host": "127.0.0.1"}, data={"_token": _token(html)})
    assert r.status_code == 302 and r.headers["Location"].endswith("/contabilidad/facturas/extension")
    assert aeat.clave(con) != vieja
    assert c.get("/api/aeat/proformas", headers={"Host": "127.0.0.1", "X-CerenGEST-Clave": vieja}).status_code == 401
    assert "con una clave que no es la de" in _get(c, "/contabilidad/facturas/extension")


def test_estado_de_las_conexiones_de_la_extension():
    from datetime import date, datetime

    from cerengest import aeat_extension as aeat

    x = aeat.Conexiones()
    assert x.estado() == "nada" and x.cuando() == ""
    x.anotar(True, datetime(2026, 11, 23, 9, 5))
    assert x.estado() == "conecta" and x.cuando(date(2026, 11, 23)) == "hoy a las 09:05"
    assert x.cuando(date(2026, 11, 24)) == "el 23/11/2026 a las 09:05"
    x.anotar(False, datetime(2026, 11, 23, 9, 10))
    assert x.estado() == "clave" and x.cuando(date(2026, 11, 23)) == "hoy a las 09:10"
    x.anotar(True, datetime(2026, 11, 23, 9, 11))
    assert x.estado() == "conecta"


def test_nueva_proforma_desde_facturas(cliente):
    c, con = cliente
    id_e = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_001'").fetchone()[0]
    r = c.get(f"/proformas/nueva?expediente={id_e}", headers={"Host": "127.0.0.1"})
    assert r.status_code == 302 and f"/expedientes/{id_e}/proforma/nueva" in r.headers["Location"]
    assert "Retención IRPF" in _get(c, f"/expedientes/{id_e}/proforma/nueva")
    assert c.get("/proformas/nueva", headers={"Host": "127.0.0.1"}).status_code == 302


def test_crear_proforma_con_lineas_desde_el_formulario(cliente):
    c, con = cliente
    from cerengest import proformas as pf

    id_e = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_001'").fetchone()[0]
    html = _get(c, f"/expedientes/{id_e}/proforma/nueva")
    assert "Desglosar en líneas" in html
    c.post(f"/expedientes/{id_e}/proforma", headers={"Host": "127.0.0.1"},
           data={"_token": _token(html), "fecha": "2026-11-15", "concepto": "Informe", "base": "", "iva_pct": "21",
                 "ret_pct": "0", "suplidos": "", "pedido": "", "notas": "",
                 "linea_desc": ["Toma de datos", "Redacción", ""], "linea_base": ["600", "400", ""]})
    p = [x for x in pf.pendientes(con) if x["concepto"] == "Informe"][0]
    assert p["base_cent"] == 100000


@pytest.mark.lenta
def test_bandeja_de_recibidos(cliente):
    import io

    c, con = cliente
    from cerengest import recibidos as rec

    html = _get(c, "/recibidos")
    assert "Recoger de la carpeta de entrada" in html
    c.post("/recibidos/subir", headers={"Host": "127.0.0.1"}, content_type="multipart/form-data",
           data={"_token": _token(html), "tipo": "ticket", "archivos": (io.BytesIO(b"%PDF-1.4 ticket"), "ticket.pdf")})
    doc = rec.lista(con)[0]
    assert doc["nombre"] == "ticket.pdf" and doc["tipo"] == "ticket"
    html = _get(c, f"/recibidos/{doc['id']}")
    assert "Validar y apuntar el gasto" in html and "Ticket sin el NIF de CEREN" in html
    assert c.get(f"/recibidos/{doc['id']}/archivo", headers={"Host": "127.0.0.1"}).data == b"%PDF-1.4 ticket"
    c.post(f"/recibidos/{doc['id']}", headers={"Host": "127.0.0.1"},
           data={"_token": _token(html), "accion": "validar", "fecha": "2026-05-10", "concepto": "Material",
                 "total": "12,10", "iva_pct": "21", "ret_pct": "0", "tipo_gasto": "600", "grupo": "comunes",
                 "banco": "banco", "justificante": "ticket"})
    assert rec.obtener(con, doc["id"])["estado"] == "validado"
    for url in ("/vivienda", "/este-equipo", "/recibidos?estado=validado"):
        _get(c, url)


def test_calculadora_segun_tipo_de_encargo(cliente):
    """Desde un expediente de CEE solo se ofrecen los tipos de CEE, con su forma de cálculo (precio cerrado)."""
    c, con = cliente
    id_e = con.execute("SELECT id FROM expedientes WHERE categoria = 'CEE' LIMIT 1").fetchone()[0]
    html = _get(c, f"/expedientes/{id_e}/presupuesto/nuevo")
    assert 'value="CEE_PISO" selected' in html and 'value="PROYECTO_DO"' not in html
    assert 'name="modo" value="precio" checked' in html and 'name="modo" value="horas"' in html
    assert "Precio cerrado" in html
    r = c.post(f"/expedientes/{id_e}/presupuesto", headers={"Host": "127.0.0.1"},
               data={"_token": _token(html), "tipo": "CEE_PISO", "modo": "precio"})
    assert r.status_code == 302
    import json

    p = con.execute("SELECT resultado FROM presupuestos WHERE expediente_id = ? ORDER BY fecha DESC, version DESC",
                    (id_e,)).fetchone()
    assert json.loads(p[0])["base"] == "124.71"
    html = _get(c, r.headers["Location"])
    assert "Precio cerrado (124,71" in html
    # configuración: el tipo muestra su forma de cálculo y su precio del año
    html = _get(c, "/calculadora?tipo=CEE_PISO")
    assert '<option value="precio" selected>' in html and 'value="124,71"' in html


def test_calculadora_urbanismo(cliente):
    """Un expediente de urbanismo calcula por su documento; todos los tipos ofrecen además tareas y horas."""
    from cerengest import urbanismo

    c, con = cliente
    html = _get(c, "/expedientes")
    c.post("/expedientes/nuevo", headers={"Host": "127.0.0.1"}, data={
        "_token": _token(html), "codigo": "E26_300", "titulo": "Estudio de detalle en Carbajosa", "categoria": "URBANISMO"})
    id_e = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_300'").fetchone()[0]
    html = _get(c, f"/expedientes/{id_e}/presupuesto/nuevo?tipo=URB_ESTUDIO_DETALLE")
    assert 'value="PROYECTO_DO"' not in html and 'value="URB_PLAN_PARCIAL"' in html
    for modo in ("urbanismo", "tareas", "horas"):
        assert f'name="modo" value="{modo}"' in html
    assert "Especial complejidad topográfica" in html and "Memoria económica" in html
    r = c.post(f"/expedientes/{id_e}/presupuesto", headers={"Host": "127.0.0.1"}, data={
        "_token": _token(html), "tipo": "URB_ESTUDIO_DETALLE", "modo": "urbanismo", "urb_x": "2", "urb_unidades": "4",
        "urb_factor": "1", "urb_opcional": ["Memoria económica", "Normativa urbanística"], "urb_innovacion": "100",
        "fuente_horas": "urbanismo"})
    assert r.status_code == 302, r.get_data(as_text=True)[:300]
    p = con.execute("SELECT resultado FROM presupuestos WHERE expediente_id = ?", (id_e,)).fetchone()
    assert abs(float(json.loads(p[0])["horas_tecnicas"]) - 122.91 * float(urbanismo.COEFICIENTE)) < 0.1
    html = _get(c, r.headers["Location"])
    assert "Horas: Estudio de detalle" in html
    # el CEE de piso, a precio cerrado, también ofrece las tareas y las horas
    id_cee = con.execute("SELECT id FROM expedientes WHERE categoria = 'CEE' LIMIT 1").fetchone()[0]
    html = _get(c, f"/expedientes/{id_cee}/presupuesto/nuevo")
    assert 'name="modo" value="tareas"' in html and 'name="modo" value="horas"' in html
    assert "Estimación alta" not in html and "PEM (€)" not in html   # sin PEM en un CEE
    assert 'name="otro_precio"' in html and ">Visitas<" in html


def test_presupuesto_por_horas_documento_y_eliminar_borrador(cliente):
    """Por horas automático con los datos del encargo; botones de documento y de eliminar el borrador."""
    c, con = cliente
    id_e = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_003'").fetchone()[0]
    html = _get(c, f"/expedientes/{id_e}/presupuesto/nuevo?tipo=IEE_ITE&modo=horas")
    assert 'name="superficie"' in html and 'name="horas_totales"' in html and "Horas de las tareas" in html
    assert 'name="horas_doc"' not in html
    r = c.post(f"/expedientes/{id_e}/presupuesto", headers={"Host": "127.0.0.1"}, data={
        "_token": _token(html), "modo": "horas", "tipo": "IEE_ITE", "superficie": "1.400", "unidades": "10"})
    assert r.status_code == 302
    id_p = r.headers["Location"].rsplit("/", 1)[1]
    assert con.execute("SELECT horas_total FROM presupuestos WHERE id = ?", (id_p,)).fetchone()[0] > 0
    html = _get(c, f"/presupuestos/{id_p}")
    assert "Documento Word / PDF" in html and 'id="documento"' in html and "Eliminar borrador" in html
    r = c.post(f"/presupuestos/{id_p}/borrar", headers={"Host": "127.0.0.1"}, data={"_token": _token(html)})
    assert r.status_code == 302 and r.headers["Location"].endswith(f"/expedientes/{id_e}")
    assert con.execute("SELECT 1 FROM presupuestos WHERE id = ?", (id_p,)).fetchone() is None


def test_presupuesto_con_hitos_urgencia_y_visado(cliente):
    """Hitos elegidos en el presupuesto, que se crean al aceptarlo; urgencia y visado en el resumen."""
    c, con = cliente
    id_e = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_003'").fetchone()[0]
    html = _get(c, f"/expedientes/{id_e}/presupuesto/nuevo?tipo=IEE_ITE&modo=horas")
    assert 'name="hito_nombre:0"' in html and 'name="urgencia"' in html and 'name="visado_provincia"' in html
    datos = {"_token": _token(html), "modo": "horas", "tipo": "IEE_ITE", "superficie": "1.400", "unidades": "10",
             "urgencia": "20", "visado_provincia": "Segovia",
             "hito_nombre:0": "Firma del encargo", "hito_pct:0": "40", "hito_nombre:1": "Entrega", "hito_pct:1": "50"}
    # no suman el 100 %: aviso y no se guarda
    r = c.post(f"/expedientes/{id_e}/presupuesto", headers={"Host": "127.0.0.1"}, data={**datos, "accion": "guardar"},
               follow_redirects=True)
    assert "suman el 90" in r.get_data(as_text=True)
    datos["hito_pct:1"] = "60"
    r = c.post(f"/expedientes/{id_e}/presupuesto", headers={"Host": "127.0.0.1"}, data=datos)
    assert r.status_code == 302
    id_p = r.headers["Location"].rsplit("/", 1)[1]
    html = _get(c, f"/presupuestos/{id_p}")
    assert "Incluida la urgencia" in html and "Visado (Segovia)" in html and 'value="Firma del encargo"' in html
    for accion in ("enviar", "aceptar"):
        c.post(f"/presupuestos/{id_p}/{accion}", headers={"Host": "127.0.0.1"}, data={"_token": _token(html)})
    hitos = con.execute("SELECT nombre, pct FROM hitos_facturacion WHERE presupuesto_id = ? ORDER BY orden",
                        (id_p,)).fetchall()
    assert [(h[0], h[1]) for h in hitos] == [("Firma del encargo", 0.4), ("Entrega", 0.6)]


def test_error_inesperado_se_anota_sin_datos(tmp_path, copia_demo, monkeypatch, entrar):
    from cerengest import registro

    monkeypatch.setenv("CERENGEST_REGISTRO", str(tmp_path / "registro" / "cerengest.log"))
    con, _ = copia_demo(tmp_path / "datos")
    app = crear_app(con)
    app.testing = True

    datos_de_la_base = "NIF 12345678Z, importe 1.234,56"

    @app.get("/prueba-de-error", endpoint="expediente_prueba_de_error")   # toda ruta declara módulo
    def prueba_de_error():
        raise RuntimeError(datos_de_la_base)

    c = entrar(app)
    try:
        r = c.get("/prueba-de-error?q=12345678Z", headers={"Host": "127.0.0.1"})
        html = r.get_data(as_text=True)
        assert r.status_code == 500
        assert "Algo ha fallado" in html and "12345678Z" not in html and "Traceback" not in html
        texto = registro.ruta_archivo().read_text(encoding="utf-8")
        assert "GET /prueba-de-error" in texto and "RuntimeError" in texto and "prueba_de_error" in texto
        assert "12345678Z" not in texto and "1.234,56" not in texto
        # Un 404 sigue siendo un 404 y no se anota.
        assert c.get("/no-existe", headers={"Host": "127.0.0.1"}).status_code == 404
        assert texto == registro.ruta_archivo().read_text(encoding="utf-8")
    finally:
        for m in list(registro.registro().handlers):
            m.close()
        con.close()


def test_registro_rota_en_cinco_archivos(tmp_path, monkeypatch):
    from cerengest import registro

    monkeypatch.setenv("CERENGEST_REGISTRO", str(tmp_path / "cerengest.log"))
    r = registro.registro()
    m = next(h for h in r.handlers if h.__class__.__name__ == "RotatingFileHandler")
    assert m.maxBytes == 1024 * 1024 and m.backupCount == 4
    monkeypatch.setattr(m, "maxBytes", 200)
    try:
        for _ in range(30):
            registro.anotar_error("POST", "/x", ValueError("dato"))
        assert sorted(p.name for p in tmp_path.iterdir()) == [
            "cerengest.log", "cerengest.log.1", "cerengest.log.2", "cerengest.log.3", "cerengest.log.4"]
    finally:
        m.close()


def test_historial_en_fichas_y_operaciones(cliente):
    from cerengest import operaciones as op

    c, con = cliente
    id_t = con.execute("SELECT id FROM terceros LIMIT 1").fetchone()[0]
    assert "Historial de cambios" in _get(c, f"/terceros/{id_t}")
    id_op = con.execute("SELECT id FROM operaciones LIMIT 1").fetchone()
    if id_op is None:
        banco = op.nuevo_banco(con, "Banco de prueba")
        id_op = [op.apuntar(con, "socio_aporta", {"fecha": "2026-01-02", "socio": op.nuevo_socio(con, "S", 100),
                                                  "importe": "10", "banco": banco})]
    assert "Historial de la operación" in _get(c, f"/contabilidad/operaciones/{id_op[0]}/historial")


def test_areas_del_menu_no_se_recortan(cliente):
    """Las cuatro áreas del menú lateral van enteras y en dos columnas iguales (ninguna salta sola a otra línea)."""
    c, _ = cliente
    html = _get(c, "/")
    for area in ("Gestión", "Encargos", "Importación de datos", "Contabilidad", "Paneles", "Configuración"):
        assert re.search(rf'<a href="[^"]*" class="[^"]*">{area}</a>', html), area
    css = c.get("/static/estilo.css", headers={"Host": "127.0.0.1"}).get_data(as_text=True)
    caja = re.search(r"^\.areas \{[^}]*\}", css, re.M).group(0)
    enlace = re.search(r"^\.areas a \{[^}]*\}", css, re.M).group(0)
    assert "display: grid" in caja and "repeat(2, minmax(0, 1fr))" in caja
    # P27: «Importación de datos» no cabe en una línea: pasa a dos, entero (nunca se corta ni se esconde)
    assert "white-space: nowrap" not in enlace and "overflow" not in enlace


def test_el_error_se_marca_en_el_formulario_enviado(cliente):
    """En «Copias y claves» hay varias casillas «contrasena»: la que se marca al fallar es la del formulario enviado."""
    c, _ = cliente
    js = c.get("/static/formularios.js", headers={"Host": "127.0.0.1"}).get_data(as_text=True)
    assert "formEnviado = form" in js and "formEnviado.querySelector(selector)" in js
    assert "indice:" in js and "iguales[datos.indice || 0]" in js
