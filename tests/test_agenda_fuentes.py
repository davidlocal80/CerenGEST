"""P17: núcleo de la agenda, fuentes, repeticiones, visibilidad, impuestos y dietario."""

from datetime import date

import pytest

from cerengest import agenda
from cerengest import calendario_fiscal as cf
from cerengest import expedientes as exp
from cerengest import personas
from cerengest import usuarios as us

HOY = date(2026, 5, 4)          # lunes
MAYO = (date(2026, 5, 1), date(2026, 5, 31))


@pytest.fixture
def estudio(con):
    """Un socio (david), una empleada (ana) y un colaborador (colab) con E26_001 asignado."""
    us.crear(con, "david", "David", "socio")
    us.crear(con, "ana", "Ana", "empleado")
    us.crear(con, "colab", "Colab", "colaborador")
    datos = {"con": con}
    for usuario, nombre in [("david", "David"), ("ana", "Ana"), ("colab", "Colab")]:
        datos[usuario] = personas.crear(con, nombre, usuario_id=usuario)
    datos["e1"] = exp.crear_expediente(con, "E26_001", "Vivienda en Segovia", estado="encargo")
    datos["e2"] = exp.crear_expediente(con, "E26_002", "Nave en Ávila", estado="encargo")
    us.asignar_expediente(con, "colab", datos["e1"])
    return datos


def hito(con, id_e, nombre, importe_cent, fecha=None, id_h="h1"):
    if not con.execute("SELECT 1 FROM presupuestos WHERE id = 'p0'").fetchone():
        con.execute("""INSERT INTO presupuestos (id, expediente_id, version, fecha, estado, entrada, resultado,
                       horas_total, base_cent, iva_cent, total_cent, creado, modificado)
                       VALUES ('p0', ?, 1, '2026-01-01', 'aceptado', '{}', '{}', 0, 0, 0, 0, 'x', 'x')""", (id_e,))
    con.execute("INSERT INTO hitos_facturacion (id, expediente_id, presupuesto_id, orden, nombre, pct, importe_cent,"
                " fecha_prevista) VALUES (?, ?, 'p0', 1, ?, 0.25, ?, ?)", (id_h, id_e, nombre, importe_cent, fecha))


def _titulos(lista):
    return [ev.titulo for ev in lista]


def anotar(con, titulo, fecha, *, usuario="david", visibilidad="estudio", expediente=None, participantes=(),
           repeticion="", repite_hasta=None, hora=None, clase="reunion", estado="pendiente", fecha_fin=None):
    id_a = f"a-{titulo}"
    con.execute("""INSERT INTO agenda_eventos (id, clase, titulo, fecha, fecha_fin, hora_inicio, expediente_id,
                   visibilidad, repeticion, repite_hasta, estado, usuario_id, creado, modificado)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'x', 'x')""",
                (id_a, clase, titulo, fecha, fecha_fin, hora, expediente, visibilidad, repeticion, repite_hasta,
                 estado, usuario))
    for p in participantes:
        con.execute("INSERT INTO agenda_participantes VALUES (?, ?)", (id_a, p))
    return id_a


def test_entrega_y_visita_en_el_intervalo(estudio):
    con, e1, e2 = estudio["con"], estudio["e1"], estudio["e2"]
    exp.cambiar_planificacion(con, e1, fecha_entrega="2026-05-10", responsable_id=estudio["ana"])
    exp.cambiar_planificacion(con, e2, fecha_entrega="2026-07-01")
    con.execute("UPDATE expedientes SET fecha_visita = '2026-05-05' WHERE id = ?", (e1,))
    lista = agenda.eventos(con, *MAYO, "david", hoy=HOY)
    entrega = next(ev for ev in lista if ev.origen == "entrega")
    assert entrega.fecha == "2026-05-10" and entrega.codigo == "E26_001" and entrega.personas == (estudio["ana"],)
    assert entrega.editable and entrega.letra == "E" and entrega.destino == ("expediente", {"id_expediente": e1})
    assert [ev.fecha for ev in lista if ev.origen == "visita_encargo"] == ["2026-05-05"]
    assert not [ev for ev in lista if ev.codigo == "E26_002"]          # fuera del intervalo


