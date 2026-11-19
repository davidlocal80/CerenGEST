"""P20, parte 1 (tarea 3): fotos y notas de voz de `Entrada/Visitas` al diario de obra."""

import re

import pytest

from cerengest import expedientes as exp
from cerengest import obra
from cerengest import usuarios as us
from cerengest import visitas_movil as vm
from cerengest.terceros import DatoInvalido
from cerengest.web import crear_app
from test_permisos import como

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


@pytest.fixture
def base(con, tmp_path):
    us.crear(con, "david", "David", "socio")
    us.crear(con, "colab", "Colab", "colaborador")
    e1 = exp.crear_expediente(con, "E26_060", "Dirección de obra de vivienda", categoria="EDIFICACION",
                              estado="encargo")
    e2 = exp.crear_expediente(con, "E26_061", "Reforma de local", categoria="EDIFICACION", estado="encargo")
    us.asignar_expediente(con, "colab", e1)
    entrada = tmp_path / "recibidos" / "Entrada" / "Visitas"
    entrada.mkdir(parents=True)
    (entrada / "PXL_20261103_101500.jpg").write_bytes(PNG)
    (entrada / "IMG-20261103-WA0007.png").write_bytes(PNG + b"1")
    (entrada / "Nota de voz 2026-11-03.m4a").write_bytes(b"audio de la visita")
    (entrada / "leeme.txt").write_text("no es una foto")
    (entrada / "programa.exe").write_bytes(b"MZ")
    (entrada / "Otra").mkdir()
    return {"con": con, "e1": e1, "e2": e2, "recibidos": tmp_path / "recibidos", "entrada": entrada,
            "expedientes": tmp_path / "1_ACTIVIDAD"}


def test_pendientes_solo_fotos_y_audio(base):
    lista = vm.pendientes(base["recibidos"])
    assert [(f["nombre"], f["clase"], f["fecha"]) for f in lista] == [
        ("IMG-20261103-WA0007.png", "foto", "2026-11-03"), ("Nota de voz 2026-11-03.m4a", "audio", "2026-11-03"),
        ("PXL_20261103_101500.jpg", "foto", "2026-11-03")]
    assert vm.fecha_propuesta(lista) == "2026-11-03"
    assert vm.pendientes(None) == [] and vm.pendientes(base["recibidos"] / "no-existe") == []
    assert ".pdf" not in vm.EXTENSIONES and ".m4a" in vm.EXTENSIONES and ".jpg" in vm.EXTENSIONES


def test_recoger_crea_la_visita_con_sus_adjuntos_y_aparta_los_originales(base):
    con, e1 = base["con"], base["e1"]
    nombres = ["PXL_20261103_101500.jpg", "Nota de voz 2026-11-03.m4a"]
    r = vm.recoger(con, e1, base["expedientes"], base["recibidos"], nombres, fecha="2026-11-03",
                   texto="Forjado de planta primera hormigonado", asistentes="Constructor",
                   proxima_visita="2026-11-10")
    assert (r["fotos"], r["audios"], r["sin_mover"]) == (1, 1, [])
    (v,) = obra.diario(con, e1)
    assert (v["id"], v["clase"], v["fecha"], v["texto"], v["proxima_visita"]) == (
        r["entrada"], "visita", "2026-11-03", "Forjado de planta primera hormigonado", "2026-11-10")
    assert [a["clase"] for a in v["adjuntos"]] == ["foto", "audio"]
    dia = base["expedientes"] / "E26_060" / "05_OBRA" / "Diario" / "2026-11-03"
    assert sorted(p.name for p in dia.iterdir()) == ["20261103_E26_060_visita_01.jpg",
                                                     "20261103_E26_060_visita_02.m4a"]      # nombres del programa
    assert (dia / "20261103_E26_060_visita_02.m4a").read_bytes() == b"audio de la visita"
    # Los originales ya no esperan: están apartados, con nombre nuevo; lo demás no se ha tocado.
    assert [f["nombre"] for f in vm.pendientes(base["recibidos"])] == ["IMG-20261103-WA0007.png"]
    apartados = sorted(p.name for p in (base["entrada"] / "Importados").iterdir())
    assert len(apartados) == 2 and all(re.fullmatch(r"\d{8}-\d{6}_0[12]\.(jpg|m4a)", n) for n in apartados)
    assert (base["entrada"] / "leeme.txt").exists() and (base["entrada"] / "programa.exe").exists()
    # Sin texto: se anota una frase con lo recogido.
    vm.recoger(con, e1, base["expedientes"], base["recibidos"], ["IMG-20261103-WA0007.png"])
    assert obra.diario(con, e1)[0]["texto"] == "Visita de obra. Recogido del móvil: 1 foto(s)."


