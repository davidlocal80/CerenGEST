"""P20, parte 1: partes de horas y fichajes por archivo desde el móvil."""

import re
from datetime import date

import pytest

from cerengest import expedientes as exp
from cerengest import horas
from cerengest import movil_archivos as ma
from cerengest import personas
from cerengest import usuarios as us
from cerengest.terceros import DatoInvalido
from cerengest.web import crear_app
from test_permisos import como

HOY = date(2026, 10, 31)
MES = "2026-10"


@pytest.fixture
def estudio(con, tmp_path):
    """Un socio (david), una empleada (ana) y un colaborador (colab) que solo ve E26_001."""
    us.crear(con, "david", "David", "socio")
    us.crear(con, "ana", "Ana", "empleado")
    us.crear(con, "colab", "Colab", "colaborador", niveles={"horas": 2, "obra": 2})
    d = {"con": con, "recibidos": tmp_path / "recibidos"}
    for usuario, nombre in [("david", "David"), ("ana", "Ana"), ("colab", "Colab")]:
        d[usuario] = personas.crear(con, nombre, usuario_id=usuario)
    d["e1"] = exp.crear_expediente(con, "E26_001", "Vivienda en Segovia", estado="encargo")
    d["e2"] = exp.crear_expediente(con, "E26_002", "Nave en Ávila", estado="encargo")
    d["e3"] = exp.crear_expediente(con, "E26_003", "Informe archivado", estado="archivado")
    us.asignar_expediente(con, "colab", d["e1"])
    return d


def escribir(d, usuario, lineas, clase="horas", mes=MES, codificacion="utf-8"):
    ruta = ma.ruta_archivo(d["recibidos"], clase, usuario, mes)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text("\n".join(lineas) + "\n", encoding=codificacion)
    return ruta


DIEZ = ["# Partes de Ana",
        "2026-10-01; E26_001; 2,5; Planos de planta",           # línea 2
        "02/10/2026; e26_002; 3; Visita",                       # 3: fecha a la española y código en minúsculas
        "3; GESTION; 1:30; Correo; con punto y coma",           # 4: solo el día, horas H:MM y «;» en la nota
        "05/10; E26_001; 4",                                    # 5: sin nota
        "",
        "2026-10-06; E26_999; 2; No existe",                    # 7: MAL (expediente)
        "2026-10-07; E26_001; muchas; Texto",                   # 8: MAL (horas)
        "2026-10-08; FORMACION; 2 h; Curso",                    # 9
        "2026-10-09; E26_001; 1.25; Mediciones",                # 10
        "2026-10-13; E26_002; 6; Proyecto",                     # 11
        "2026-10-14; COMERCIAL; 0,5; Llamada"]                  # 12


def test_archivo_del_mes_con_los_expedientes_de_la_persona(estudio):
    con, rec = estudio["con"], estudio["recibidos"]
    ruta = ma.crear_archivo_horas(con, rec, "colab", MES)
    assert ruta == rec / "Entrada" / "Horas" / "horas_colab_2026-10.txt"
    texto = ruta.read_text(encoding="utf-8")
    assert "Partes de horas de Colab · octubre de 2026" in texto
    assert "E26_001  Vivienda en Segovia" in texto and "E26_002" not in texto      # solo lo que ve
    assert "GESTION" in texto and "fecha; expediente o actividad; horas; nota" in texto
    assert ma.leer_horas(con, rec, "colab", MES, HOY)["lineas"] == []               # la ayuda no son partes
    ruta.write_text(texto + "2026-10-01; E26_001; 2; Mío\n", encoding="utf-8")
    with pytest.raises(DatoInvalido, match="Ya existe"):                            # nunca pisa lo escrito
        ma.crear_archivo_horas(con, rec, "colab", MES)
    assert "Mío" in ruta.read_text(encoding="utf-8")
    socio = ma.crear_archivo_horas(con, rec, "david", MES).read_text(encoding="utf-8")
    assert "E26_001" in socio and "E26_002" in socio and "E26_003" not in socio     # los abiertos, no el archivado