def test_colaborador_ve_su_entrega_y_nada_economico(estudio):
    con, e1, e2 = estudio["con"], estudio["e1"], estudio["e2"]
    exp.cambiar_planificacion(con, e1, fecha_entrega="2026-05-10")
    exp.cambiar_planificacion(con, e2, fecha_entrega="2026-05-11")
    hito(con, e1, "Proyecto básico", 320000, "2026-05-12")
    lista = agenda.eventos(con, *MAYO, "colab", hoy=HOY)
    assert [ev.codigo for ev in lista if ev.origen == "entrega"] == ["E26_001"]
    assert not {ev.origen for ev in lista} & {"hito", "impuesto", "presupuesto_llamar", "recurrente"}
    assert not [ev for ev in lista if ev.editable]
    socio = agenda.eventos(con, *MAYO, "david", hoy=HOY)
    assert "Facturar hito: Proyecto básico (3.200 €) · E26_001" in _titulos(socio)


def test_hitos_sin_fecha_en_lista_aparte(estudio):
    con, e1 = estudio["con"], estudio["e1"]
    hito(con, e1, "Liquidación", 1000)
    assert [h["nombre"] for h in agenda.hitos_sin_fecha(con, agenda.contexto(con, "david", HOY))] == ["Liquidación"]
    assert not [ev for ev in agenda.eventos(con, date(2026, 1, 1), date(2026, 12, 31), "david", hoy=HOY)
                if ev.origen == "hito"]
    assert agenda.hitos_sin_fecha(con, agenda.contexto(con, "ana", HOY)) == []     # sin honorarios


def test_presupuesto_sin_respuesta_y_que_caduca(estudio):
    con, e1 = estudio["con"], estudio["e1"]
    con.execute("""INSERT INTO presupuestos (id, expediente_id, version, fecha, estado, fecha_envio, validez_dias,
                   entrada, resultado, horas_total, base_cent, iva_cent, total_cent, creado, modificado)
                   VALUES ('p1', ?, 1, '2026-04-20', 'enviado', '2026-04-20', 30, '{}', '{}', 0, 0, 0, 0, 'x', 'x')""",
                (e1,))
    lista = agenda.eventos(con, *MAYO, "david", hoy=HOY)
    assert [(ev.fecha, ev.origen) for ev in lista if ev.clase == "presupuesto"] == [
        ("2026-05-05", "presupuesto_llamar"), ("2026-05-20", "presupuesto_caduca")]
    con.execute("UPDATE presupuestos SET estado = 'aceptado' WHERE id = 'p1'")
    assert not [ev for ev in agenda.eventos(con, *MAYO, "david", hoy=HOY) if ev.clase == "presupuesto"]


def test_ausencias_con_motivo_solo_para_socios_y_la_propia(estudio):
    con = estudio["con"]
    personas.anadir_ausencia(con, estudio["ana"], "2026-05-11", "2026-05-15", "vacaciones")
    personas.anadir_festivo(con, "2026-05-15", "San Isidro")
    socio = [ev for ev in agenda.eventos(con, *MAYO, "david", hoy=HOY) if ev.clase in ("ausencia", "festivo")]
    assert [(ev.titulo, ev.fecha, ev.fecha_fin) for ev in socio] == [
        ("Ana · vacaciones", "2026-05-11", "2026-05-15"), ("San Isidro", "2026-05-15", None)]
    assert socio[0].editable
    propia = next(ev for ev in agenda.eventos(con, *MAYO, "ana", hoy=HOY) if ev.clase == "ausencia")
    assert propia.titulo == "Ana · vacaciones" and propia.editable
    ajena = next(ev for ev in agenda.eventos(con, *MAYO, "colab", hoy=HOY) if ev.clase == "ausencia")
    assert ajena.titulo == "Ana · Ausente" and not ajena.editable


