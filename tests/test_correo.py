"""Correos de Outlook al expediente, filtros contra la suplantación y borradores (P8, tarea 2).

Outlook no se abre nunca: `conftest._sin_outlook` lo da por no instalado y aquí se sustituyen sus funciones.
"""

import re

import pytest

from cerengest import correo, lector, outlook, recibidos
from cerengest import expedientes as exp
from cerengest import terceros as ter
from cerengest.correo import Mensaje
from cerengest.terceros import DatoInvalido

H = {"Host": "127.0.0.1"}
IBAN_A = "ES9121000418450200051332"      # IBAN de ejemplo de la documentación bancaria (no es de nadie del estudio)
IBAN_B = "ES7921000813610123456789"


@pytest.fixture
def base(con):
    cli = ter.crear_tercero(con, nombre="Lucía Prueba", email="lucia@ejemplo-cliente.es", es_cliente=1)
    prov = ter.crear_tercero(con, nombre="Suministros Inventados SL", email="facturas@suministros-inventados.com",
                             es_proveedor=1)
    con.execute("UPDATE terceros SET iban = ? WHERE id = ?", (IBAN_A, prov))
    e1 = exp.crear_expediente(con, "E26_031", "Casa", cliente_id=cli, estado="encargo")
    e2 = exp.crear_expediente(con, "E26_040", "Otro", estado="encargo")
    con.execute("INSERT INTO metadatos (clave, valor) VALUES ('email', 'estudio@ceren-inventado.es')"
                " ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor")
    return con, {"cli": cli, "prov": prov, "e1": e1, "e2": e2}


def _m(**kw):
    datos = dict(id_outlook="<1@x>", fecha="2026-11-19T10:30", de_nombre="Lucía", de_direccion="lucia@ejemplo-cliente.es",
                 para="estudio@ceren-inventado.es", asunto="Planos", cuerpo="Hola", adjuntos=[], cabeceras="",
                 carpeta="entrada", entry_id="AAA")
    datos.update(kw)
    return Mensaje(**datos)


# --- Análisis ---------------------------------------------------------------------------------------------------------

def test_propone_por_codigo_si_el_remitente_es_conocido(base):
    con, t = base
    a = correo.analizar(con, _m(asunto="RE: E26_040 planos de cubierta"))
    assert a["propuesto"] == t["e2"] and "E26_040" in a["motivo"] and not a["peligro"] and not a["avisos"]


def test_desconocido_con_codigo_no_se_propone(base):
    con, _ = base
    a = correo.analizar(con, _m(de_direccion="alguien@desconocido.net", asunto="Factura E26_040"))
    assert a["propuesto"] is None and any("Remitente desconocido" in x for x in a["avisos"])


def test_cliente_de_un_unico_expediente_abierto(base):
    con, t = base
    a = correo.analizar(con, _m(asunto="Una duda"))
    assert a["propuesto"] == t["e1"] and "único expediente" in a["motivo"]


def test_enviado_por_nosotros_se_propone_por_codigo(base):
    con, t = base
    a = correo.analizar(con, _m(carpeta="enviados", de_direccion="estudio@ceren-inventado.es",
                                para="Lucía", para_direcciones=["lucia@ejemplo-cliente.es"], asunto="Entrega E26_040"))
    assert a["propuesto"] == t["e2"] and a["enviado"] and a["conocido"] and not a["avisos"]
    assert a["tercero"] == t["cli"]                                  # el cliente al que va


def test_p27_enviado_a_un_desconocido_no_es_conocido(base):
    con, _ = base
    a = correo.analizar(con, _m(carpeta="enviados", de_direccion="estudio@ceren-inventado.es",
                                para="otro@sitio.es", asunto="Entrega E26_031"))
    assert a["enviado"] and not a["conocido"] and a["propuesto"] is None


def test_firma_del_servidor_que_falla(base):
    con, _ = base
    cab = ("Received: from x\r\nAuthentication-Results: mx.ejemplo.es;\r\n spf=fail smtp.mailfrom=ejemplo-cliente.es;"
           "\r\n dkim=pass header.d=ejemplo-cliente.es; dmarc=fail\r\nSubject: x\r\n")
    assert correo.autenticacion(cab) == {"spf": "fail", "dkim": "pass", "dmarc": "fail"}
    a = correo.analizar(con, _m(cabeceras=cab))
    assert a["peligro"] and "SPF, DMARC" in a["avisos"][0]
    assert correo.autenticacion("Received-SPF: softfail (dominio)\n") == {"spf": "softfail"}


