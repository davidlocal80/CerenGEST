"""P6 · A3: diario versión 2 (cadena, firma, compartimentos, reloj) y manipulaciones que deben detectarse."""

import json
import time

import pytest

from cerengest import claves, entidad
from cerengest import expedientes as exp
from cerengest import sincronizacion as sync
from cerengest import sync_diario as diario
from cerengest import sync_mapa as mapa
from cerengest import sync_recepcion as recepcion
from cerengest import terceros as ter
from conftest import equipo_nuevo


def sinc(con):
    return sync.sincronizar(con, claves.leer_de_almacen("ceren"))


@pytest.fixture
def entorno(tmp_path):
    dropbox = tmp_path / "Dropbox" / "CerenGEST"
    dropbox.mkdir(parents=True)
    a, recuperacion = entidad.crear_entidad(tmp_path / "pcA", "ceren", "CEREN Arquitectura C.B.", "comunidad_bienes")
    sync.vincular(a, dropbox, "david", nombre_dispositivo="PC estudio")
    sinc(a)
    equipo_nuevo()
    b = entidad.unirse_a_entidad(tmp_path / "pcB", dropbox, "ceren", recuperacion, "socio", "Portátil")
    sinc(a)
    yield {"a": a, "b": b, "dropbox": dropbox, "maestra": claves.desde_recuperacion(recuperacion), "tmp": tmp_path}
    a.close()
    b.close()


def _tercero(con, codigo):
    return con.execute("SELECT * FROM terceros WHERE codigo = ?", (codigo,)).fetchone()


def _tres_terceros(a):
    for i in range(3):
        ter.crear_tercero(a, codigo=f"C_10{i}", nombre=f"Cliente {i}")
    sinc(a)
    ruta = sync.configuracion(a).diario_propio
    return ruta, ruta.read_text().splitlines()


def _escribir(ruta, lineas):
    ruta.write_text("\n".join(lineas) + "\n", newline="\n")


def _anadir_linea(con, maestra, ev: dict, comp: str, *, firma: bytes | None = None, dispositivo=None):
    """Añade al diario de `con` una línea bien encadenada (como haría un equipo que se porta mal)."""
    cfg = sync.configuracion(con)
    dispositivo = dispositivo or cfg.dispositivo
    ruta = cfg.diario_propio
    ultima = sync.ultima_linea(ruta)
    seq = diario.partir(ultima).seq if ultima else 0
    anterior = diario.hash_linea(ultima) if ultima else diario.HASH_CERO
    clave = mapa.clave(maestra, comp)
    base = {"id": "x", "hlc": f"{int(time.time() * 1000):015d}-000000-{dispositivo}", "disp": dispositivo,
            "usr": cfg.usuario}
    linea = diario.componer({**base, **ev}, clave=clave, etiqueta=mapa.etiqueta(clave), entidad=cfg.entidad,
                            generacion=cfg.generacion, dispositivo=dispositivo, seq=seq + 1, hash_anterior=anterior,
                            firma=firma or claves.leer_firma(cfg.entidad, cfg.dispositivo))
    with open(ruta, "a", encoding="utf-8", newline="\n") as f:
        f.write(linea + "\n")


def _alta_tercero(codigo):
    return {"tabla": "terceros", "op": "upsert", "pk": {"id": f"t-{codigo}"},
            "valores": {"id": f"t-{codigo}", "codigo": codigo, "nombre": "Intruso", "tipo_persona": "fisica",
                        "creado": "x", "modificado": "x"}}


# --- Formato ------------------------------------------------------------------------------------------

def test_linea_firmada_y_encadenada(entorno):
    a = entorno["a"]
    ruta, lineas = _tres_terceros(a)
    previa = diario.HASH_CERO
    publica = a.execute("SELECT clave_firma FROM dispositivos WHERE id = ?",
                        (sync.configuracion(a).dispositivo,)).fetchone()[0]
    for i, texto in enumerate(lineas, start=1):
        linea = diario.partir(texto)
        assert linea.seq == i and linea.hash_anterior == previa
        assert diario.firma_valida(linea, publica)
        previa = diario.hash_linea(texto)
    assert ruta.parent.parent.name == "g1"
    assert "Cliente" not in ruta.read_text()