def test_impuestos_sabado_al_lunes_y_presentado_tachado(estudio):
    con = estudio["con"]
    cf.guardar(con, 2026, [{"modelo": "303", "periodo": "3T", "fecha": "2026-10-17"},      # sábado
                           {"modelo": "111", "periodo": "3T", "fecha": "2026-10-20"}])
    con.execute("""INSERT INTO presentaciones (id, modelo, ejercicio, periodo, desde, hasta, estado, datos, huella,
                   autorizado_en) VALUES ('x', '111', 2026, '3T', '2026-07-01', '2026-09-30', 'presentado', '{}', 'h',
                   'x')""")
    octubre = (date(2026, 10, 1), date(2026, 10, 31))
    lista = [ev for ev in agenda.eventos(con, *octubre, "david", hoy=HOY) if ev.clase == "impuesto"]
    assert [(ev.fecha, ev.titulo, ev.tachado) for ev in lista] == [
        ("2026-10-19", "Presentar 303 del 3T de 2026", False), ("2026-10-20", "Presentar 111 del 3T de 2026", True)]
    # guardado el calendario, lo que no está no se presenta
    assert not [ev for ev in agenda.eventos(con, date(2026, 4, 1), date(2026, 4, 30), "david", hoy=HOY)
                if ev.clase == "impuesto"]
    assert not [ev for ev in agenda.eventos(con, *octubre, "ana", hoy=HOY) if ev.clase == "impuesto"]


def test_calendario_fiscal_de_partida(estudio):
    con = estudio["con"]
    filas = cf.de_partida(con, 2026)
    assert ("303", "1T", "2026-04-20") in filas and ("303", "4T", "2027-01-30") in filas
    assert ("111", "4T", "2027-01-20") in filas and ("347", "0A", "2027-02-28") in filas
    assert not [f for f in filas if f[0] == "349"]
    personas.anadir_festivo(con, "2026-04-20", "Festivo inventado")
    lista = [ev for ev in agenda.eventos(con, date(2026, 4, 1), date(2026, 4, 30), "david", hoy=HOY)
             if ev.clase == "impuesto"]
    assert {ev.fecha for ev in lista if ev.origen == "impuesto"} == {"2026-04-21"}
    assert sorted(ev.titulo for ev in lista if ev.origen == "impuesto_domiciliacion") == [
        "Último día para domiciliar el 111 del 1T de 2026", "Último día para domiciliar el 303 del 1T de 2026"]
    assert {ev.fecha for ev in lista if ev.origen == "impuesto_domiciliacion"} == {"2026-04-15"}
    # 4T: el 303 hasta el 25 de enero y el 111 hasta el 15
    assert cf.domiciliaciones(con, 2026)[("303", "4T")] == "2027-01-25"
    assert cf.domiciliaciones(con, 2026)[("111", "4T")] == "2027-01-15"
    assert cf.domiciliaciones(con, 2026)[("390", "0A")] is None


def test_fechas_de_partida_de_2026_como_en_la_sede_de_la_aeat(estudio):
    """Calendario del contribuyente de 2026 (sede de la AEAT, consultado el 18/11/2026)."""
    con = estudio["con"]
    lista = agenda.eventos(con, date(2026, 1, 1), date(2026, 12, 31), "david", hoy=HOY)
    fechas = {ev.titulo: ev.fecha for ev in lista if ev.origen == "impuesto"}
    assert fechas["Presentar 303 del 4T de 2025"] == "2026-01-30"
    assert fechas["Presentar 111 del 4T de 2025"] == "2026-01-20"
    assert fechas["Presentar 390 de 2025"] == "2026-01-30"
    assert fechas["Presentar 190 de 2025"] == "2026-02-02"
    assert fechas["Presentar 184 de 2025"] == "2026-02-02"
    assert fechas["Presentar 347 de 2025"] == "2026-03-02"
    for t, dia in (("1T", "2026-04-20"), ("2T", "2026-07-20"), ("3T", "2026-10-20")):
        assert fechas[f"Presentar 303 del {t} de 2026"] == fechas[f"Presentar 111 del {t} de 2026"] == dia