def test_dominio_parecido_y_nombre_enganoso(base):
    con, _ = base
    a = correo.analizar(con, _m(de_direccion="facturas@suministros-inventad0s.com"))
    assert a["peligro"] and any("se parece mucho a «suministros-inventados.com»" in x for x in a["avisos"])
    a = correo.analizar(con, _m(de_direccion="facturas@suministrosinventados.com"))
    assert a["peligro"]
    a = correo.analizar(con, _m(de_nombre="lucia@ejemplo-cliente.es", de_direccion="x@malo.ru"))
    assert a["peligro"] and any("muestra «lucia@ejemplo-cliente.es»" in x for x in a["avisos"])
    # Un dominio público distinto no es «parecido» a otro público.
    ter.crear_tercero(con, nombre="Con gmail", email="alguien@gmail.com", es_cliente=1)
    assert not correo.analizar(con, _m(de_direccion="otro@gmail.es"))["peligro"]


def test_adjuntos_que_no_se_guardan(base):
    con, _ = base
    a = correo.analizar(con, _m(adjuntos=["factura.pdf", "factura.pdf.exe", "macro.xlsm", "planos.zip", "ver.html"]))
    assert [x["se_guarda"] for x in a["adjuntos"]] == [True, False, False, False, False]
    assert any("no se guardan" in x for x in a["avisos"])


def test_alcance_del_usuario(base):
    """Un usuario que solo ve sus expedientes no recibe propuestas de los demás."""
    from cerengest import usuarios as us

    con, t = base
    us.crear(con, "colab", "Colaborador", "colaborador", alcance="asignados")
    us.asignar_expediente(con, "colab", t["e1"])
    a = correo.analizar(con, _m(asunto="E26_040"), "colab")      # E26_040 no lo ve: queda el de su cliente
    assert a["propuesto"] == t["e1"] and "E26_040" not in a["motivo"]
    assert correo.analizar(con, _m(asunto="E26_031"), "colab")["propuesto"] == t["e1"]


# --- Archivar -------------------------------------------------------------------------------------------------------

def _guardar(destino, adjuntos):
    (destino / "mensaje.msg").write_bytes(b"MSG")
    for a in adjuntos:
        (destino / a).write_bytes(b"%PDF-1.4 " + a.encode())
    return list(adjuntos)


def test_archivar_una_sola_vez(base, tmp_path):
    con, t = base
    m = _m(asunto="RE: Planos: versión 2", adjuntos=["plano.pdf", "virus.exe"])
    id_c = correo.archivar(con, m, t["e1"], tmp_path, _guardar)
    carpeta = tmp_path / "E26_031" / "Correos" / "20261119_Planos_versión_2"
    assert (carpeta / "mensaje.msg").exists() and (carpeta / "plano.pdf").exists()
    assert not (carpeta / "virus.exe").exists()
    (c,) = correo.de_expediente(con, t["e1"])
    assert c["id"] == id_c and c["adjuntos"] == "plano.pdf" and c["de"] == "Lucía <lucia@ejemplo-cliente.es>"
    with pytest.raises(DatoInvalido, match="ya está archivado en E26_031"):
        correo.archivar(con, m, t["e2"], tmp_path, _guardar)
    assert correo.analizar(con, m)["archivado"] == {"tercero_id": t["cli"], "expediente_id": t["e1"]}
    # Otro correo con el mismo asunto y día va a otra carpeta.
    correo.archivar(con, _m(id_outlook="<2@x>", asunto="Planos: versión 2"), t["e1"], tmp_path, _guardar)
    assert (carpeta.parent / "20261119_Planos_versión_2_2").is_dir()


def test_archivar_que_falla_no_deja_nada(base, tmp_path):
    con, t = base

    def falla(destino, adjuntos):
        (destino / "mensaje.msg").write_bytes(b"a medias")
        raise OSError("Outlook ocupado")

    with pytest.raises(OSError):
        correo.archivar(con, _m(), t["e1"], tmp_path, falla)
    assert not correo.de_expediente(con, t["e1"]) and not list((tmp_path / "E26_031" / "Correos").iterdir())
    with pytest.raises(DatoInvalido, match="Elige el cliente o proveedor"):
        correo.archivar(con, _m(), "", tmp_path, _guardar)
    with pytest.raises(DatoInvalido, match="carpeta de expedientes"):
        correo.archivar(con, _m(), t["e1"], None, _guardar)