def test_diez_lineas_dos_mal_importa_ocho_y_no_duplica(estudio):
    """Criterio de aceptación de la fase."""
    con, rec = estudio["con"], estudio["recibidos"]
    escribir(estudio, "ana", DIEZ)
    p = ma.leer_horas(con, rec, "ana", MES, HOY)
    assert (p["nueva"], p["error"], p["importada"], p["repetida"]) == (8, 2, 0, 0)
    errores = {x.numero: x.mensaje for x in p["lineas"] if x.estado == "error"}
    assert set(errores) == {7, 8}
    assert errores[7] == "Línea 7: «E26_999» no es uno de tus expedientes abiertos ni una actividad."
    assert errores[8].startswith("Línea 8: «muchas» no son unas horas")
    assert horas.partes(con, persona_id=estudio["ana"]) == []                       # leer no apunta nada
    assert con.execute("SELECT count(*) FROM importaciones_movil").fetchone()[0] == 0

    r = ma.apuntar_horas(con, rec, "ana", MES, p["huella"], HOY)
    assert r == {"apuntadas": 8, "errores": 2, "repetidas": 0}
    partes = {(x["fecha"], x["codigo"] or x["actividad"], x["horas"], x["nota"])
              for x in horas.partes(con, persona_id=estudio["ana"])}
    assert partes == {("2026-10-01", "E26_001", 2.5, "Planos de planta"), ("2026-10-02", "E26_002", 3.0, "Visita"),
                      ("2026-10-03", "GESTION", 1.5, "Correo; con punto y coma"), ("2026-10-05", "E26_001", 4.0, None),
                      ("2026-10-08", "FORMACION", 2.0, "Curso"), ("2026-10-09", "E26_001", 1.25, "Mediciones"),
                      ("2026-10-13", "E26_002", 6.0, "Proyecto"), ("2026-10-14", "COMERCIAL", 0.5, "Llamada")}
    filas = con.execute("SELECT clase, persona_id, archivo, linea, resultado FROM importaciones_movil ORDER BY linea"
                        ).fetchall()
    assert [f["linea"] for f in filas] == [2, 3, 4, 5, 9, 10, 11, 12]
    assert {f["archivo"] for f in filas} == {"horas_ana_2026-10.txt"} and all(f["resultado"] for f in filas)

    # Al volver a recogerlo: nada nuevo, las ocho constan como apuntadas y no se duplica nada.
    p2 = ma.leer_horas(con, rec, "ana", MES, HOY)
    assert (p2["nueva"], p2["error"], p2["importada"]) == (0, 2, 8)
    with pytest.raises(DatoInvalido, match="nada nuevo"):
        ma.apuntar_horas(con, rec, "ana", MES, p2["huella"], HOY)
    assert len(horas.partes(con, persona_id=estudio["ana"])) == 8

    # La persona corrige una de las dos y añade otra: solo entran esas.
    escribir(estudio, "ana", [x.replace("E26_999", "E26_002") for x in DIEZ] + ["2026-10-15; E26_001; 3; Más"])
    p3 = ma.leer_horas(con, rec, "ana", MES, HOY)
    assert (p3["nueva"], p3["error"], p3["importada"]) == (2, 1, 8)
    assert ma.apuntar_horas(con, rec, "ana", MES, p3["huella"], HOY)["apuntadas"] == 2
    assert len(horas.partes(con, persona_id=estudio["ana"])) == 10


def test_no_apunta_si_el_archivo_cambio_desde_que_se_vio(estudio):
    con, rec = estudio["con"], estudio["recibidos"]
    escribir(estudio, "ana", ["2026-10-01; E26_001; 2; Uno"])
    vista = ma.leer_horas(con, rec, "ana", MES, HOY)["huella"]
    escribir(estudio, "ana", ["2026-10-01; E26_001; 2; Uno", "2026-10-02; E26_001; 20; Colado después"])
    with pytest.raises(DatoInvalido, match="ha cambiado"):
        ma.apuntar_horas(con, rec, "ana", MES, vista, HOY)
    with pytest.raises(DatoInvalido, match="ha cambiado"):
        ma.apuntar_horas(con, rec, "ana", MES, "", HOY)
    assert horas.partes(con, persona_id=estudio["ana"]) == []


