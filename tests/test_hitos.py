"""Hitos de facturación con plazo, fecha prevista y horas (P3C, tarea 4)."""

import re
from datetime import date
from decimal import Decimal as D

import pytest

from cerengest import calculadora as calc
from cerengest import esquema
from cerengest import expedientes as exp
from cerengest import hitos
from cerengest import presupuestos as pres
from cerengest import superficies as sup
from cerengest.terceros import DatoInvalido

EDIF = [("Provisión de fondos", "0.15"), ("Proyecto básico", "0.25"), ("Proyecto de ejecución", "0.25"),
        ("Dirección de obra", "0.25"), ("Liquidación de obra", "0.10")]


def test_depende_del_estudio_y_lleva_trabajo():
    assert hitos.depende_del_estudio("Proyecto básico") and not hitos.depende_del_estudio("Dirección de obra")
    assert not hitos.depende_del_estudio("Liquidación de obra") and not hitos.depende_del_estudio("Recepción")
    assert not hitos.lleva_trabajo("Provisión de fondos") and not hitos.lleva_trabajo("Aceptación del encargo (provisión de fondos)")
    assert hitos.lleva_trabajo("Entrega del trabajo")


def _lista(semanas=None):
    semanas = semanas or {}
    return [{"nombre": n, "pct": D(p), "estudio": hitos.depende_del_estudio(n), "semanas": semanas.get(n)}
            for n, p in EDIF]


def test_reparto_de_horas_y_fechas():
    lista = _lista({"Provisión de fondos": D(0), "Proyecto básico": D(6), "Proyecto de ejecución": D(8)})
    horas = hitos.repartir(lista, D(300), D(100))
    # documentación: básico y ejecución a partes iguales (25 % y 25 %); dirección: 25 % y 10 %
    assert horas == [0, 150, 150, D("71.43"), D("28.57")]
    fechas = hitos.fechas(lista, date(2027, 3, 1))
    assert fechas == [date(2027, 3, 1), date(2027, 4, 12), date(2027, 6, 7), None, None]
    # sin semanas, sin fecha (salvo la provisión de fondos)
    assert hitos.fechas(_lista(), date(2027, 3, 1)) == [date(2027, 3, 1), None, None, None, None]


@pytest.fixture
def edificacion(con):
    calc.cargar_configuracion_inicial(con)
    e = exp.crear_expediente(con, "E27_200", "Vivienda", tipo_encargo="PROYECTO_DO", categoria="EDIFICACION")
    filas = [sup.Fila("VIV_UNI_AISLADA", "distribuida", "obra_nueva", D(180))]
    sup.guardar_filas(con, e, filas)
    entrada = calc.Entrada(tipo="PROYECTO_DO", modo="superficie", usos=sup.usos_baja(filas),
                           superficies=sup.a_dicts(filas), pem=D(300000), tipologia_alta="Unifamiliar aislada",
                           hitos=[{"nombre": n, "pct": D(p),
                                   **({"semanas": D(s)} if (s := {"Proyecto básico": 6,
                                                                  "Proyecto de ejecución": 8}.get(n)) else {})}
                                  for n, p in EDIF])
    p = pres.crear(con, e, entrada, fecha="2027-03-01")
    return con, e, p


def test_un_presupuesto_de_edificacion_aceptado_crea_cinco_hitos_con_plazo(edificacion):
    con, e, p = edificacion
    pres.aceptar(con, p, "2027-03-01")
    hs = con.execute("SELECT * FROM hitos_facturacion WHERE expediente_id = ? ORDER BY orden", (e,)).fetchall()
    assert [h["nombre"] for h in hs] == [n for n, _ in EDIF]
    assert [h["fecha_prevista"] for h in hs] == ["2027-03-01", "2027-04-12", "2027-06-07", None, None]
    assert [h["depende_estudio"] for h in hs] == [1, 1, 1, 0, 0]
    assert hs[0]["horas"] == 0 and hs[1]["horas"] == hs[2]["horas"] > 0 and hs[3]["horas"] > 0
    resultado_total = D(str(__import__("json").loads(con.execute(
        "SELECT resultado FROM presupuestos WHERE id = ?", (p,)).fetchone()[0])["total_horas"]))
    assert abs(sum(D(str(h["horas"])) for h in hs) - resultado_total) < D("0.05")
    # la entrega propuesta es la del próximo hito del estudio con trabajo (el básico)
    assert con.execute("SELECT fecha_entrega FROM expedientes WHERE id = ?", (e,)).fetchone()[0] == "2027-04-12"
    assert hitos.proxima_entrega(con, e) == "2027-04-12"