def test_llevar_a_recibidos(base, tmp_path):
    con, t = base
    rec = tmp_path / "recibidos"
    id_c = correo.archivar(con, _m(adjuntos=["fra.pdf", "foto.jpg"]), t["e1"], tmp_path, _guardar)
    with pytest.raises(DatoInvalido, match="no es un proveedor") as ex:
        correo.llevar_a_recibidos(con, id_c, "fra.pdf", tmp_path, rec)
    assert ex.value.campo == "confirmado"
    with pytest.raises(DatoInvalido, match="Solo se llevan"):
        correo.llevar_a_recibidos(con, id_c, "foto.jpg", tmp_path, rec, confirmado=True)
    with pytest.raises(DatoInvalido, match="no es de este correo"):
        correo.llevar_a_recibidos(con, id_c, "otro.pdf", tmp_path, rec, confirmado=True)
    id_d = correo.llevar_a_recibidos(con, id_c, "fra.pdf", tmp_path, rec, confirmado=True)
    assert recibidos.obtener(con, id_d)["origen"] == "correo"
    # De un proveedor dado de alta no hace falta confirmar.
    id_c2 = correo.archivar(con, _m(id_outlook="<3@x>", de_direccion="facturas@suministros-inventados.com",
                                    adjuntos=["f2.pdf"]), t["e1"], tmp_path, _guardar)
    assert correo.llevar_a_recibidos(con, id_c2, "f2.pdf", tmp_path, rec)


def test_aviso_si_cambia_la_cuenta_del_proveedor(base):
    con, t = base
    texto = f"Factura 12\nPague en la cuenta {IBAN_B[:4]} {IBAN_B[4:8]} {IBAN_B[8:12]} {IBAN_B[12:16]} " \
            f"{IBAN_B[16:20]} {IBAN_B[20:]}\nES00 1234 nada"
    assert lector.ibanes_del_texto(texto) == [IBAN_B]
    aviso = recibidos.aviso_cuenta(con, t["prov"], [IBAN_B])
    assert aviso and "…6789" in aviso and "…1332" in aviso
    assert recibidos.aviso_cuenta(con, t["prov"], [IBAN_A]) is None            # la de siempre
    assert recibidos.aviso_cuenta(con, t["prov"], []) is None                 # la factura no trae cuenta
    assert recibidos.aviso_cuenta(con, t["cli"], [IBAN_B]) is None            # sin cuenta anotada: nada que comparar


# --- Seguimiento de presupuestos y borradores ----------------------------------------------------------------------

def test_plantilla_de_seguimiento(base):
    con, _ = base
    assert correo.plantilla_seguimiento(con)[0] == correo.SEGUIMIENTO_ASUNTO
    correo.guardar_plantilla_seguimiento(con, "Sobre {expediente}", "Hola {cliente}")
    assert correo.plantilla_seguimiento(con) == ("Sobre {expediente}", "Hola {cliente}")
    with pytest.raises(DatoInvalido, match="Hueco desconocido") as ex:
        correo.guardar_plantilla_seguimiento(con, "x", "Hola {nombre}")
    assert ex.value.campo == "cuerpo"
    with pytest.raises(DatoInvalido):
        correo.guardar_plantilla_seguimiento(con, "", "x")


def test_sin_outlook_el_borrador_lo_dice(base):
    assert outlook.disponible()[0] is False
    with pytest.raises(DatoInvalido, match="Outlook clásico"):
        correo.borrador("a@b.es", "x", "y")


def test_migracion_m54(tmp_path, monkeypatch):
    from cerengest import entidad, esquema

    monkeypatch.setattr(esquema, "VERSION_ACTUAL", 53)
    con, _ = entidad.crear_entidad(tmp_path, "m54", "M54", "comunidad_bienes")
    monkeypatch.setattr(esquema, "VERSION_ACTUAL", len(esquema.MIGRACIONES))
    esquema.migrar(con)
    assert con.execute("SELECT count(*) FROM correos").fetchone()[0] == 0
    assert con.execute("SELECT count(*) FROM plantillas_correo").fetchone()[0] == 0
    con.close()


# --- Web -------------------------------------------------------------------------------------------------------------

def _token(html):
    return re.search(r'name="_token" value="([^"]+)"', html).group(1)


@pytest.fixture
def web(tmp_path, copia_demo, entrar):
    from cerengest.web import crear_app

    con, rec = copia_demo(tmp_path / "e")
    carpeta = tmp_path / "1_ACTIVIDAD"
    carpeta.mkdir()
    c = entrar(crear_app(con, rec, carpeta_documentos=carpeta, carpeta_recibidos=tmp_path / "recibidos"))
    yield c, con, carpeta
    con.close()


def test_pantalla_sin_outlook(web):
    c, _, _ = web
    html = c.get("/correos", headers=H).get_data(as_text=True)
    assert "Outlook clásico" in html and "Correos/Entrada" in html