def test_no_recoge_nada_que_no_sea_de_la_entrada(base):
    con, e1 = base["con"], base["e1"]
    args = (con, e1, base["expedientes"], base["recibidos"])
    for malo in (["../../secreto.jpg"], ["Otra/x.jpg"], ["leeme.txt"], ["programa.exe"], ["no-esta.jpg"], []):
        with pytest.raises(DatoInvalido):
            vm.recoger(*args, malo)
    with pytest.raises(DatoInvalido, match="expediente"):
        vm.recoger(con, "", base["expedientes"], base["recibidos"], ["PXL_20261103_101500.jpg"])
    with pytest.raises(DatoInvalido, match="No existe ese expediente"):
        vm.recoger(con, "no-existe", base["expedientes"], base["recibidos"], ["PXL_20261103_101500.jpg"])
    with pytest.raises(DatoInvalido, match="carpeta de expedientes"):
        vm.recoger(con, e1, None, base["recibidos"], ["PXL_20261103_101500.jpg"])
    with pytest.raises(DatoInvalido, match="Fecha no válida"):
        vm.recoger(*args, ["PXL_20261103_101500.jpg"], fecha="ayer")
    # Ningún intento ha dejado nada en el diario ni ha movido archivos.
    assert obra.diario(con, e1) == [] and len(vm.pendientes(base["recibidos"])) == 3
    assert not (base["entrada"] / "Importados").exists()


def _token(html: str) -> str:
    return re.search(r'name="_token" value="([^"]+)"', html).group(1)


def test_pantalla_y_alcance_del_colaborador(base, entrar):
    con = base["con"]
    app = crear_app(con, carpeta_recibidos=base["recibidos"], carpeta_documentos=base["expedientes"])
    c = como(app, entrar, "colab")
    html = c.get("/encargos/visitas-movil").get_data(as_text=True)
    assert "PXL_20261103_101500.jpg" in html and "Nota de voz" in html and "leeme.txt" not in html
    assert "E26_060" in html and "E26_061" not in html                    # solo sus expedientes
    assert 'value="2026-11-03"' in html and len(vm.pendientes(base["recibidos"])) == 3      # el GET no mueve nada
    t = _token(html)
    datos = {"archivo": ["PXL_20261103_101500.jpg", "Nota de voz 2026-11-03.m4a"], "fecha": "2026-11-03",
             "texto": "Visita del colaborador"}
    assert c.post("/encargos/visitas-movil/recoger", data={**datos, "expediente": base["e1"]}).status_code == 403
    r = c.post("/encargos/visitas-movil/recoger", data={**datos, "_token": t, "expediente": base["e2"]})
    assert r.status_code == 404 and obra.diario(con, base["e2"]) == []     # el expediente ajeno no existe para él
    assert len(vm.pendientes(base["recibidos"])) == 3
    r = c.post("/encargos/visitas-movil/recoger", data={**datos, "_token": t, "expediente": base["e1"]})
    assert r.status_code == 302
    (v,) = obra.diario(con, base["e1"])
    assert v["texto"] == "Visita del colaborador" and len(v["adjuntos"]) == 2 and v["usuario_id"] == "colab"
    html = c.get("/encargos/visitas-movil").get_data(as_text=True)
    assert "Visita anotada en el diario de obra con 1 foto(s) y 1 nota(s) de voz" in html
    assert f"/encargos/{base['e1']}/diario" in c.get("/encargos/obras").get_data(as_text=True)
    # Quien no tiene el seguimiento de encargos no entra.
    us.crear(con, "gestoria", "Asesoría", "asesoria")
    assert como(app, entrar, "gestoria").get("/encargos/visitas-movil").status_code == 403