def test_cada_compartimento_con_su_clave(entorno):
    a, b, maestra = entorno["a"], entorno["b"], entorno["maestra"]
    id_e = exp.crear_expediente(a, "E26_001", "Uno")
    sinc(a)
    etiquetas = {diario.partir(t).etiqueta for t in sync.configuracion(a).diario_propio.read_text().splitlines()}
    assert mapa.etiqueta(mapa.clave(maestra, f"exp:{id_e}:expedientes")) in etiquetas
    # el compartimento del expediente se anuncia en admin y el otro socio lo lee
    sinc(b)
    assert b.execute("SELECT 1 FROM compartimento_epocas WHERE compartimento = ?",
                     (f"exp:{id_e}:expedientes",)).fetchone()
    assert b.execute("SELECT titulo FROM expedientes WHERE id = ?", (id_e,)).fetchone()[0] == "Uno"


def test_lo_de_varios_lotes_y_equipos_llega_igual(entorno):
    a, b = entorno["a"], entorno["b"]
    _tres_terceros(a)
    ter.crear_tercero(b, codigo="C_200", nombre="De B")
    sinc(b); sinc(a); sinc(b)
    for con in (a, b):
        assert _tercero(con, "C_102")["nombre"] == "Cliente 2"
        assert _tercero(con, "C_200")["nombre"] == "De B"
    assert recepcion.avisos(a) == [] and recepcion.avisos(b) == []


# --- Manipulaciones ------------------------------------------------------------------------------------

def _rechazado(b, texto):
    informe = sinc(b)
    assert len(informe.avisos) == 1 and texto in informe.avisos[0], informe.avisos
    assert recepcion.avisos(b)[0]["archivo"].startswith("david/")
    return informe


def test_linea_quitada_del_medio(entorno):
    a, b = entorno["a"], entorno["b"]
    ruta, lineas = _tres_terceros(a)
    _escribir(ruta, lineas[:-2] + lineas[-1:])
    _rechazado(b, "falta o sobra")
    assert _tercero(b, "C_100") is None              # nada del archivo, ni lo de antes del hueco


def test_dos_lineas_intercambiadas(entorno):
    a, b = entorno["a"], entorno["b"]
    ruta, lineas = _tres_terceros(a)
    lineas[-1], lineas[-2] = lineas[-2], lineas[-1]
    _escribir(ruta, lineas)
    _rechazado(b, "falta o sobra")


def test_linea_copiada_de_otro_archivo(entorno):
    a, b = entorno["a"], entorno["b"]
    ter.crear_tercero(b, codigo="C_300", nombre="De B")
    sinc(b)
    ruta, lineas = _tres_terceros(a)
    ajena = sync.configuracion(b).diario_propio.read_text().splitlines()[-1]
    _escribir(ruta, lineas + [ajena])
    # el equipo B lee el de A: la línea copiada no sigue la cadena
    _rechazado(b, "")
    assert _tercero(b, "C_100") is None


def test_linea_con_la_cadena_rehecha_no_se_descifra(entorno):
    """Aunque alguien rehiciera el número y el hash, una línea de otro archivo no se descifra en este."""
    a, b = entorno["a"], entorno["b"]
    ter.crear_tercero(b, codigo="C_301", nombre="De B")
    sinc(b)
    ruta, lineas = _tres_terceros(a)
    ajena = diario.partir(sync.configuracion(b).diario_propio.read_text().splitlines()[-1])
    ultima = diario.partir(lineas[-1])
    falsa = f"2:{ajena.etiqueta}:{ultima.seq + 1}:{diario.hash_linea(lineas[-1])}:{ajena.carga}:{ajena.firma}"
    _escribir(ruta, lineas + [falsa])
    _rechazado(b, "")
    assert _tercero(b, "C_100") is None