def test_pantalla_y_archivar_con_outlook_falso(web, monkeypatch):
    c, con, carpeta = web
    e = con.execute("SELECT id, codigo, cliente_id FROM expedientes WHERE cliente_id IS NOT NULL LIMIT 1").fetchone()
    con.execute("UPDATE terceros SET email = 'cliente@inventado.es' WHERE id = ?", (e["cliente_id"],))
    m = _m(de_direccion="cliente@inventado.es", asunto=f"Planos {e['codigo']}", adjuntos=["plano.pdf"],
           cuerpo="<script>alert(1)</script>")
    monkeypatch.setattr(outlook, "disponible", lambda: (True, ""))
    monkeypatch.setattr(outlook, "mensajes", lambda dias: [m])

    def archivar(con_, entry_id, carpeta_ol, id_e, carpeta_exp, id_t=None, usuario=None):
        assert (entry_id, carpeta_ol) == ("AAA", "entrada")
        return correo.archivar(con_, m, id_e, carpeta_exp, _guardar, id_t, usuario)

    monkeypatch.setattr(outlook, "archivar_desde_outlook", archivar)
    html = c.get("/correos?dias=7", headers=H).get_data(as_text=True)
    assert f'<option value="{e["id"]}" selected>' in html and "&lt;script&gt;" in html and "<script>alert" not in html
    r = c.post("/correos/archivar", data={"_token": _token(html), "entry_id": "AAA", "carpeta": "entrada",
                                          "expediente": e["id"]}, headers=H)
    assert r.status_code == 302 and len(correo.de_expediente(con, e["id"])) == 1
    html = c.get("/correos", headers=H).get_data(as_text=True)
    assert f"Ya archivado en {e['codigo']} · " in html
    html = c.get(f"/expedientes/{e['id']}", headers=H).get_data(as_text=True)
    assert "Correos archivados (1)" in html and "Llevar a recibidos" in html
    (id_c,) = [x["id"] for x in correo.de_expediente(con, e["id"])]
    r = c.post(f"/correos/{id_c}/recibidos", data={"_token": _token(html), "adjunto": "plano.pdf", "confirmado": "1"},
               headers=H)
    assert r.status_code == 302
    assert con.execute("SELECT count(*) FROM documentos_recibidos WHERE origen = 'correo'").fetchone()[0] == 1


def test_seguimiento_y_reclamacion_en_outlook(web, monkeypatch):
    c, con, _ = web
    hechos = []
    monkeypatch.setattr(outlook, "disponible", lambda: (True, ""))
    monkeypatch.setattr(outlook, "borrador", lambda *a: hechos.append(a))
    html = c.get("/presupuestos", headers=H).get_data(as_text=True)
    assert "Borrador de seguimiento en Outlook" in html
    (id_p,) = con.execute("SELECT id FROM presupuestos WHERE estado = 'enviado' ORDER BY fecha_envio LIMIT 1").fetchone()
    c.post(f"/presupuestos/{id_p}/seguimiento", data={"_token": _token(html)}, headers=H)
    assert len(hechos) == 1 and hechos[0][1].startswith("Presupuesto E26_")
    # Plantilla editable desde Datos del estudio.
    html = c.get("/estudio", headers=H).get_data(as_text=True)
    c.post("/estudio/plantilla-seguimiento", data={"_token": _token(html), "asunto": "Seguimos {expediente}",
                                                   "cuerpo": "Hola {cliente}"}, headers=H)
    assert correo.plantilla_seguimiento(con) == ("Seguimos {expediente}", "Hola {cliente}")
    # Reclamación de una factura vencida, como borrador de Outlook.
    from datetime import date, timedelta

    from cerengest import operaciones as op

    cli = con.execute("SELECT id FROM terceros WHERE es_cliente = 1 LIMIT 1").fetchone()[0]
    hace = (date.today() - timedelta(days=90)).isoformat()
    id_f = op.apuntar(con, "factura_emitida", {"fecha": hace, "numero": "F99_001", "tercero": cli, "base": "100",
                                               "iva_pct": "21"})
    html = c.get("/contabilidad/cobros", headers=H).get_data(as_text=True)
    assert "Borrador en Outlook" in html
    c.post("/contabilidad/cobros/reclamar", data={"_token": _token(html), "factura": id_f, "como": "outlook"},
           headers=H)
    assert len(hechos) == 2 and "F99_001" in hechos[1][1]
    assert con.execute("SELECT count(*) FROM reclamaciones WHERE operacion_id = ?", (id_f,)).fetchone()[0] == 1

    def falla(*a):
        raise DatoInvalido("Outlook no ha podido crear el borrador: ocupado")

    monkeypatch.setattr(outlook, "borrador", falla)
    c.post("/contabilidad/cobros/reclamar", data={"_token": _token(html), "factura": id_f, "como": "outlook"},
           headers=H)
    assert con.execute("SELECT count(*) FROM reclamaciones WHERE operacion_id = ?", (id_f,)).fetchone()[0] == 1


def test_p19_ayuda_para_pedir_las_facturas_por_correo(web):
    """P19, tarea 6: en la bandeja de recibidos, el texto para pedir a los proveedores el PDF con el código del
    expediente en el asunto (lo demás ya lo hace P8: proponer por código y «Llevar a recibidos»)."""
    c = web[0]
    html = c.get("/recibidos").get_data(as_text=True)
    assert "pedir-a-proveedores" in html and "código del expediente" in html