def test_calendario_con_domiciliacion_escrita_a_mano(estudio):
    con = estudio["con"]
    cf.guardar(con, 2025, [{"modelo": "303", "periodo": "4T", "fecha": "2026-01-30", "domiciliacion": "2026-01-27"},
                           {"modelo": "111", "periodo": "4T", "fecha": "2026-01-20", "domiciliacion": ""}])
    lista = [ev for ev in agenda.eventos(con, date(2026, 1, 1), date(2026, 1, 31), "david", hoy=HOY)
             if ev.origen == "impuesto_domiciliacion"]
    assert [(ev.fecha, ev.titulo) for ev in lista] == [("2026-01-27", "Último día para domiciliar el 303 del 4T de 2025")]
    with pytest.raises(Exception):
        cf.guardar(con, 2025, [{"modelo": "303", "periodo": "4T", "fecha": "2026-01-30",
                                "domiciliacion": "2026-02-05"}])
    with pytest.raises(Exception):
        cf.guardar(con, 2026, [{"modelo": "999", "periodo": "1T", "fecha": "2026-04-20"}])


def test_repeticiones(estudio):
    con = estudio["con"]
    anotar(con, "Semanal", "2026-05-04", repeticion="semanal", repite_hasta="2026-05-25")
    anotar(con, "Mensual", "2026-01-31", repeticion="mensual")
    anotar(con, "Anual", "2024-02-29", repeticion="anual")
    lista = agenda.eventos(con, date(2026, 1, 1), date(2026, 12, 31), "david", hoy=HOY)
    assert [ev.fecha for ev in lista if ev.titulo == "Semanal"] == ["2026-05-04", "2026-05-11", "2026-05-18",
                                                                     "2026-05-25"]
    mensual = [ev.fecha for ev in lista if ev.titulo == "Mensual"]
    assert mensual[:4] == ["2026-01-31", "2026-02-28", "2026-03-31", "2026-04-30"] and len(mensual) == 12
    assert [ev.fecha for ev in lista if ev.titulo == "Anual"] == ["2026-02-28"]
    assert [ev.fecha for ev in agenda.eventos(con, date(2028, 1, 1), date(2028, 12, 31), "david", hoy=HOY)
            if ev.titulo == "Anual"] == ["2028-02-29"]
    con.execute("INSERT INTO agenda_excepciones (evento_id, fecha, nueva_fecha, nueva_hora_inicio) VALUES"
                " ('a-Semanal', '2026-05-11', '2026-05-12', '10:00')")
    con.execute("INSERT INTO agenda_excepciones (evento_id, fecha, anulada) VALUES ('a-Semanal', '2026-05-18', 1)")
    semanal = [ev for ev in agenda.eventos(con, *MAYO, "david", hoy=HOY) if ev.titulo == "Semanal"]
    assert [(ev.fecha, ev.hora_inicio, ev.ocurrencia) for ev in semanal] == [
        ("2026-05-04", None, "2026-05-04"), ("2026-05-12", "10:00", "2026-05-11"), ("2026-05-25", None, "2026-05-25")]
    assert not any(ev.atrasado for ev in semanal)


def test_varios_dias_aparece_en_cada_dia(estudio):
    con = estudio["con"]
    anotar(con, "Curso", "2026-04-29", fecha_fin="2026-05-02", clase="formacion")
    lista = agenda.eventos(con, *MAYO, "david", hoy=HOY)
    dias = agenda.por_dia(lista, *MAYO)
    assert [d for d, evs in dias.items() if evs] == ["2026-05-01", "2026-05-02"]