def test_errores_de_fecha_horas_y_limite_del_dia(estudio):
    con, rec = estudio["con"], estudio["recibidos"]
    horas.registrar(con, "2026-10-20", estudio["ana"], 20, expediente_id=estudio["e1"])
    horas.registrar(con, "2026-10-21", estudio["ana"], 2, expediente_id=estudio["e1"], nota="A mano")
    escribir(estudio, "ana", [
        "2026-11-01; E26_001; 2; Otro mes",            # 1
        "31/02; E26_001; 2; No existe ese día",        # 2
        "2026-10-28; E26_001; 0; Cero",                # 3
        "2026-10-28; E26_001; 25; Demasiado",          # 4
        "2026-10-30; E26_001; 2; Mañana",              # 5
        "2026-10-28; E26_001",                         # (sin número: va la última)
        "2026-10-20; E26_001; 3; Ya había 20",         # 6: 23 horas ese día
        "2026-10-20; E26_002; 2; Pasaría de 24",       # 7
        "2026-10-21; E26_001; 2; A mano",              # 8: igual que uno apuntado en el PC
        "2026-10-22; E26_002; 1; Dos veces",           # 9
        "22; e26_002; 1,0; Dos veces",                 # 10: la misma escrita de otra forma
        "2026-10-23; E26_003; 1; Archivado",           # 11: no está abierto
    ])
    p = ma.leer_horas(con, rec, "ana", MES, date(2026, 10, 29))
    estados = {x.numero: (x.estado, x.mensaje) for x in p["lineas"]}
    assert "no es del mes de este archivo" in estados[1][1] and "no vale" in estados[2][1]
    assert "entre 0 y 24" in estados[3][1] and "entre 0 y 24" in estados[4][1]
    assert "todavía no ha llegado" in estados[5][1] and "faltan datos" in estados[6][1]
    assert estados[7][0] == "nueva" and "pasaría de 24 horas" in estados[8][1]
    assert estados[9][0] == "importada"
    assert estados[10][0] == "nueva" and estados[11] == ("repetida", "Línea 11: es igual que la línea 10; no se "
                                                         "apunta dos veces.")
    assert estados[12][0] == "error"
    assert ma.apuntar_horas(con, rec, "ana", MES, p["huella"], date(2026, 10, 29))["apuntadas"] == 2


def test_quien_solo_ve_lo_asignado_no_apunta_en_otros_expedientes(estudio):
    con, rec = estudio["con"], estudio["recibidos"]
    escribir(estudio, "colab", ["2026-10-01; E26_001; 2; Lo mío", "2026-10-01; E26_002; 2; No es mío",
                                "2026-10-01; E26_777; 2; No existe"])
    p = ma.leer_horas(con, rec, "colab", MES, HOY)
    assert [x.estado for x in p["lineas"]] == ["nueva", "error", "error"]
    # El mismo mensaje para el que existe y no ve que para el que no existe.
    assert p["lineas"][1].mensaje.replace("E26_002", "X").replace("Línea 2", "L") \
        == p["lineas"][2].mensaje.replace("E26_777", "X").replace("Línea 3", "L")
    assert "Nave" not in str(p)


def test_archivo_en_ansi_y_nombres_que_no_salen_de_la_carpeta(estudio):
    con, rec = estudio["con"], estudio["recibidos"]
    escribir(estudio, "ana", ["2026-10-01; E26_001; 2; Medición de la cubierta"], codificacion="cp1252")
    assert ma.leer_horas(con, rec, "ana", MES, HOY)["lineas"][0].datos["nota"] == "Medición de la cubierta"
    for usuario, mes in [("../david", MES), ("ana", "2026-13"), ("ana", "../../x"), ("", MES), ("Ana", MES)]:
        with pytest.raises(DatoInvalido):
            ma.ruta_archivo(rec, "horas", usuario, mes)
    with pytest.raises(DatoInvalido):
        ma.ruta_archivo(rec, "otra", "ana", MES)
    with pytest.raises(DatoInvalido, match="carpeta de recibidos"):
        ma.leer_horas(con, None, "ana", MES, HOY)
    us.crear(con, "sinpersona", "Sin persona", "empleado")
    escribir(estudio, "sinpersona", ["2026-10-01; E26_001; 2; x"])
    with pytest.raises(DatoInvalido, match="persona del estudio"):
        ma.leer_horas(con, rec, "sinpersona", MES, HOY)


def test_migracion_m62(tmp_path, monkeypatch):
    from cerengest import entidad, esquema
    from cerengest import sync_mapa as mapa

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 61)
    con, _ = entidad.crear_entidad(tmp_path, "m62", "M62", "comunidad_bienes")
    id_p = personas.crear(con, "Ana")
    horas.registrar(con, "2026-10-01", id_p, 2, actividad="GESTION")
    assert not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'importaciones_movil'").fetchone()
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    assert esquema.migrar(con) >= 62
    assert con.execute("SELECT count(*) FROM importaciones_movil").fetchone()[0] == 0
    assert con.execute("SELECT count(*) FROM partes_horas").fetchone()[0] == 1          # lo que había sigue
    with pytest.raises(Exception):
        con.execute("INSERT INTO importaciones_movil (id, clase, persona_id, archivo, linea, huella, creado)"
                    " VALUES ('x', 'otra', ?, 'a', 1, 'h', 'x')", (id_p,))
    assert mapa.sitio("importaciones_movil").modulo == "horas"
    con.close()


