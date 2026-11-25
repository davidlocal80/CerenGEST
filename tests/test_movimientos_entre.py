"""P24: un movimiento del banco que es de la otra entidad vinculada (en los dos sentidos), con su bandeja."""

from __future__ import annotations

import re

from cerengest import bancos
from cerengest import contabilidad as cont
from cerengest import movimientos_entre as entre
from cerengest import operaciones as op
from cerengest.terceros import DatoInvalido
from cerengest.web import crear_app
from test_bancos import _n43
from test_imputaciones import _vincular, comunidad, socio  # noqa: F401  (fixtures)

import pytest


def _token(html):
    return re.search(r'name="_token" value="([^"]+)"', html).group(1)


def _movimiento(con, banco, importe, concepto, cuenta="018299990000012345"):
    bancos.importar(con, "n43.txt", _n43([("261105", importe, concepto)], cuenta=cuenta), banco)
    return next(m for m in bancos.lista(con) if m["concepto"].strip() == concepto)


def test_de_la_persona_a_la_comunidad_y_al_reves(comunidad, socio, tmp_path):
    _vincular(comunidad, socio)
    carpeta = tmp_path / "exportaciones"
    # la persona pagó con su cuenta algo de la comunidad
    mi_banco = op.nuevo_banco(socio, "Mi banco")
    bancos.fijar_iban(socio, mi_banco, "ES9121000418450200051332")
    mov = _movimiento(socio, mi_banco, -6000, "TINTA PLOTTER")
    [v] = entre.otras(socio)
    r = entre.marcar(socio, mov["id"], v["id"], carpeta)
    assert r["ruta"].exists() and bancos.obtener(socio, mov["id"])["estado"] == "apuntado"
    assert cont.saldo(socio, "5521") == 6000                         # la comunidad me debe
    with pytest.raises(DatoInvalido, match="ya está apuntado"):
        entre.marcar(socio, mov["id"], v["id"], carpeta)
    # la comunidad lo trae una sola vez y lo apunta con su formulario, pagado por el socio
    assert [c["concepto"] for c in entre.en_carpeta(comunidad, carpeta)] == ["TINTA PLOTTER"]
    assert entre.traer(comunidad, carpeta) == 1 and entre.traer(comunidad, carpeta) == 0
    [m] = entre.bandeja(comunidad)
    tipo, datos = entre.formulario_comunidad(comunidad, m["id"])
    assert tipo == "gasto_sin_factura" and datos["banco"] == "socio_david" and datos["importe"] == "60,00"
    id_op = op.apuntar(comunidad, tipo, {**datos, "total": datos["importe"], "tipo_gasto": "629",
                                         "grupo": "comunes"})
    entre.confirmar_con(comunidad, m["id"], id_op)
    assert entre.bandeja(comunidad) == []
    with pytest.raises(DatoInvalido, match="ya está confirmado"):
        entre.rechazar(comunidad, m["id"])
    # el mismo extracto no se importa en las dos: la comunidad reconoce la cuenta de la persona
    assert entre.iban_de_la_otra(comunidad, "ES91 2100 0418 4502 0005 1332") == "David"
    # al revés: la comunidad pagó algo de David
    mov_c = _movimiento(comunidad, "banco_arquia", -2500, "LIBRERIA", cuenta="018299990000054321")
    [vc] = entre.otras(comunidad)
    entre.marcar(comunidad, mov_c["id"], vc["id"], carpeta)
    assert entre.traer(socio, carpeta) == 1
    [ms] = entre.bandeja(socio)
    entre.confirmar_persona(socio, ms["id"])
    assert cont.saldo(socio, "5521") == 6000 - 2500                   # le debo 25 de lo que me debía


def test_rechazar_y_pantallas(comunidad, socio, tmp_path, entrar):
    _vincular(comunidad, socio)
    carpeta = tmp_path / "exportaciones"
    mi_banco = op.nuevo_banco(socio, "Mi banco")
    _movimiento(socio, mi_banco, -1200, "PAPELERIA")
    c = entrar(crear_app(socio, carpeta_exportaciones=carpeta, carpeta_recibidos=tmp_path / "r"))
    html = c.get("/contabilidad/bancos").get_data(as_text=True)
    assert "Es de Estudio de prueba C.B." in html
    mov = bancos.lista(socio)[0]
    r = c.post(f"/contabilidad/bancos/{mov['id']}", data={"_token": _token(html), "accion": "otra_entidad",
                                                         "vinculo": entre.otras(socio)[0]["id"]}, follow_redirects=True)
    assert "Apuntado como de la otra entidad" in r.get_data(as_text=True)
    cc = entrar(crear_app(comunidad, carpeta_exportaciones=carpeta, carpeta_recibidos=tmp_path / "r2"))
    html = cc.get("/contabilidad/bancos/de-otra-entidad").get_data(as_text=True)
    assert "Traerlos a la bandeja" in html and "David" in html
    cc.post("/contabilidad/bancos/de-otra-entidad/traer", data={"_token": _token(html)})
    [m] = entre.bandeja(comunidad)
    r = cc.post(f"/contabilidad/bancos/de-otra-entidad/{m['id']}", data={"_token": _token(html),
                                                                         "accion": "confirmar"})
    assert r.status_code == 302 and "/contabilidad/operacion/gasto_sin_factura" in r.headers["Location"]
    assert f"entre={m['id']}" in r.headers["Location"]
    assert 'name="_entre"' in cc.get(r.headers["Location"]).get_data(as_text=True)
    cc.post(f"/contabilidad/bancos/de-otra-entidad/{m['id']}", data={"_token": _token(html), "accion": "rechazar"})
    assert entre.bandeja(comunidad) == [] and entre.obtener(comunidad, m["id"])["estado"] == "rechazado"
