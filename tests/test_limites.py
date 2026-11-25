"""P16: los límites fiscales que cambian con los años están en `referencias/limites_<año>.json`, no en el código."""

import json
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

import cerengest
from cerengest import limites
from cerengest import operaciones as op
from cerengest import terceros as ter


def test_limites_de_2026_con_su_fuente():
    lim = limites.del_anio(2026)
    assert (lim.anio, lim.anio_archivo) == (2026, 2026)
    assert (lim.manutencion(False), lim.manutencion(True)) == (2667, 5334)
    assert (lim.manutencion(False, extranjero=True), lim.manutencion(True, extranjero=True)) == (4808, 9135)
    assert lim.kilometraje_exento_km_cent == 26
    assert lim.representacion_pct == Decimal("1") and lim.suministros_vivienda_pct == Decimal("30")
    assert (lim.escaso_valor_cent, lim.escaso_valor_total_anual_cent) == (30000, 2500000)
    assert (lim.umbral_347_cent, lim.umbral_347_metalico_cent) == (300506, 600000)
    assert (lim.dificil_justificacion_pct, lim.dificil_justificacion_maximo_cent) == (Decimal("5"), 200000)
    assert dict(lim.amortizacion_pct_maximo) == {"217": "26", "206": "26", "216": "10", "215": "10", "214": "30"}
    assert lim.amortizacion("217") == "26" and lim.amortizacion("999") == "100"
    # cada límite dice qué es y de dónde sale, y toda clase de bien tiene su porcentaje
    assert all(lim.detalle[c]["que"] and lim.detalle[c]["fuente"] for c in limites.CLAVES)
    assert set(op.CLASES_BIEN) == set(lim.amortizacion_pct_maximo)
    assert limites.de_fecha("2026-03-15") is lim and limites.de_fecha(date(2026, 3, 15)) is lim
    filas = {f["clave"]: f["valor"] for f in limites.tabla(lim)}
    assert filas["umbral_347_cent"] == "3.005,06 €" and filas["escaso_valor_cent"] == "300 €"
    assert filas["dificil_justificacion_pct"] == "5 %" and "217: 26 %" in filas["amortizacion_pct_maximo"]


def test_escritura_de_importes_y_porcentajes():
    assert limites.euros(300506) == "3.005,06" and limites.euros(2500000) == "25.000" and limites.euros(2667) == "26,67"
    assert limites.pct(Decimal("5")) == "5" and limites.pct("7.50") == "7,5" and limites.pct(Decimal("30")) == "30"


def _archivo(carpeta: Path, anio: int, **cambios) -> None:
    datos = json.loads((limites.CARPETA / "limites_2026.json").read_text(encoding="utf-8"))
    datos["anio"] = anio
    for clave, valor in cambios.items():
        if valor is None:
            del datos["limites"][clave]
        else:
            datos["limites"][clave]["valor"] = valor
    (carpeta / f"limites_{anio}.json").write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")


def test_cada_anio_usa_su_archivo_o_el_anterior_mas_cercano(tmp_path):
    _archivo(tmp_path, 2026)
    _archivo(tmp_path, 2028, manutencion_dia_cent=3000, dificil_justificacion_pct="7")
    assert limites.anios_con_archivo(tmp_path) == [2026, 2028]
    assert limites.del_anio(2026, tmp_path).manutencion_dia_cent == 2667
    de_2027 = limites.del_anio(2027, tmp_path)                    # sin archivo: el de 2026
    assert (de_2027.anio, de_2027.anio_archivo, de_2027.manutencion_dia_cent) == (2027, 2026, 2667)
    de_2029 = limites.del_anio(2029, tmp_path)                    # el de 2028 sigue valiendo
    assert (de_2029.anio_archivo, de_2029.manutencion_dia_cent, de_2029.dificil_justificacion_pct) == (2028, 3000, 7)
    assert limites.del_anio(2020, tmp_path).anio_archivo == 2026  # antes del primero (lo migrado): el primero
    estado = limites.estado(2027, tmp_path)
    assert (estado["propio"], estado["anio_archivo"], estado["archivo"]) == (False, 2026, "limites_2026.json")
    assert limites.estado(2028, tmp_path)["propio"] is True