def test_visibilidad_de_las_anotaciones(estudio):
    con, e1, e2 = estudio["con"], estudio["e1"], estudio["e2"]
    anotar(con, "Privada", "2026-05-06", visibilidad="privado")
    anotar(con, "Con Ana", "2026-05-06", visibilidad="participantes", participantes=[estudio["ana"]])
    anotar(con, "Estudio", "2026-05-06")
    anotar(con, "Obra E1", "2026-05-06", expediente=e1)
    anotar(con, "Obra E2", "2026-05-06", expediente=e2)
    anotar(con, "Anulada", "2026-05-06", estado="anulada")
    anotar(con, "Privada de Ana", "2026-05-06", visibilidad="privado", usuario="ana")

    def ve(usuario):
        return sorted(_titulos(ev for ev in agenda.eventos(con, date(2026, 5, 6), date(2026, 5, 6), usuario, hoy=HOY)
                               if ev.origen == "anotacion"))

    assert ve("david") == ["Con Ana", "Estudio", "Obra E1", "Obra E2", "Privada"]
    assert ve("ana") == ["Con Ana", "Estudio", "Obra E1", "Obra E2", "Privada de Ana"]
    assert ve("colab") == ["Estudio", "Obra E1"]
    us.crear(con, "gestoria", "Asesoría", "asesoria")
    assert ve("gestoria") == []                     # sin módulo agenda


def test_filtros_y_atrasados(estudio):
    con, e1 = estudio["con"], estudio["e1"]
    anotar(con, "Pasada", "2026-05-01", participantes=[estudio["ana"]], usuario="ana")
    anotar(con, "Mía", "2026-05-06", participantes=[estudio["david"]], expediente=e1)
    lista = agenda.eventos(con, *MAYO, "david", hoy=HOY)
    assert next(ev for ev in lista if ev.titulo == "Pasada").atrasado
    assert not next(ev for ev in lista if ev.titulo == "Mía").atrasado
    assert _titulos(agenda.eventos(con, *MAYO, "david", {"persona": estudio["ana"]}, hoy=HOY)) == ["Pasada"]
    assert _titulos(agenda.eventos(con, *MAYO, "david", {"expediente": e1}, hoy=HOY)) == ["Mía"]
    assert "Pasada" in _titulos(agenda.eventos(con, *MAYO, "ana", {"solo_mio": True}, hoy=HOY))
    assert "Pasada" not in _titulos(agenda.eventos(con, *MAYO, "david", {"solo_mio": True}, hoy=HOY))
    assert _titulos(agenda.eventos(con, *MAYO, "david", {"clases": ["llamada"]}, hoy=HOY)) == []
    agenda.guardar_preferencias(con, "david", {"clases": ["reunion", "inventada"], "solo_mio": 1})
    assert agenda.preferencias(con, "david")["clases"] == ["reunion"]
    assert agenda.preferencias(con, "ana") == agenda.FILTROS_VACIOS


def test_dietario(estudio):
    con, e1 = estudio["con"], estudio["e1"]
    from cerengest import horas, notas

    horas.registrar(con, "2026-05-04", estudio["ana"], 3, expediente_id=e1, nota="planos")
    notas.crear(con, e1, fecha="2026-05-04", clase="reunion", texto="Reunión con el cliente\nSegunda línea")
    con.execute("INSERT INTO documentos (id, expediente_id, plantilla, archivo, generado) VALUES"
                " ('d1', ?, 'hoja.docx', 'E26_001_hoja.docx', '2026-05-04T09:00:00+00:00')", (e1,))
    anotar(con, "Reunión", "2026-05-04", hora="10:00")
    agenda.guardar_nota_dia(con, "david", "2026-05-04", "Día largo")
    d = agenda.dietario(con, date(2026, 5, 4), "david", hoy=HOY)
    assert _titulos(d.previsto) == ["Reunión"]
    textos = " | ".join(h.texto for h in d.hecho)
    assert "Ana: 3 h en E26_001 (planos)" in textos and "E26_001 · Reunion: Reunión con el cliente" in textos
    assert "documento generado: E26_001_hoja.docx" in textos
    assert d.nota == "Día largo"
    assert agenda.dietario(con, date(2026, 5, 4), "ana", hoy=HOY).nota == ""      # la nota es personal
    # el colaborador no ve los partes de otros
    assert "Ana: 3 h" not in " | ".join(h.texto for h in agenda.dietario(con, date(2026, 5, 4), "colab").hecho)
    agenda.guardar_nota_dia(con, "david", "2026-05-04", "  ")
    assert con.execute("SELECT count(*) FROM agenda_notas_dia").fetchone()[0] == 0