def test_editar_hitos_pendientes(edificacion):
    con, e, p = edificacion
    pres.aceptar(con, p, "2027-03-01")
    hs = con.execute("SELECT * FROM hitos_facturacion WHERE expediente_id = ? ORDER BY orden", (e,)).fetchall()
    con.execute("UPDATE hitos_facturacion SET estado = 'facturado' WHERE id = ?", (hs[0]["id"],))
    filas = [{"id": h["id"], "nombre": h["nombre"], "pct": D(str(h["pct"])), "importe_cent": h["importe_cent"],
              "fecha_prevista": h["fecha_prevista"], "estudio": bool(h["depende_estudio"])} for h in hs]
    filas[0]["nombre"] = "No se toca"                                   # facturado
    filas[1]["fecha_prevista"] = "2027-05-03"                           # se amplía el plazo del básico
    filas[4]["quitar"] = True
    filas.append({"id": None, "nombre": "Modificado del proyecto", "pct": None, "importe_cent": 50000,
                  "fecha_prevista": None, "estudio": True})
    avisos = hitos.editar(con, e, filas)
    hs = {h["nombre"]: h for h in con.execute("SELECT * FROM hitos_facturacion WHERE expediente_id = ?", (e,))}
    assert "No se toca" not in hs and hs["Proyecto básico"]["fecha_prevista"] == "2027-05-03"
    assert hs["Liquidación de obra"]["estado"] == "anulado" and hs["Modificado del proyecto"]["importe_cent"] == 50000
    assert avisos and "base del presupuesto" in avisos[0]
    with pytest.raises(DatoInvalido):
        hitos.editar(con, e, [{"id": None, "nombre": "", "importe_cent": 1}])


def test_migracion_m36(tmp_path, monkeypatch, almacen_memoria):
    from cerengest import entidad

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 35)
    con, _ = entidad.crear_entidad(tmp_path, "m36", "M36", "comunidad_bienes")
    calc.cargar_configuracion_inicial(con)
    con.execute("DELETE FROM fases_facturacion WHERE grupo = 'EDIF'")
    for i, (n, p) in enumerate(esquema._EDIF_ANTES_DE_P3C, start=1):
        con.execute("INSERT INTO fases_facturacion VALUES ('EDIF', ?, ?, ?)", (i, n, p))
    con.execute("INSERT INTO expedientes (id, codigo, titulo, estado, fecha_alta, creado, modificado)"
                " VALUES ('e1', 'E26_001', 'x', 'encargo', '2026-01-01', 'x', 'x')")
    con.execute("INSERT INTO presupuestos (id, expediente_id, version, fecha, entrada, resultado, horas_total,"
                " base_cent, iva_cent, total_cent, creado, modificado) VALUES ('p1', 'e1', 1, '2026-01-01', '{}', '{}',"
                " 10, 100, 21, 121, 'x', 'x')")
    for i, n in enumerate(("Proyecto básico", "Dirección de obra"), start=1):
        con.execute("INSERT INTO hitos_facturacion (id, expediente_id, presupuesto_id, orden, nombre, pct, importe_cent)"
                    " VALUES (?, 'e1', 'p1', ?, ?, 0.5, 50)", (f"h{i}", i, n))
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    esquema.migrar(con)
    assert dict(con.execute("SELECT nombre, depende_estudio FROM hitos_facturacion")) == {
        "Proyecto básico": 1, "Dirección de obra": 0}
    assert [(n, round(p, 2)) for n, p in con.execute(
        "SELECT nombre, pct FROM fases_facturacion WHERE grupo = 'EDIF' ORDER BY orden")] == [
        (n, float(p)) for n, p in EDIF]
    con.close()


def test_semanas_en_el_presupuesto_y_hitos_en_el_expediente(tmp_path, copia_demo, entrar):
    from cerengest.web import crear_app

    con, rec = copia_demo(tmp_path)
    c = entrar(crear_app(con, rec))
    h = {"Host": "127.0.0.1"}
    e = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_001'").fetchone()[0]
    html = c.get(f"/expedientes/{e}/presupuesto/nuevo?tipo=PROYECTO_DO", headers=h).get_data(as_text=True)
    assert "Depende del estudio" in html and "plazo_semanas" not in html
    token = re.search(r'name="_token" value="([^"]+)"', html)[1]
    datos = {"_token": token, "modo": "superficie", "tipo": "PROYECTO_DO", "fuente_horas": "baja", "s_n": "1",
             "s_tipologia:0": "VIV_UNI_AISLADA", "s_clase:0": "distribuida", "s_intervencion:0": "obra_nueva",
             "s_m2:0": "180"}
    for i, (n, p) in enumerate(EDIF):
        datos.update({f"hito_nombre:{i}": n, f"hito_pct:{i}": str(D(p) * 100), f"hito_estudio_puesto:{i}": "1"})
        if hitos.depende_del_estudio(n):
            datos[f"hito_estudio:{i}"] = "1"
    datos["hito_semanas:1"], datos["hito_semanas:2"] = "6", "8"
    r = c.post(f"/expedientes/{e}/presupuesto", data=datos, headers=h)
    id_p = r.headers["Location"].rsplit("/", 1)[1]
    entrada = calc.Entrada.desde_json(con.execute("SELECT entrada FROM presupuestos WHERE id = ?", (id_p,)).fetchone()[0])
    assert entrada.hitos[1]["semanas"] == 6 and "estudio" not in entrada.hitos[1]
    c.post(f"/presupuestos/{id_p}/enviar", data={"_token": token}, headers=h)
    c.post(f"/presupuestos/{id_p}/aceptar", data={"_token": token, "fecha": "2027-03-01"}, headers=h)
    pagina = c.get(f"/expedientes/{e}?bloque=presupuestos", headers=h).get_data(as_text=True)
    assert "Guardar hitos" in pagina and 'value="2027-04-12"' in pagina
    hs = con.execute("SELECT * FROM hitos_facturacion WHERE presupuesto_id = ? ORDER BY orden", (id_p,)).fetchall()
    datos = {"_token": token, "h_n": str(len(hs))}
    for i, x in enumerate(hs):
        datos.update({f"h_id:{i}": x["id"], f"h_nombre:{i}": x["nombre"], f"h_pct:{i}": str(D(str(x["pct"])) * 100),
                      f"h_importe:{i}": str(D(x["importe_cent"]) / 100), f"h_fecha:{i}": x["fecha_prevista"] or ""})
        if x["depende_estudio"]:
            datos[f"h_estudio:{i}"] = "1"
    datos["h_fecha:2"] = "2027-07-01"
    assert c.post(f"/expedientes/{e}/hitos", data=datos, headers=h).status_code == 302
    assert con.execute("SELECT fecha_prevista FROM hitos_facturacion WHERE id = ?", (hs[2]["id"],)).fetchone()[0] \
        == "2027-07-01"