def test_un_archivo_incompleto_o_mal_escrito_se_dice_claro(tmp_path):
    with pytest.raises(limites.ErrorLimites, match="Falta el archivo"):
        limites.del_anio(2026, tmp_path / "vacia")
    falta = tmp_path / "falta"
    falta.mkdir()
    _archivo(falta, 2026, umbral_347_cent=None)
    with pytest.raises(limites.ErrorLimites, match="le falta: umbral_347_cent"):
        limites.del_anio(2026, falta)
    letras = tmp_path / "letras"
    letras.mkdir()
    _archivo(letras, 2026, representacion_pct="uno")
    with pytest.raises(limites.ErrorLimites, match="no es un número"):
        limites.del_anio(2026, letras)
    rango = tmp_path / "rango"
    rango.mkdir()
    _archivo(rango, 2026, amortizacion_pct_maximo={"217": "260"})
    with pytest.raises(limites.ErrorLimites, match="fuera de rango"):
        limites.del_anio(2026, rango)
    roto = tmp_path / "roto"
    roto.mkdir()
    (roto / "limites_2026.json").write_text("{no es json", encoding="utf-8")
    with pytest.raises(limites.ErrorLimites, match="no se puede leer"):
        limites.del_anio(2026, roto)


def test_ningun_limite_fiscal_escrito_en_el_codigo():
    """Criterio de aceptación de P16: buscar los importes y porcentajes fiscales en el programa solo da con el
    archivo de límites."""
    raiz = Path(cerengest.__file__).parent
    prohibido = re.compile(
        r"26,67|53,34|3\.005,06|\b2667\b|\b5334\b|\b300506\b|\b2500000\b"
        r"|LIMITE_MANUTENCION|LIMITE_REPRESENTACION|ESCASO_VALOR_CENT|UMBRAL_347|UMBRAL_METALICO_347"
        r"|LIMITE_DIFICIL_JUSTIFICACION|hasta 300 €|25\.000 €|2\.000 €|el 30 % de la parte|\b5 % de gastos"
        r"|660,14|\b66014\b|\b20 % de la casilla|12\.000 €"       # P15: pago fraccionado (modelo 130)
        r"|48,08|91,35|\b4808\b|\b9135\b|0,26 €")                # P26: dietas en el extranjero y kilometraje
    encontrados = []
    for ruta in sorted(raiz.rglob("*")):
        if ruta.suffix not in (".py", ".html", ".js") or ruta.name == "limites.py":
            continue
        for n, linea in enumerate(ruta.read_text(encoding="utf-8").splitlines(), 1):
            if prohibido.search(linea):
                encontrados.append(f"{ruta.relative_to(raiz)}:{n}: {linea.strip()[:90]}")
    assert encontrados == []
    # y los valores, donde están, solo en los archivos de límites
    con_valores = [p.name for p in (raiz / "referencias").glob("*.json") if "manutencion_dia_cent" in p.read_text(encoding="utf-8")]
    assert con_valores == [f"limites_{a}.json" for a in limites.anios_con_archivo()]


# --- El programa usa el límite del año de cada operación ---

@pytest.fixture
def otro_anio(tmp_path, monkeypatch):
    """Como si en 2027 hubieran cambiado los límites: el programa lee de una carpeta con los dos archivos."""
    _archivo(tmp_path, 2026)
    _archivo(tmp_path, 2027, manutencion_dia_cent=3000, escaso_valor_cent=50000, umbral_347_cent=500000,
             dificil_justificacion_pct="7", suministros_vivienda_pct="40",
             amortizacion_pct_maximo={"217": "30", "206": "26", "216": "10", "215": "10", "214": "30"})
    monkeypatch.setattr(limites, "CARPETA", tmp_path)
    return tmp_path


def _comida(con, fecha, total, proveedor):
    return op.apuntar(con, "gasto_factura", {
        "fecha": fecha, "concepto": "Comida en viaje", "tercero": proveedor, "tipo_gasto": "6292", "grupo": "comunes",
        "total": total, "iva_pct": "10", "banco": "banco", "pago_electronico": "1"})


def test_manutencion_con_el_limite_del_anio_de_la_comida(con, otro_anio):
    proveedor = ter.crear_tercero(con, codigo="P_001", nombre="Mesón de Prueba", nif="B12345674", es_proveedor=1)
    en_2026 = con.execute("SELECT datos FROM operaciones WHERE id = ?", (_comida(con, "2026-06-01", "33,00", proveedor),)).fetchone()[0]
    en_2027 = con.execute("SELECT datos FROM operaciones WHERE id = ?", (_comida(con, "2027-06-01", "33,00", proveedor),)).fetchone()[0]
    # 30,00 € sin IVA: en 2026 pasa de 26,67 € (3,33 € no deducibles); con el límite de 2027 (30,00 €), no.
    assert json.loads(en_2026).get("importe_no_deducible") == 333
    assert not json.loads(en_2027).get("importe_no_deducible")


