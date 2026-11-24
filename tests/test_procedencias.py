"""Procedencia de los encargos como lista editable (P4, tarea 1)."""

import re

import pytest

from cerengest import esquema
from cerengest import expedientes as exp
from cerengest import procedencias as proc
from cerengest.terceros import DatoInvalido

H = {"Host": "127.0.0.1"}


def test_migracion_m37_junta_los_textos_que_ya_habia(tmp_path, monkeypatch, almacen_memoria):
    from cerengest import entidad

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 36)
    con, _ = entidad.crear_entidad(tmp_path, "m37", "M37", "comunidad_bienes")
    for i, texto in enumerate(["recomendacion", "Recomendación ", "TECNOCASA", "tecnocasa", "web"]):
        con.execute("INSERT INTO expedientes (id, codigo, titulo, estado, fecha_alta, procedencia, creado, modificado)"
                    " VALUES (?, ?, 'x', 'encargo', '2026-01-01', ?, 'x', 'x')", (f"e{i}", f"E26_00{i}", texto))
    con.execute("INSERT INTO metadatos (clave, valor) VALUES ('iae', '843.1')"
                " ON CONFLICT (clave) DO UPDATE SET valor = excluded.valor")
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    esquema.migrar(con)
    nombres = [p["nombre"] for p in proc.lista(con)]
    assert nombres[:9] == proc.INICIALES and nombres[9:] == ["TECNOCASA"]
    assert [p for (p,) in con.execute("SELECT procedencia FROM expedientes ORDER BY codigo")] == [
        "Recomendación", "Recomendación", "TECNOCASA", "TECNOCASA", "Web"]
    from cerengest import actividades_estudio as act
    (iae,) = act.lista(con, "iae")
    assert (iae["codigo"], iae["principal"]) == ("843.1", 1)
    con.close()


def test_crear_renombrar_y_resolver(con):
    e = exp.crear_expediente(con, "E26_001", "Uno", procedencia="Web")
    assert proc.crear(con, " feria  de la construcción ") == "feria de la construcción"
    assert proc.crear(con, "WEB") == "Web"                                # ya estaba: no se duplica
    web = proc.buscar(con, "web")
    proc.cambiar(con, web["codigo"], nombre="Página web")
    assert con.execute("SELECT procedencia FROM expedientes WHERE id = ?", (e,)).fetchone()[0] == "Página web"
    with pytest.raises(DatoInvalido):
        proc.cambiar(con, web["codigo"], nombre="Concurso")               # ya existe otra con ese nombre
    proc.cambiar(con, web["codigo"], activa=False)
    assert "Página web" not in [p["nombre"] for p in proc.lista(con)]
    assert proc.resolver(con, "Concurso", "") == "Concurso"
    assert proc.resolver(con, "", "Revista") == "Revista" and proc.buscar(con, "revista")
    assert proc.resolver(con, "", "") is None
    with pytest.raises(DatoInvalido):
        proc.resolver(con, "No está en la lista", "")


def test_alta_cabecera_y_datos_del_estudio(tmp_path, copia_demo, entrar):
    from cerengest.web import crear_app

    con, rec = copia_demo(tmp_path)
    c = entrar(crear_app(con, rec))
    html = c.get("/expedientes", headers=H).get_data(as_text=True)
    assert re.search(r"<option ?>Recomendación</option>", html) and "procedencia_otra" in html
    token = re.search(r'name="_token" value="([^"]+)"', html)[1]
    c.post("/expedientes/nuevo", headers=H, data={"_token": token, "codigo": "E26_090", "titulo": "Nuevo",
                                                  "procedencia": "", "procedencia_otra": "Feria"})
    e = con.execute("SELECT id, procedencia FROM expedientes WHERE codigo = 'E26_090'").fetchone()
    assert e["procedencia"] == "Feria" and proc.buscar(con, "feria")
    assert 'action="/expedientes/' + e["id"] + '/procedencia"' in c.get(f"/expedientes/{e['id']}", headers=H).get_data(as_text=True)
    c.post(f"/expedientes/{e['id']}/procedencia", headers=H, data={"_token": token, "procedencia": "Concurso"})
    assert con.execute("SELECT procedencia FROM expedientes WHERE id = ?", (e["id"],)).fetchone()[0] == "Concurso"
    assert "Procedencia de los encargos" in c.get("/estudio?seccion=listas", headers=H).get_data(as_text=True)
    c.post("/procedencias", headers=H, data={"_token": token, "nueva": "Redes sociales"})
    assert proc.buscar(con, "redes sociales")
