"""P19, tarea 5: informe de estado para el cliente (sin horas, costes, márgenes ni notas internas)."""

import re
from datetime import date, timedelta

import pytest

from cerengest import informe_cliente as ic
from cerengest import notas, seguimiento
from cerengest import usuarios as us
from cerengest.bd import nuevo_id, transaccion
from cerengest.documentos import euros
from cerengest.plantillas_ejemplo import crear_si_faltan
from cerengest.web import crear_app

TODO = {m: 2 for m in us.MODULOS}


def _texto(ruta):
    from docx import Document

    return "\n".join(p.text for p in Document(str(ruta)).paragraphs)


@pytest.fixture
def demo(tmp_path, copia_demo):
    con, _ = copia_demo(tmp_path / "datos")
    crear_si_faltan(tmp_path / "plantillas")
    id_e = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_001'").fetchone()[0]
    yield con, id_e, tmp_path
    con.close()


def _secretos(con, id_e):
    """Todo lo interno de E26_001 que nunca debe salir: notas del bloc, de los pasos, del diario y de los trámites,
    horas apuntadas y sus notas, importes de los presupuestos y el coste hora del estudio."""
    textos = [n["texto"] for n in notas.lista(con, id_e) if n["texto"]]
    textos += [p["nota"] for p in seguimiento.pasos(con, id_e) if p["nota"]]
    textos += [t["nota"] for t in seguimiento.tramites(con, id_e) if t["nota"]]
    textos += [x[0] for x in con.execute("SELECT texto FROM obra_diario WHERE expediente_id = ? AND texto <> ''",
                                         (id_e,))]
    textos += [x[0] for x in con.execute("SELECT nota FROM partes_horas WHERE expediente_id = ? AND nota <> ''",
                                         (id_e,))]
    textos += [euros(p[0] / 100) for p in con.execute("SELECT base_cent FROM presupuestos WHERE expediente_id = ?",
                                                       (id_e,))]
    # los textos cortos («Anteproyecto») pueden coincidir con el nombre de un paso, que sí sale
    return [t for t in textos if len(t) > 25 or "€" in t or "NOTA-INTERNA" in t]


def test_el_informe_no_lleva_nada_interno(demo):
    con, id_e, tmp = demo
    marca = "NOTA-INTERNA-QUE-NO-DEBE-SALIR"
    notas.crear(con, id_e, clase="llamada", texto=marca)
    paso = seguimiento.pasos(con, id_e)[0]
    seguimiento.marcar_paso(con, paso["id"], True, nota="Ojo: el cliente paga tarde " + marca)
    with transaccion(con):
        con.execute("""INSERT INTO agenda_eventos (id, clase, titulo, fecha, expediente_id, visibilidad, usuario_id,
                       creado, modificado) VALUES (?, 'reunion', 'Privada del estudio', ?, ?, 'privado', 'david', 'x',
                       'x')""", (nuevo_id(), (date.today() + timedelta(days=3)).isoformat(), id_e))
    secretos = _secretos(con, id_e)
    assert marca in "\n".join(secretos) and len(secretos) >= 3
    archivos = ic.generar(con, id_e, TODO, claves=None, facturas=True, carpeta_plantillas=tmp / "plantillas",
                          carpeta_expedientes=tmp / "expedientes", pdf=False)
    (docx,) = archivos
    assert docx.parent.name == ic.SUBCARPETA
    texto = _texto(docx)
    assert "ESTADO DEL ENCARGO" in texto and "E26_001" in texto and "Encargo en curso" in texto
    for prohibido in secretos + ["Privada del estudio", "horas", "coste", "margen", "€/h", "rentab"]:
        assert prohibido.lower() not in texto.lower(), prohibido


def test_lineas_por_modulo_y_casillas(demo):
    con, id_e, tmp = demo
    d = ic.lineas(con, id_e, TODO)
    assert d["secciones"]["pasos_hechos"] and d["secciones"]["plazos"]
    # Sin el módulo de obra no salen pasos, plazos ni trámites; sin contabilidad, ni las facturas.
    solo = ic.lineas(con, id_e, {"expedientes": 1, "documentos": 2})
    for s in ("pasos_hechos", "pasos_siguientes", "plazos", "facturas"):
        assert solo["secciones"][s] == []
    # Solo lo que se deja marcado.
    plazo = d["secciones"]["plazos"][0]
    (docx,) = ic.generar(con, id_e, TODO, claves={plazo["clave"]}, carpeta_plantillas=tmp / "plantillas",
                         carpeta_expedientes=tmp / "expedientes", pdf=False)
    texto = _texto(docx)
    assert plazo["texto"] in texto and "TRABAJOS REALIZADOS" not in texto and "FACTURAS" not in texto
    # Un segundo informe del mismo día no pisa el primero.
    (otro,) = ic.generar(con, id_e, TODO, claves=set(), carpeta_plantillas=tmp / "plantillas",
                         carpeta_expedientes=tmp / "expedientes", pdf=False)
    assert otro != docx and len(ic.generados(con, id_e, tmp / "expedientes")) == 2


def test_facturas_solo_si_se_marca(demo):
    con, id_e, tmp = demo
    with transaccion(con):
        f = con.execute("SELECT id FROM operaciones WHERE tipo = 'factura_emitida' AND estado = 'activa' LIMIT 1"
                        ).fetchone()
        if f is None:
            pytest.skip("la demo no tiene facturas emitidas")
        con.execute("UPDATE operaciones SET expediente_id = ? WHERE id = ?", (id_e, f[0]))
    d = ic.lineas(con, id_e, TODO)
    assert d["secciones"]["facturas"]
    claves = {x["clave"] for s in d["secciones"].values() for x in s}
    (sin,) = ic.generar(con, id_e, TODO, claves=claves, facturas=False, carpeta_plantillas=tmp / "plantillas",
                        carpeta_expedientes=tmp / "expedientes", pdf=False)
    assert "Factura " not in _texto(sin)
    (con_f,) = ic.generar(con, id_e, TODO, claves=claves, facturas=True, carpeta_plantillas=tmp / "plantillas",
                          carpeta_expedientes=tmp / "expedientes", pdf=False)
    assert "Factura " in _texto(con_f)


def test_web_revisar_generar_y_correo(demo, entrar, monkeypatch):
    from cerengest import correo

    con, id_e, tmp = demo
    hechos = []
    monkeypatch.setattr(correo, "borrador", lambda para, asunto, cuerpo, adjuntos=(): hechos.append((asunto, adjuntos)))
    app = crear_app(con, carpeta_recibidos=tmp / "recibidos", carpeta_documentos=tmp / "expedientes",
                    carpeta_plantillas=tmp / "plantillas")
    c = entrar(app)
    html = c.get(f"/expedientes/{id_e}/informe-cliente").get_data(as_text=True)
    assert "Informe de estado para el cliente" in html and 'name="linea"' in html
    token = re.search(r'name="_token" value="([^"]+)"', html).group(1)
    claves = re.findall(r'name="linea" value="([^"]+)"', html)
    r = c.post(f"/expedientes/{id_e}/informe-cliente", data={"_token": token, "linea": claves[:2], "correo": "1"})
    assert r.status_code == 302
    (generado,) = ic.generados(con, id_e, tmp / "expedientes")
    assert len(hechos) == 1 and hechos[0][1] == [generado]
    r = c.get(f"/expedientes/{id_e}/informe-cliente/{generado.name}")
    assert r.status_code == 200 and r.headers["Content-Security-Policy"] == "sandbox"
    assert c.get(f"/expedientes/{id_e}/informe-cliente/..%5C..%5Cdatos.docx").status_code == 404
