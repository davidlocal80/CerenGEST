"""P5, tarea 9: comprobación de salud (solo informa)."""

from datetime import date

from cerengest import contabilidad as cont
from cerengest import expedientes as exp
from cerengest import mantenimiento, salud
from cerengest.contabilidad import Linea


def _descuadrar(con, id_asiento):
    """Un apunte suelto (como si la base se hubiera estropeado): los apuntes no se pueden modificar."""
    con.execute("INSERT INTO apuntes (id, asiento_id, linea, cuenta, debe_cent) VALUES ('suelto', ?, 99, '572', 5)",
                (id_asiento,))


def test_entidad_sana(con, tmp_path):
    cont.registrar_asiento(con, "2026-11-17", "Bien", [Linea("572", debe_cent=100), Linea("100", haber_cent=100)])
    assert salud.comprobar(con, tmp_path, tmp_path) == []


def test_encuentra_descuadres_operaciones_sin_asiento_y_archivos_que_faltan(con, tmp_path):
    id_a = cont.registrar_asiento(con, "2026-11-17", "Mal", [Linea("572", debe_cent=100), Linea("100", haber_cent=100)])
    _descuadrar(con, id_a)
    id_e = exp.crear_expediente(con, "E26_900", "Prueba")
    con.execute("INSERT INTO documentos (id, expediente_id, plantilla, archivo, generado) VALUES "
                "('d1', ?, 'hoja.docx', 'E26_900_hoja.docx', '2026-11-17')", (id_e,))
    con.execute("PRAGMA foreign_keys = OFF")
    con.execute("INSERT INTO operaciones (id, tipo, fecha, concepto, importe_cent, datos, asiento_id, estado, creado) "
                "VALUES ('o1', 'gasto', '2026-11-17', 'x', 0, '{}', 'no-existe', 'activa', '2026-11-17')")
    con.execute("PRAGMA foreign_keys = ON")
    problemas = salud.comprobar(con, tmp_path, None)
    texto = " ".join(problemas)
    assert "1 asiento(s) no cuadran" in texto
    assert "1 operación(es) activa(s) sin su asiento" in texto
    assert "«operaciones» apuntan a algo que ya no existe" in texto
    assert "E26_900/E26_900_hoja.docx" in texto


def test_una_vez_por_semana_y_aviso_guardado(con, tmp_path):
    assert salud.comprobar_si_toca(con, hoy=date(2026, 11, 17)) == []
    assert salud.comprobar_si_toca(con, hoy=date(2026, 11, 20)) is None
    id_a = cont.registrar_asiento(con, "2026-11-17", "Mal", [Linea("572", debe_cent=100), Linea("100", haber_cent=100)])
    _descuadrar(con, id_a)
    problemas = salud.comprobar_si_toca(con, hoy=date(2026, 11, 24))
    assert problemas and salud.avisos(con) == problemas


def test_inicio_ensena_los_avisos(con, tmp_path, entrar):
    from cerengest.web import crear_app

    con.execute("INSERT INTO metadatos (clave, valor) VALUES ('salud_avisos', '[\"2 asiento(s) no cuadran.\"]')")
    c = entrar(crear_app(con, carpeta_plantillas=tmp_path / "plantillas"))
    html = c.get("/").get_data(as_text=True)
    assert "La comprobación semanal ha encontrado algo" in html and "2 asiento(s) no cuadran." in html


def test_orden_comprobar(con, tmp_path, monkeypatch, capsys):
    from cerengest import entidad, equipo

    ruta = entidad.ruta_de(con)
    monkeypatch.setattr(equipo, "leer", lambda: {"datos": ruta.parent, "expedientes": tmp_path / "docs",
                                                 "recibidos": tmp_path / "rec"})
    con.close()
    assert mantenimiento.main(["comprobar", "--entidad", "prueba"]) == 0
    assert "Todo en orden" in capsys.readouterr().out
    assert mantenimiento.main(["comprobar", "--entidad", "noexiste"]) == 2