# --- Pantalla ---------------------------------------------------------------------------------------------------------

def _token(html: str) -> str:
    return re.search(r'name="_token" value="([^"]+)"', html).group(1)


@pytest.fixture
def web(estudio, tmp_path):
    con = estudio["con"]
    app = crear_app(con, carpeta_recibidos=estudio["recibidos"], carpeta_documentos=tmp_path / "expedientes",
                    carpeta_exportaciones=tmp_path / "exportaciones")
    return app, estudio


def test_pantalla_crear_y_apuntar(web, entrar):
    app, d = web
    con = d["con"]
    c = como(app, entrar, "ana")
    html = c.get(f"/horas/movil?mes={MES}").get_data(as_text=True)
    assert "horas_ana_2026-10.txt" in html and "Crear el archivo de este mes" in html
    assert 'name="de"' not in html.split("<h2>")[0]                        # quien no es socio no elige de quién
    t = _token(html)
    assert c.post("/horas/movil/crear", data={"mes": MES}).status_code == 403                  # sin _token
    assert c.post("/horas/movil/crear", data={"_token": t, "mes": MES}).status_code == 302
    ruta = ma.ruta_archivo(d["recibidos"], "horas", "ana", MES)
    assert ruta.is_file()
    ruta.write_text(ruta.read_text(encoding="utf-8") + "2026-10-01; E26_001; 2,5; Planos\n2026-10-02; NADA; 1; x\n",
                    encoding="utf-8")
    html = c.get(f"/horas/movil?mes={MES}").get_data(as_text=True)         # el GET no apunta
    assert "Apuntar 1 parte(s)" in html and "«NADA» no es uno de tus expedientes" in html
    assert horas.partes(con, persona_id=d["ana"]) == []
    huella = re.search(r'name="huella" value="([0-9a-f]{64})"', html).group(1)
    r = c.post("/horas/movil/apuntar", data={"_token": t, "mes": MES, "huella": huella})
    assert r.status_code == 302
    assert [(p["fecha"], p["horas"]) for p in horas.partes(con, persona_id=d["ana"])] == [("2026-10-01", 2.5)]
    html = c.get(f"/horas/movil?mes={MES}").get_data(as_text=True)
    assert "1 parte(s) de horas apuntados" in html and "Apuntar 1 parte(s)" not in html and "Ya apuntada" in html


def test_cada_uno_su_archivo_y_los_socios_el_de_todos(web, entrar):
    app, d = web
    con = d["con"]
    escribir(d, "david", ["2026-10-01; E26_002; 7; Parte del socio"])
    escribir(d, "ana", ["2026-10-01; E26_001; 1; Parte de Ana"])
    c = como(app, entrar, "ana")
    html = c.get(f"/horas/movil?mes={MES}&de=david").get_data(as_text=True)      # «de» no vale si no es socio
    assert "Parte de Ana" in html and "Parte del socio" not in html and "horas_david" not in html
    t = _token(html)
    huella_david = ma.leer_horas(con, d["recibidos"], "david", MES)["huella"]
    c.post("/horas/movil/apuntar", data={"_token": t, "mes": MES, "de": "david", "huella": huella_david})
    assert horas.partes(con, persona_id=d["david"]) == []                         # no ha apuntado el del socio
    # El colaborador (solo sus expedientes) entra a lo suyo y nada más.
    escribir(d, "colab", ["2026-10-01; E26_002; 2; Ajeno"])
    html = como(app, entrar, "colab").get(f"/horas/movil?mes={MES}").get_data(as_text=True)
    assert "no es uno de tus expedientes abiertos" in html and "Nave" not in html
    # El socio ve y apunta el de Ana.
    s = como(app, entrar, "david")
    html = s.get(f"/horas/movil?mes={MES}&de=ana").get_data(as_text=True)
    assert "Parte de Ana" in html and "horas_ana_2026-10.txt" in html
    huella = re.search(r'name="huella" value="([0-9a-f]{64})"', html).group(1)
    s.post("/horas/movil/apuntar", data={"_token": _token(html), "mes": MES, "de": "ana", "huella": huella})
    assert len(horas.partes(con, persona_id=d["ana"])) == 1
    assert s.get(f"/horas/movil?mes={MES}&de=nadie").status_code == 404
    assert s.get("/horas/movil?mes=2026-99").status_code == 200                  # mes mal escrito: aviso, no error
