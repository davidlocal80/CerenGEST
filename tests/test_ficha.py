"""Ficha única con versiones y ficha según el tipo de encargo (P3B, tarea 3)."""

import json
import re

import pytest

from cerengest import esquema
from cerengest import expedientes as exp
from cerengest import ficha
from cerengest.terceros import DatoInvalido


def test_migracion_m33_lleva_las_fases_a_versiones(tmp_path, monkeypatch, almacen_memoria):
    from cerengest import entidad

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 32)
    con, _ = entidad.crear_entidad(tmp_path, "m33", "M33", "comunidad_bienes")
    con.execute("INSERT INTO expedientes (id, codigo, titulo, estado, fecha_alta, categoria, creado, modificado)"
                " VALUES ('e1', 'E26_001', 'Uno', 'encargo', '2026-01-01', 'EDIFICACION', 'x', 'x')")
    filas = [("obra.pem", "", "230000"), ("obra.pem", "ejecucion", "245000"), ("obra.sup_construida", "basico", "180"),
             ("obra.sup_construida", "final_obra", "190"), ("emplazamiento.municipio", "", "Ogíjares")]
    for campo, fase, valor in filas:
        con.execute("INSERT INTO expediente_datos (expediente_id, campo, fase, valor, modificado)"
                    " VALUES ('e1', ?, ?, ?, 'x')", (campo, fase, valor))
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    esquema.migrar(con)
    # Vigente: el general si lo había; si no, el de la fase más avanzada.
    assert ficha.vigentes(con, "e1") == {"obra.pem": "230000", "obra.sup_construida": "190",
                                         "emplazamiento.municipio": "Ogíjares"}
    assert not con.execute("SELECT 1 FROM expediente_datos WHERE fase <> ''").fetchone()
    vs = {v["motivo"]: json.loads(v["datos"]) for v in ficha.versiones(con, "e1")}
    assert vs["Proyecto básico (de la ficha por fases)"]["obra.sup_construida"] == "180"
    assert vs["Proyecto de ejecución (de la ficha por fases)"]["obra.pem"] == "245000"
    assert vs["Final de obra (de la ficha por fases)"]["obra.sup_construida"] == "190"
    # Ningún valor se ha perdido: está vigente o en una versión.
    for campo, fase, valor in filas:
        assert valor == ficha.vigentes(con, "e1").get(campo) or any(v.get(campo) == valor for v in vs.values())
    assert ficha.casillas(con, "EDIFICACION") == {"promotor": True, "obra": True, "urbanismo": True}
    assert ficha.casillas(con, "CEE") == {"promotor": False, "obra": False, "urbanismo": False}
    assert con.execute("SELECT activo FROM campos_ficha WHERE campo = 'emplazamiento.utm_x'").fetchone()[0] == 0
    con.close()


def test_versiones_y_diferencias(con):
    e = exp.crear_expediente(con, "E26_050", "Vivienda")
    exp.fijar_dato(con, e, "obra.pem", "230.000")
    exp.fijar_dato(con, e, "emplazamiento.municipio", "Ogíjares")
    with pytest.raises(DatoInvalido):
        ficha.guardar_version(con, e, " ")
    v = ficha.guardar_version(con, e, "Proyecto básico")
    exp.fijar_dato(con, e, "obra.pem", "245.000")
    exp.fijar_dato(con, e, "obra.sup_construida", "186,40")
    assert [(d["campo"], d["antes"], d["ahora"]) for d in ficha.diferencias(con, v)] == [
        ("obra.pem", "230000", "245000"), ("obra.sup_construida", "", "186.40")]
    assert exp.ficha(con, e)["obra.pem"] == "245000"
    assert exp.ficha(con, e, version=v)["obra.pem"] == "230000"


def test_ficha_segun_el_tipo_de_encargo(con):
    assert ficha.bloques_visibles(con, "CEE") == {"emplazamiento"}
    assert ficha.bloques_visibles(con, "URBANISMO") == {"emplazamiento", "urbanismo"}
    assert ficha.bloques_visibles(con, None) == {"emplazamiento", "obra", "urbanismo"}


def test_pantalla_del_expediente_en_bloques(tmp_path, copia_demo, entrar):
    from cerengest.web import crear_app

    con, rec = copia_demo(tmp_path)
    c = entrar(crear_app(con, rec))
    h = {"Host": "127.0.0.1"}
    e = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_001'").fetchone()[0]
    datos = c.get(f"/expedientes/{e}", headers=h).get_data(as_text=True)
    assert "Promotores" in datos and "Guardar versión de la ficha" in datos and "Movimientos contables" not in datos
    assert "Documentos: rellenar e imprimir plantillas" in datos and "Presupuesto aceptado" in datos
    pres = c.get(f"/expedientes/{e}?bloque=presupuestos", headers=h).get_data(as_text=True)
    assert "Nuevo presupuesto" in pres and "Movimientos contables" in pres and "Promotores" not in pres
    plan = c.get(f"/expedientes/{e}?bloque=planificacion", headers=h).get_data(as_text=True)
    assert "Apuntar horas" in plan and "Fecha límite y opciones" in plan and "Quién puede verlo" in plan
    token = re.search(r'name="_token" value="([^"]+)"', datos)[1]
    c.post(f"/expedientes/{e}/ficha/version", data={"_token": token, "motivo": "Proyecto de ejecución"}, headers=h)
    v = ficha.versiones(con, e)[0]
    assert v["motivo"] == "Proyecto de ejecución"
    assert "Nada ha cambiado." in c.get(f"/expedientes/{e}?bloque=datos&version={v['id']}", headers=h).get_data(as_text=True)
    # Un CEE no enseña promotores ni los bloques de obra y urbanismo
    cee = con.execute("SELECT id FROM expedientes WHERE categoria = 'CEE' LIMIT 1").fetchone()[0]
    html = c.get(f"/expedientes/{cee}", headers=h).get_data(as_text=True)
    assert "no lleva promotores" in html and "Clasificación del suelo" not in html


def test_casillas_de_cada_categoria_en_datos_del_estudio(tmp_path, copia_demo, entrar):
    from cerengest.web import crear_app

    con, rec = copia_demo(tmp_path)
    c = entrar(crear_app(con, rec))
    h = {"Host": "127.0.0.1"}
    html = c.get("/estudio", headers=h).get_data(as_text=True)
    token = re.search(r'name="_token" value="([^"]+)"', html)[1]
    datos = {"_token": token}
    for k in con.execute("SELECT * FROM categorias_encargo"):
        datos[f"nombre:{k['codigo']}"] = k["nombre"]
        datos[f"activa:{k['codigo']}"] = "1"
    datos["obra:CEE"] = "1"
    c.post("/categorias", data=datos, headers=h)
    assert ficha.casillas(con, "CEE") == {"promotor": False, "obra": True, "urbanismo": False}
    assert ficha.casillas(con, "EDIFICACION") == {"promotor": False, "obra": False, "urbanismo": False}