def test_escaso_valor_y_tabla_de_amortizacion_del_anio(con, otro_anio):
    proveedor = ter.crear_tercero(con, codigo="P_002", nombre="Informática de Prueba", nif="B12345674", es_proveedor=1)

    def ordenador(fecha, total):
        op.apuntar(con, "gasto_factura", {"fecha": fecha, "concepto": f"Portátil {fecha}", "tercero": proveedor,
                                          "tipo_gasto": "217", "grupo": "comunes", "total": total, "iva_pct": "21",
                                          "banco": "banco"})
        return con.execute("SELECT * FROM bienes ORDER BY creado DESC, rowid DESC LIMIT 1").fetchone()

    de_2026 = ordenador("2026-05-10", "484,00")       # 400 € sin IVA: en 2026 no es de escaso valor (300 €)
    assert (de_2026["escaso_valor"], de_2026["pct_anual"]) == (0, "26")
    de_2027 = ordenador("2027-05-10", "484,00")       # con el límite de 2027 (500 €), sí
    assert (de_2027["escaso_valor"], de_2027["pct_anual"]) == (1, "100")
    grande = ordenador("2027-06-10", "1210,00")       # y el que no lo es se amortiza con la tabla de 2027
    assert (grande["escaso_valor"], grande["pct_anual"]) == (0, "30")
    maximos = {b["nombre"]: b["maximo"] for b in op.bienes(con)}
    assert maximos["Portátil 2026-05-10"] == "26" and maximos["Portátil 2027-06-10"] == "30"


def test_347_y_184_con_los_limites_de_su_ejercicio(con, otro_anio):
    from cerengest import modelos

    op.nuevo_socio(con, "David", 50)
    op.nuevo_socio(con, "Miguel", 50)
    cliente = ter.crear_tercero(con, codigo="C_001", nombre="Cliente de Prueba", nif="12345678Z", es_cliente=1)
    for fecha, numero in (("2026-03-01", "F26_001"), ("2027-03-01", "F27_001")):
        op.apuntar(con, "factura_emitida", {"fecha": fecha, "concepto": "Proyecto", "tercero": cliente,
                                            "base": "3500,00", "iva_pct": "21", "ret_pct": "0", "numero": numero})
    # 4.235 € con IVA: pasa del umbral de 2026 (3.005,06 €) pero no del de 2027 (5.000 €)
    assert [x["total"] for x in modelos.operaciones_347(con, 2026)] == [423500]
    assert modelos.operaciones_347(con, 2027) == [] and not modelos.obligado_347(con, 2027)
    # difícil justificación: 5 % en 2026 y 7 % en 2027, sobre el mismo rendimiento
    de_2026 = sum(s["provision"] for s in modelos.atribucion(con, "2026-01-01", "2026-12-31")["socios"])
    de_2027 = sum(s["provision"] for s in modelos.atribucion(con, "2027-01-01", "2027-12-31")["socios"])
    assert de_2026 == 17500 and de_2027 == 24500


def test_pantallas_ensenan_los_limites_del_archivo(tmp_path, copia_demo, entrar):
    from cerengest.web import crear_app
    from test_permisos import como

    con, _ = copia_demo(tmp_path / "datos")
    c = como(crear_app(con), entrar, "david")
    html = c.get("/tareas-del-anio").get_data(as_text=True)
    assert "Límites fiscales que usa CerenGEST" in html and "limites_2026.json" in html
    assert "3.005,06 €" in html and "Real Decreto 1065/2007, art. 33.1" in html and "No hay archivo de límites" not in html
    bienes = c.get("/contabilidad/bienes").get_data(as_text=True)
    assert "Los de hasta 300 €" in bienes and "límite de 25.000 € al año" in bienes
    modelos = c.get("/contabilidad/modelos").get_data(as_text=True)
    assert "ya incluye el 5 % de gastos" in modelos and "con el tope de 2.000 € al año" in modelos
    assert "el 30 % de la parte afecta" in c.get("/vivienda").get_data(as_text=True)
    con.close()
