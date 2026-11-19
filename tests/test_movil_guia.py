"""P20, parte 1 (tarea 5): la página «Desde el móvil», con los pasos de cada cosa y solo lo de cada usuario."""

from cerengest import usuarios as us
from cerengest.web import crear_app, permisos
from test_permisos import como

APARTADOS = {
    "contabilidad": "Facturas y tiques",
    "documentos": "Fotos de obra al expediente",
    "obra": "Visita de obra: fotos y notas de voz al diario",
    "horas": "Partes de horas",
    "agenda": "Consultar: la hoja del día",
}


def test_cada_uno_ve_los_pasos_de_lo_suyo(tmp_path, copia_demo, entrar):
    con, _ = copia_demo(tmp_path / "datos")
    recibidos, exportaciones = tmp_path / "recibidos", tmp_path / "exportaciones"
    app = crear_app(con, carpeta_recibidos=recibidos, carpeta_exportaciones=exportaciones)
    us.crear(con, "ana", "Ana", "empleado")
    us.crear(con, "colab", "Colab", "colaborador")
    us.crear(con, "gestoria", "Asesoría", "asesoria")
    esperado = {"david": set(APARTADOS), "ana": {"obra", "horas", "agenda"}, "colab": {"obra", "horas", "agenda"},
                "gestoria": set()}                         # la asesoría solo consulta: no captura nada
    for usuario, modulos in esperado.items():
        c = como(app, entrar, usuario)
        r = c.get("/movil")
        assert r.status_code == 200, usuario
        html = r.get_data(as_text=True)
        assert "Desde el móvil" in html and "Lo que no se hace desde el móvil" in html
        for modulo, titulo in APARTADOS.items():
            assert (titulo in html) == (modulo in modulos), (usuario, modulo)
        assert ">Desde el móvil</a>" in html                # está en su menú
        if "horas" in modulos:
            assert f"horas_{usuario}_" in html and f"jornada_{usuario}_" in html
            assert str(recibidos / "Entrada") in html
        if "agenda" in modulos:
            assert f"hoja_del_dia_{usuario}.html" in html
        else:
            assert "hoja_del_dia" not in html and "Informes" not in html
    # La guía no crea carpetas ni archivos: solo explica.
    assert not recibidos.exists() and not exportaciones.exists()
    assert permisos.libre("movil_guia") and not permisos.libre("movil_guia_otra")