def test_archivo_recortado_por_el_final_ya_leido(entorno):
    a, b = entorno["a"], entorno["b"]
    ruta, lineas = _tres_terceros(a)
    sinc(b)
    _escribir(ruta, lineas[:-1])
    _rechazado(b, "más corto")


def test_archivo_sustituido_con_el_mismo_largo(entorno):
    a, b = entorno["a"], entorno["b"]
    ruta, lineas = _tres_terceros(a)
    sinc(b)
    partes = lineas[-1].split(":")
    partes[4] = partes[4][:10] + ("A" if partes[4][10] != "A" else "B") + partes[4][11:]
    _escribir(ruta, lineas[:-1] + [":".join(partes)])
    _rechazado(b, "ya no contiene")


def test_firma_de_un_equipo_no_dado_de_alta(entorno):
    """Alguien con la clave de un compartimento (pero sin dar de alta su equipo) escribe un diario propio."""
    a, b, maestra = entorno["a"], entorno["b"], entorno["maestra"]
    falso = "0193aaaa-0000-7000-8000-000000000001"
    ruta = sync.configuracion(a).carpeta_generacion / "david" / f"{falso}.cglog"
    clave = mapa.clave(maestra, "mod:clientes")
    ev = {**_alta_tercero("C_666"), "id": "x", "hlc": f"{int(time.time() * 1000):015d}-000000-{falso}",
          "disp": falso, "usr": "david"}
    linea = diario.componer(ev, clave=clave, etiqueta=mapa.etiqueta(clave), entidad="ceren", generacion=1,
                            dispositivo=falso, seq=1, hash_anterior=diario.HASH_CERO,
                            firma=diario.nueva_clave_firma())
    ruta.write_text(linea + "\n", newline="\n")
    _rechazado(b, "no está dado de alta")
    assert _tercero(b, "C_666") is None


def test_linea_firmada_con_otra_clave(entorno):
    a, b, maestra = entorno["a"], entorno["b"], entorno["maestra"]
    _tres_terceros(a)
    _anadir_linea(a, maestra, _alta_tercero("C_667"), "mod:clientes", firma=diario.nueva_clave_firma())
    _rechazado(b, "firma")
    assert _tercero(b, "C_667") is None


def test_evento_de_una_tabla_con_la_clave_de_otro_compartimento(entorno):
    a, b, maestra = entorno["a"], entorno["b"], entorno["maestra"]
    _anadir_linea(a, maestra, _alta_tercero("C_668"), "mod:contabilidad")
    _rechazado(b, "otro compartimento")
    assert _tercero(b, "C_668") is None


def test_evento_a_nombre_de_otro_equipo(entorno):
    a, b, maestra = entorno["a"], entorno["b"], entorno["maestra"]
    otro = sync.configuracion(b).dispositivo
    ev = {**_alta_tercero("C_669"), "disp": otro}
    _anadir_linea(a, maestra, ev, "mod:clientes")
    _rechazado(b, "otro equipo")


def test_reloj_adelantado_mas_de_un_dia(entorno):
    a, b, maestra = entorno["a"], entorno["b"], entorno["maestra"]
    futuro = int(time.time() * 1000) + 2 * 24 * 3600 * 1000
    ev = {**_alta_tercero("C_670"), "hlc": f"{futuro:015d}-000000-{sync.configuracion(a).dispositivo}"}
    _anadir_linea(a, maestra, ev, "mod:clientes")
    _rechazado(b, "24 horas")
    assert recepcion.avisos(b)[0]["clase"] == "reloj"
    assert _tercero(b, "C_670") is None