def test_fin_previsto_con_retraso(estudio):
    con, e1 = estudio["con"], estudio["e1"]
    exp.cambiar_planificacion(con, e1, responsable_id=estudio["ana"], horas_faltan="80", fecha_entrega="2026-05-08")
    lista = [ev for ev in agenda.eventos(con, *MAYO, "david", hoy=HOY) if ev.origen == "fin_previsto"]
    assert [(ev.fecha, ev.titulo) for ev in lista] == [("2026-05-15", "Fin previsto · E26_001 (con retraso)")]
    assert lista[0].personas == (estudio["ana"],) and not lista[0].editable
    assert not [ev for ev in agenda.eventos(con, *MAYO, "colab", hoy=HOY) if ev.origen == "fin_previsto"
                and ev.codigo != "E26_001"]


# --- P10 y P11 en la agenda: cobros que vencen y pagos previstos (añadidas con P20) ----------------------------------

@pytest.fixture
def con_dinero(estudio):
    """Dos facturas emitidas pendientes (una vence en mayo), una cobrada, y tres gastos pendientes de pago."""
    from cerengest import bancos
    from cerengest import operaciones as op
    from cerengest import remesas as rem
    from cerengest import terceros as ter

    con = estudio["con"]
    op.nuevo_banco(con, "Arquia")
    bancos.fijar_iban(con, "banco_arquia", "ES9121000418450200051332")
    con.execute("INSERT OR REPLACE INTO metadatos (clave, valor) VALUES ('nif', 'E37000000'),"
                " ('nombre', 'Estudio de prueba C.B.')")
    cliente = ter.crear_tercero(con, nombre="Comunidad Calle Ancha 3", es_cliente=1)
    proveedor = ter.crear_tercero(con, nombre="Aparejadora Prueba", es_proveedor=1, dias_pago="15")
    rem.cambiar_iban(con, proveedor, "ES7921000813610123456789")

    def factura(numero, fecha, **extra):
        return op.apuntar(con, "factura_emitida", {"fecha": fecha, "numero": numero, "tercero": cliente,
                                                   "base": "1000", "iva_pct": "21", **extra})

    def gasto(numero, fecha, total, concepto):
        return op.apuntar(con, "gasto_factura", {"fecha": fecha, "tercero": proveedor, "numero": numero,
                                                 "total": total, "iva_pct": "21", "tipo_gasto": "623",
                                                 "banco": "pendiente", "concepto": concepto})

    estudio.update(
        f_mayo=factura("F26_001", "2026-04-10"),                              # 30 días: vence el 10/05
        f_vencida=factura("F26_002", "2026-03-01", vencimiento="2026-04-20"),    # vencida antes de mayo
        f_cobrada=factura("F26_003", "2026-04-12"),
        g_mayo=gasto("A-1", "2026-05-01", "121", "Mediciones"),               # 15 días: 16/05
        g_remesa=gasto("A-2", "2026-05-02", "242", "Estructura"),
        g_junio=gasto("A-3", "2026-05-25", "60,50", "Copias"),                # 09/06: fuera de mayo
        proveedor=proveedor)
    op.apuntar(con, "cobro", {"fecha": "2026-04-20", "factura": estudio["f_cobrada"], "importe": "1210",
                              "banco": "banco_arquia"})
    return estudio