def test_planificacion_por_hitos(edificacion):
    from cerengest import carga_trabajo as ct
    from cerengest import horas as horas_mod

    con, e, p = edificacion
    ana = horas_mod.crear_persona(con, "Ana", horas_semana=40)
    con.execute("UPDATE presupuestos SET responsable_id = ? WHERE id = ?", (ana, p))
    pres.aceptar(con, p, "2027-03-01")
    lista = [x for x in ct.encargos(con) if x.exp_id == e]
    # dos barras (básico y ejecución); la provisión de fondos no lleva horas y lo de la obra no se planifica
    assert [x.etiqueta for x in lista] == ["Proyecto básico", "Proyecto de ejecución"]
    assert [x.fecha_entrega for x in lista] == [date(2027, 4, 12), date(2027, 6, 7)]
    plan = ct.plan(con, date(2027, 3, 1))
    basico, ejecucion = [x for x in plan.encargos if x.exp_id == e]
    assert basico.fin and ejecucion.fin and basico.fin <= ejecucion.fin
    # lo apuntado se descuenta del primer hito
    horas_basico = basico.horas_pendientes
    horas_mod.registrar(con, "2026-11-02", ana, 10, expediente_id=e)
    assert [x for x in ct.encargos(con) if x.exp_id == e][0].horas_pendientes == horas_basico - 10
    # con «en paralelo» y horas por semana, la dirección de obra también se planifica
    exp.cambiar_planificacion(con, e, plan_paralelo="1", plan_horas_semana="4")
    etiquetas = [x.etiqueta for x in ct.encargos(con) if x.exp_id == e]
    assert "Dirección de obra" in etiquetas and "Liquidación de obra" in etiquetas


def test_cobros_esperados(edificacion):
    con, e, p = edificacion
    pres.aceptar(con, p, "2027-03-01")
    r = hitos.cobros_esperados(con, date(2027, 3, 10))
    meses = {m["mes"]: m for m in r["meses"]}
    assert list(meses) == ["2027-03", "2027-04", "2027-05", "2027-06", "2027-07", "2027-08"]
    assert [l["hito"] for l in meses["2027-03"]["lineas"]] == ["Provisión de fondos"]
    assert meses["2027-03"]["lineas"][0]["atrasado"]                  # era el 1 de marzo
    assert [l["hito"] for l in meses["2027-04"]["lineas"]] == ["Proyecto básico"]
    assert [l["hito"] for l in meses["2027-06"]["lineas"]] == ["Proyecto de ejecución"]
    assert [l["hito"] for l in r["sin_fecha"]["lineas"]] == ["Dirección de obra", "Liquidación de obra"]
    base, iva = con.execute("SELECT base_cent, iva_cent FROM presupuestos WHERE id = ?", (p,)).fetchone()
    l = meses["2027-04"]["lineas"][0]
    assert l["iva_cent"] == round(l["base_cent"] * iva / base) and l["total_cent"] == l["base_cent"] + l["iva_cent"]
    todos = [x for m in r["meses"] for x in m["lineas"]] + r["sin_fecha"]["lineas"]
    assert sum(x["base_cent"] for x in todos) == base


def test_cobros_esperados_en_el_resumen_de_contabilidad(tmp_path, copia_demo, entrar):
    from cerengest.web import crear_app

    con, rec = copia_demo(tmp_path)
    c = entrar(crear_app(con, rec))
    html = c.get("/contabilidad/resumen", headers={"Host": "127.0.0.1"}).get_data(as_text=True)
    assert "Cobros esperados" in html and "E26_004" in html