def test_un_archivo_rechazado_no_impide_los_demas(entorno, tmp_path):
    a, b, maestra = entorno["a"], entorno["b"], entorno["maestra"]
    equipo_nuevo()
    c = entidad.unirse_a_entidad(entorno["tmp"] / "pcC", entorno["dropbox"], "ceren",
                                 claves.a_recuperacion(maestra), "david", "Casa")
    ter.crear_tercero(c, codigo="C_400", nombre="De C")
    sinc(c)
    _anadir_linea(a, maestra, _alta_tercero("C_671"), "mod:contabilidad")
    informe = sinc(b)
    assert len(informe.avisos) == 1
    assert _tercero(b, "C_400")["nombre"] == "De C"
    assert _tercero(b, "C_671") is None
    # el aviso no se repite mientras no se revise
    sinc(b)
    assert len(recepcion.avisos(b)) == 1
    c.close()


def test_diario_propio_cambiado_no_se_sigue_escribiendo(entorno):
    a = entorno["a"]
    ruta, lineas = _tres_terceros(a)
    _escribir(ruta, lineas[:-1])
    ter.crear_tercero(a, codigo="C_500", nombre="Otro")
    with pytest.raises(sync.ErrorSincronizacion, match="no es el que este equipo dejó"):
        sinc(a)


# --- Campos y grupos -------------------------------------------------------------------------------------

def _obra(con, id_):
    return con.execute("SELECT superficie, importe_cent FROM obras_coste WHERE id = ?", (id_,)).fetchone()


def test_columnas_que_viajan_juntas(entorno):
    a, b = entorno["a"], entorno["b"]
    a.execute("INSERT INTO obras_coste (id, fecha, tipologia, calidad, superficie, importe_cent, tipo_importe,"
              " iva_pct, creado) VALUES ('o1', '2026-01-01', 'unifamiliar', 'media', 100, 10000000, 'PEM', 10, 'x')")
    sinc(a); sinc(b)
    a.execute("UPDATE obras_coste SET superficie = 120 WHERE id = 'o1'")
    sinc(a)
    time.sleep(0.005)
    b.execute("UPDATE obras_coste SET importe_cent = 9000000 WHERE id = 'o1'")   # b aún no ha visto lo de a
    sinc(b); sinc(a)
    # gana el cambio más reciente con todo su grupo: no se mezcla la superficie de uno con el importe del otro
    assert tuple(_obra(a, "o1")) == tuple(_obra(b, "o1")) == (100, 9000000)


def test_columnas_sueltas_se_combinan(entorno):
    a, b = entorno["a"], entorno["b"]
    ter.crear_tercero(a, codigo="C_600", nombre="Uno")
    sinc(a); sinc(b)
    id_t = _tercero(a, "C_600")["id"]
    ter.modificar_tercero(a, id_t, telefono="958000000")
    ter.modificar_tercero(b, id_t, email="uno@example.com")
    sinc(a); sinc(b); sinc(a)
    for con in (a, b):
        fila = _tercero(con, "C_600")
        assert (fila["telefono"], fila["email"]) == ("958000000", "uno@example.com")


def test_fila_que_cambia_de_expediente(entorno):
    a, b, maestra = entorno["a"], entorno["b"], entorno["maestra"]
    e1 = exp.crear_expediente(a, "E26_001", "Uno")
    e2 = exp.crear_expediente(a, "E26_002", "Dos")
    a.execute("INSERT INTO notas_expediente (id, expediente_id, fecha, clase, creado, modificado)"
              " VALUES ('n1', ?, '2026-01-01', 'nota', 'x', 'x')", (e1,))
    sinc(a); sinc(b)
    a.execute("UPDATE notas_expediente SET expediente_id = ?, texto = 'movida' WHERE id = 'n1'", (e2,))
    sinc(a)
    lineas = sync.configuracion(a).diario_propio.read_text().splitlines()
    ultimas = [diario.partir(t).etiqueta for t in lineas[-3:]]
    assert mapa.etiqueta(mapa.clave(maestra, f"exp:{e1}:expedientes")) in ultimas      # baja en el antiguo
    assert mapa.etiqueta(mapa.clave(maestra, f"exp:{e2}:expedientes")) in ultimas      # alta en el nuevo
    sinc(b)
    assert tuple(b.execute("SELECT expediente_id, texto FROM notas_expediente WHERE id = 'n1'").fetchone()) == (
        e2, "movida")