def test_cobros_que_vencen_en_el_intervalo(con_dinero):
    con = con_dinero["con"]
    lista = [ev for ev in agenda.eventos(con, *MAYO, "david", hoy=HOY) if ev.origen == "cobro"]
    assert [(ev.fecha, ev.origen_id) for ev in lista] == [("2026-05-10", con_dinero["f_mayo"])]
    ev = lista[0]
    assert ev.titulo == "Vence la factura F26_001 · Comunidad Calle Ancha 3" and ev.letra == "B"
    assert ev.detalle == "Pendiente de cobro: 1.210 €" and "€" not in ev.titulo     # el importe, solo en el detalle
    assert ev.modulo == "contabilidad" and ev.destino == ("contabilidad_cobros", {}) and not ev.atrasado
    # La vencida en abril sale en abril, como atrasada; la cobrada no sale en ningún sitio.
    abril = [ev for ev in agenda.eventos(con, date(2026, 4, 1), date(2026, 4, 30), "david", hoy=HOY)
             if ev.origen == "cobro"]
    assert [(ev.fecha, ev.origen_id, ev.atrasado) for ev in abril] == [("2026-04-20", con_dinero["f_vencida"], True)]
    # Pasado el vencimiento, la de mayo también es atrasada.
    tarde = [ev for ev in agenda.eventos(con, *MAYO, "david", hoy=date(2026, 5, 20)) if ev.origen == "cobro"]
    assert [ev.atrasado for ev in tarde] == [True]


def test_cobro_parcial_ensena_lo_que_queda(con_dinero):
    from cerengest import operaciones as op

    con = con_dinero["con"]
    op.apuntar(con, "cobro", {"fecha": "2026-05-02", "factura": con_dinero["f_mayo"], "importe": "1000",
                              "banco": "banco_arquia"})
    (ev,) = [ev for ev in agenda.eventos(con, *MAYO, "david", hoy=HOY) if ev.origen == "cobro"]
    assert ev.detalle == "Pendiente de cobro: 210 €"


def test_pagos_previstos_gastos_y_remesa_preparada(con_dinero, tmp_path):
    from cerengest import remesas as rem

    con = con_dinero["con"]
    lista = [ev for ev in agenda.eventos(con, *MAYO, "david", hoy=HOY) if ev.clase == "pago"]
    assert [(ev.fecha, ev.origen, ev.origen_id) for ev in lista] == [
        ("2026-05-16", "pago", con_dinero["g_mayo"]), ("2026-05-17", "pago", con_dinero["g_remesa"])]
    assert lista[0].titulo == "Pagar: Mediciones · factura A-1 · Aparejadora Prueba" and lista[0].letra == "D"
    assert lista[0].detalle == "Pendiente de pago: 121 €" and lista[0].destino == ("contabilidad_pagos", {})
    # Al preparar una remesa, su gasto deja de salir suelto y sale la remesa en su fecha de pago.
    id_r, _ = rem.crear_remesa_pagos(con, [con_dinero["g_remesa"]], "2026-05-12", "banco_arquia", tmp_path, HOY)
    lista = [ev for ev in agenda.eventos(con, *MAYO, "david", hoy=HOY) if ev.clase == "pago"]
    assert [(ev.fecha, ev.origen, ev.origen_id) for ev in lista] == [
        ("2026-05-12", "pago_remesa", id_r), ("2026-05-16", "pago", con_dinero["g_mayo"])]
    assert lista[0].titulo == "Remesa de transferencias (1 pagos)" and lista[0].detalle == "Por pagar: 242 €"
    # Una remesa anulada no es un pago previsto: su gasto vuelve a salir suelto.
    rem.anular_remesa(con, id_r)
    lista = [ev for ev in agenda.eventos(con, *MAYO, "david", hoy=HOY) if ev.clase == "pago"]
    assert [ev.origen for ev in lista] == ["pago", "pago"]


def test_cobros_y_pagos_solo_con_contabilidad(con_dinero):
    con = con_dinero["con"]
    for usuario in ("ana", "colab"):                 # empleada y colaborador: sin contabilidad
        assert us.permiso(con, usuario, "contabilidad") == 0
        lista = agenda.eventos(con, date(2026, 4, 1), date(2026, 6, 30), usuario, hoy=HOY)
        assert not [ev for ev in lista if ev.clase in ("cobro", "pago")], usuario
    # Con el filtro de clases se pueden pedir solas.
    solo = agenda.eventos(con, *MAYO, "david", {"clases": ["cobro"]}, hoy=HOY)
    assert {ev.clase for ev in solo} == {"cobro"}
