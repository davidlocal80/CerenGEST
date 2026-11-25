"""Entidad de demostración con datos inventados, para probar la interfaz."""

from __future__ import annotations

from pathlib import Path

from . import contabilidad as cont
from . import entidad
from . import expedientes as exp
from . import terceros as ter
from .bd import transaccion
from .contabilidad import Linea

ID_DEMO = "demo"


def crear_demo(carpeta: Path | str, carpeta_expedientes: Path | str | None = None):
    """Crea la entidad «demo» con datos de ejemplo. Devuelve (conexión, clave de recuperación).

    Con `carpeta_expedientes`, el diario de obra de la demo lleva también fotos (P9)."""
    con, recuperacion = entidad.crear_entidad(carpeta, ID_DEMO, "Estudio de demostración C.B.", "comunidad_bienes")

    c1 = ter.crear_tercero(con, codigo="C_001", nombre="María López García", nif="12345678Z",
                           direccion="C/ Olivo 12", cp="18151", municipio="Ogíjares", provincia="Granada",
                           telefono="600111222", email="maria@example.com", es_cliente=1)
    c2 = ter.crear_tercero(con, codigo="C_002", nombre="Construcciones del Sur S.L.", nif="B12345674",
                           municipio="Armilla", provincia="Granada", es_cliente=1)
    c3 = ter.crear_tercero(con, codigo="C_003", nombre="Juan Pérez Martín", nif="X1234567L",
                           municipio="Salamanca", provincia="Salamanca", es_cliente=1)
    ter.crear_tercero(con, nombre="Papelería Central", nif="Q2818002D", es_proveedor=1)

    t1 = ter.crear_tecnico(con, nombre="Arquitecto del estudio", titulacion="Arquitecto",
                           colegio="COA Granada", num_colegiado="0000", interno=1)
    t2 = ter.crear_tecnico(con, nombre="Aparejadora colaboradora", titulacion="Arquitecta técnica",
                           colegio="COAAT Granada", num_colegiado="1111")

    e1 = exp.crear_expediente(con, "E26_001", "Vivienda unifamiliar aislada en Ogíjares",
                              tipo_encargo="PROYECTO_DO", estado="encargo", cliente_id=c1,
                              procedencia="Recomendación", importe_cent=1452000)
    exp.asignar_persona(con, e1, c1, "promotor")
    exp.asignar_tecnico(con, e1, t1, "proyectista")
    exp.asignar_tecnico(con, e1, t1, "director_obra")
    exp.asignar_tecnico(con, e1, t2, "director_ejecucion")
    for campo, valor in [
        ("emplazamiento.direccion", "C/ Olivo 12"), ("emplazamiento.cp", "18151"),
        ("emplazamiento.municipio", "Ogíjares"), ("emplazamiento.provincia", "Granada"),
        ("emplazamiento.ref_catastral", "1234567VG4113S0001AB"),
        ("obra.tipo_intervencion", "obra_nueva"), ("obra.uso", "residencial"),
        ("obra.num_viviendas", "1"), ("obra.plantas_sobre_rasante", "2"),
        ("obra.sup_construida", "186,40"), ("obra.pem", "230.000"),
        ("urbanismo.clasificacion", "urbano_consolidado"), ("urbanismo.calificacion", "UAS"),
        ("urbanismo.sup_parcela", "512"),
    ]:
        exp.fijar_dato(con, e1, campo, valor)
    from . import ficha

    ficha.guardar_version(con, e1, "Proyecto básico")       # P3B: ficha única con versiones
    exp.fijar_dato(con, e1, "obra.pem", "245.000")

    e2 = exp.crear_expediente(con, "E26_002", "Certificado energético piso C/ Manuel de Falla",
                              tipo_encargo="CEE_PISO", estado="presupuesto", cliente_id=c3,
                              procedencia="Inmobiliaria", importe_cent=16500)
    exp.asignar_persona(con, e2, c3, "promotor")
    exp.asignar_tecnico(con, e2, t1, "proyectista")

    e3 = exp.crear_expediente(con, "E26_003", "Informe de patologías en nave de Armilla", tipo_encargo="INFORME",
                              cliente_id=c2, procedencia="Web")

    completar_demo_fase2(con, e1, e2, e3)
    ampliar_demo(con, c1, c2, c3, t1, t2)
    completar_demo_planificacion(con)
    completar_demo_superficies(con)
    completar_demo_agenda(con)
    completar_demo_seguimiento(con, carpeta_expedientes)
    from . import claude_bandeja

    claude_bandeja.proponer_ejemplos(con)       # P22: dos propuestas de Claude por confirmar, para probar la bandeja

    # Contabilidad con operaciones guiadas (como la haría alguien sin formación contable)
    from . import operaciones as op

    op.cambiar_bolsa(con, "banco", nombre="Banco principal")
    op.nuevo_socio(con, "Socia A", 50)
    op.nuevo_socio(con, "Socio B", 50)
    id_f = op.apuntar(con, "factura_emitida", {"fecha": "2026-02-15", "numero": "F26_001", "expediente": e2,
                                               "tercero": c3, "base": "143,18", "iva_pct": "21"})
    op.apuntar(con, "cobro", {"fecha": "2026-02-20", "factura": id_f, "banco": "banco"})
    op.apuntar(con, "gasto_factura", {"fecha": "2026-03-01", "concepto": "Papelería", "total": "48,40",
                                      "iva_pct": "21", "tipo_gasto": "600", "grupo": "comunes", "banco": "banco"})
    completar_demo_p18(con)                     # P18: tareas, ausencias, producción y un subcontrato
    completar_demo_p19(con, carpeta_expedientes)   # P19: oportunidades, posible cliente, currículum, comunicaciones
    return con, recuperacion


def completar_demo_p23(con) -> None:
    """P23: facturas expedidas por CerenGEST en la demo, hoy: tres expedidas (una con retención y suplidos, entregada
    y rectificada por diferencias), una anulada porque salió con el cliente equivocado y su proforma vuelta a expedir.
    Aparte de `crear_demo` (las pruebas cuentan con su numeración): la llaman el lanzador, la demo del navegador y
    las pruebas de las pantallas. Sin documentos (hacen falta Word): se sacan desde la ficha."""
    from datetime import date, datetime

    from . import documentos as docs
    from . import expedicion as ex
    from . import factura_documento as fdoc
    from . import proformas as pf

    if ex.hay_expedidas(con):
        return
    meta = dict(con.execute("SELECT clave, valor FROM metadatos").fetchall())
    if not meta.get("nif"):
        docs.guardar_datos_estudio(con, nif="E12345674", direccion="Plaza Mayor 1", cp="37001",
                                   municipio="Salamanca", provincia="Salamanca", iban="ES9121000418450200051332",
                                   email="estudio@example.com", telefono="923000000")
    e1 = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_001'").fetchone()[0]
    hoy = date.today()
    serie, numero = ex.siguiente(con, "factura", hoy.year)
    ex.fijar_inicio(con, serie, numero, hoy=hoy, _demo=True)
    ahora = datetime.now().astimezone().replace(microsecond=0)

    def cuando(minutos: int) -> datetime:        # hoy a las 8, un minuto detrás de otro (la cadena no vuelve atrás)
        return ahora.replace(hour=8, minute=minutos, second=0)

    def proforma(concepto, base, **kw):
        return pf.crear(con, e1, concepto=concepto, base_cent=base, iva_pct=21, fecha=hoy.isoformat(), **kw)

    a = ex.expedir(con, proforma("Proyecto básico (40 % de los honorarios)", 480000, ret_pct=15, suplidos_cent=2910),
                   momento=cuando(1), _demo=True)
    fdoc.marcar_entregada(con, a, "otro", "Entregada en mano en la reunión de obra")
    p_b = proforma("Proyecto de ejecución (40 % de los honorarios)", 480000, ret_pct=15)
    b = ex.expedir(con, p_b, momento=cuando(2), _demo=True)
    ex.anular(con, b, "Salió con el cliente equivocado: no se ha entregado", momento=cuando(3), _demo=True)
    ex.expedir(con, p_b, momento=cuando(4), _demo=True)
    op_a = con.execute("SELECT operacion_id FROM facturas_expedidas WHERE id = ?", (a,)).fetchone()[0]
    ex.rectificar(con, op_a, forma="I", tipo="R1", motivo="Descuento acordado con la clienta", base="200",
                  momento=cuando(5), _demo=True)


def completar_demo_p19(con, carpeta_expedientes: Path | str | None = None) -> None:
    """P19: oportunidades en las cuatro etapas (con probabilidad, decisión prevista y próxima acción), el motivo de
    pérdida del expediente rechazado, un posible cliente con una llamada, tres proyectos en el currículum (uno con
    fotos si hay carpeta de expedientes; una clienta con consentimiento de publicación y otra sin él), una petición de
    consentimiento sin respuesta y, con carpeta de expedientes, un informe de estado para el cliente ya generado."""
    import tempfile
    from datetime import date, timedelta

    from . import agenda
    from . import agenda_anotaciones as an
    from . import curriculum, informe_cliente, notas, oportunidades
    from . import proteccion_datos as rgpd
    from .bd import ahora, nuevo_id, transaccion

    hoy = date.today()

    def uno(sql, *args):
        fila = con.execute(sql, args).fetchone()
        return fila[0] if fila else None

    def exp_id(codigo):
        return uno("SELECT id FROM expedientes WHERE codigo = ?", codigo)

    yo = uno("SELECT id FROM personas_equipo WHERE nombre = 'Arquitecto del estudio'")
    ctx = agenda.Contexto("david", hoy, {"agenda": 2, "clientes": 2}, None, True, yo)
    # Oportunidades: E26_011 y E26_006, contacto (la segunda con visita); E26_003, E26_005 y E26_012, enviadas;
    # E26_007, en negociación (una llamada después del envío).
    if e6 := exp_id("E26_006"):
        exp.cambiar_visita(con, e6, (hoy - timedelta(days=5)).isoformat())
        oportunidades.guardar(con, e6, decision_prevista=(hoy + timedelta(days=40)).isoformat())
    if e7 := exp_id("E26_007"):
        envio = uno("SELECT MAX(fecha_envio) FROM presupuestos WHERE expediente_id = ?", e7)
        if envio:            # dos días después del envío (o hoy, si aún no han pasado)
            dia = min(date.fromisoformat(envio) + timedelta(days=2), hoy)
            notas.crear(con, e7, fecha=dia.isoformat(), clase="llamada",
                        texto="El Ayuntamiento pide acortar el plazo de entrega; lo estudiamos.")
        oportunidades.guardar(con, e7, probabilidad="60", decision_prevista=(hoy + timedelta(days=15)).isoformat())
    if e12 := exp_id("E26_012"):
        oportunidades.guardar(con, e12, probabilidad="35", decision_prevista=(hoy + timedelta(days=45)).isoformat())
    if e5 := exp_id("E26_005"):
        an.guardar(con, {"titulo": "Llamar al administrador de la comunidad por el presupuesto", "clase": "llamada",
                         "fecha": (hoy + timedelta(days=3)).isoformat(), "expediente_id": e5,
                         "participantes": [yo] if yo else []}, ctx)
    if e9 := exp_id("E26_009"):
        oportunidades.guardar_perdida(con, e9, "PRECIO", "Lo ha encargado a un topógrafo por menos.")
    # Un posible cliente, sin expediente todavía, con una llamada en la agenda.
    posible = ter.crear_tercero(con, nombre="Promociones Ejemplo Futuro S.L.", tipo_persona="juridica",
                                municipio="Granada", provincia="Granada", email="info@ejemplo-futuro.example",
                                posible_cliente=1)
    an.guardar(con, {"titulo": "Llamar para presentar el estudio", "clase": "llamada", "tercero_id": posible,
                     "fecha": (hoy + timedelta(days=2)).isoformat(), "participantes": [yo] if yo else []}, ctx)
    # Consentimientos: la clienta de E26_001 deja publicar y recibir noticias; la de E26_004, no ha dicho nada.
    maria = uno("SELECT id FROM terceros WHERE nombre = 'María López García'")
    if maria:
        rgpd.anotar_consentimiento(con, maria, (hoy - timedelta(days=60)).isoformat(), "publicacion")
        rgpd.anotar_consentimiento(con, maria, (hoy - timedelta(days=60)).isoformat(), "comunicaciones")
    juan = uno("SELECT id FROM terceros WHERE nombre = 'Juan Pérez Martín'")
    if juan:        # una petición preparada hace tres semanas y sin respuesta (en la demo no se abre Outlook)
        with transaccion(con):
            con.execute("""INSERT INTO peticiones_consentimiento (id, tercero_id, fecha, clases, para, creado,
                           modificado) VALUES (?, ?, ?, 'comunicaciones,imagenes', NULL, ?, ?)""",
                        (nuevo_id(), juan, (hoy - timedelta(days=21)).isoformat(), ahora(), ahora()))
    # Currículum: tres proyectos.
    for codigo, valores in (
            ("E26_001", {"titulo": "Vivienda unifamiliar en Ogíjares",
                         "descripcion": "Vivienda de dos plantas con patio central y cubierta ajardinada."}),
            ("E26_004", {"titulo": "Vivienda unifamiliar en La Granja", "uso": "residencial",
                         "descripcion": "Vivienda en parcela con pendiente, adaptada al terreno."}),
            ("E26_008", {"papel": "Certificado de eficiencia energética", "uso": "residencial"})):
        if id_e := exp_id(codigo):
            curriculum.guardar(con, id_e, valores, True)
    if carpeta_expedientes and (e1 := exp_id("E26_001")):
        fotos = [f["ruta"] for f in curriculum.fotos_disponibles(con, e1, carpeta_expedientes)][:3]
        if fotos:
            curriculum.guardar(con, e1, {"titulo": "Vivienda unifamiliar en Ogíjares",
                                         "descripcion": "Vivienda de dos plantas con patio central y cubierta "
                                                        "ajardinada."}, True, fotos, carpeta_expedientes)
        with tempfile.TemporaryDirectory(prefix="cerengest_demo_") as plantillas:
            from . import plantillas_ejemplo

            plantillas_ejemplo.crear_si_faltan(plantillas)
            todo = {m: 2 for m in ("expedientes", "obra", "agenda", "documentos")}
            informe_cliente.generar(con, e1, todo, claves=None, carpeta_plantillas=plantillas,
                                    carpeta_expedientes=carpeta_expedientes, pdf=False, hoy=hoy)


def completar_demo_fase2(con, id_vivienda: str | None = None, id_cee: str | None = None,
                         id_informe: str | None = None) -> None:
    """Configuración de la calculadora y presupuestos de ejemplo (fase 2)."""
    from datetime import date, timedelta
    from decimal import Decimal as D

    from . import calculadora as calc
    from . import horas
    from . import presupuestos as pres

    calc.cargar_configuracion_inicial(con)
    yo = horas.crear_persona(con, "Arquitecto del estudio", "Arquitecto titular", 30, "31,50")
    colab = horas.crear_persona(con, "Delineante (ejemplo)", "Delineación", 20, "25")
    # P3: el arquitecto del estudio también firma (su ficha de técnico, enlazada)
    with transaccion(con):
        con.execute("UPDATE tecnicos SET persona_id = ? WHERE interno = 1 AND nombre = 'Arquitecto del estudio'",
                    (yo,))
    dia = lambda n: (date.today() - timedelta(days=n)).isoformat()  # noqa: E731
    horas.registrar(con, dia(2), yo, "1,5", actividad="GESTION", nota="Facturas y correo")
    horas.registrar(con, dia(3), yo, 2, actividad="COMERCIAL", nota="Visita a cliente")
    if id_cee:
        p = pres.crear(con, id_cee, calc.Entrada(tipo="CEE_PISO", modo="horas", horas_totales=D(5), km_ida=D(5)))
        pres.enviar(con, p)
        pres.aceptar(con, p)
        horas.registrar(con, dia(9), yo, 2, expediente_id=id_cee, nota="Visita y toma de datos")
        horas.registrar(con, dia(8), colab, 3, expediente_id=id_cee, nota="Modelización CE3X")
        horas.registrar(con, dia(7), yo, "1,5", expediente_id=id_cee, nota="Informe y registro")
        horas.registrar(con, dia(9), yo, "0,5", expediente_id=id_cee, tipo="VIAJE")
        exp.cambiar_estado(con, id_cee, "terminado")
    if id_informe:
        hace = (date.today() - timedelta(days=20)).isoformat()
        p = pres.crear(con, id_informe, calc.Entrada(tipo="INFORME", modo="horas", horas_totales=D(9), km_ida=D(12)),
                       fecha=hace)
        pres.enviar(con, p, hace)
    if id_vivienda:
        pres.crear(con, id_vivienda, calc.Entrada(
            tipo="PROYECTO_DO", modo="superficie", visitas=D(20), km_ida=D(15), pem=D(245000),
            usos=[{"superficie": D("186.4"), "uso": "Residencial", "tipologia": "Unifamiliar",
                   "intervencion": "Nueva planta"}],
            tipologia_alta="Unifamiliar aislada", factores={"Topográfica": "Alto"}, plazo_semanas=D(16)))
        horas.registrar(con, dia(4), yo, 5, expediente_id=id_vivienda, nota="Anteproyecto")
        horas.registrar(con, dia(1), colab, 6, expediente_id=id_vivienda, nota="Planos de estado actual")


def ampliar_demo(con, c1: str, c2: str, c3: str, t1: str, t2: str) -> None:
    """Más expedientes de tipos distintos, cada uno con su forma de presupuestar y en su estado."""
    from datetime import date, timedelta
    from decimal import Decimal as D

    from . import calculadora as calc
    from . import presupuestos as pres

    hace = lambda n: (date.today() - timedelta(days=n)).isoformat()  # noqa: E731
    c4 = ter.crear_tercero(con, codigo="C_004", nombre="Comunidad de Propietarios Avda. Fernández Ladreda 21",
                           nif="H40123457", municipio="Segovia", provincia="Segovia", es_cliente=1)
    c5 = ter.crear_tercero(con, codigo="C_005", nombre="Ayuntamiento de Villacastín", nif="P4026300F",
                           municipio="Villacastín", provincia="Segovia", es_cliente=1)
    c6 = ter.crear_tercero(con, codigo="C_006", nombre="Lucía Sanz Herrero", nif="70123456K",
                           municipio="La Granja de San Ildefonso", provincia="Segovia", es_cliente=1)

    def expediente(codigo, titulo, tipo, cliente, provincia=None, municipio=None, **datos):
        e = exp.crear_expediente(con, codigo, titulo, tipo_encargo=tipo, cliente_id=cliente, **datos)
        exp.asignar_persona(con, e, cliente, "promotor")
        exp.asignar_tecnico(con, e, t1, "proyectista")
        if provincia:
            exp.fijar_dato(con, e, "emplazamiento.provincia", provincia)
        if municipio:
            exp.fijar_dato(con, e, "emplazamiento.municipio", municipio)
        return e

    def presupuesto(e, entrada, estado="borrador", dias=0):
        p = pres.crear(con, e, entrada, fecha=hace(dias))
        if estado in ("enviado", "aceptado", "rechazado"):
            pres.enviar(con, p, hace(max(dias - 2, 0)))
        if estado == "aceptado":
            pres.aceptar(con, p, hace(max(dias - 5, 0)))
        elif estado == "rechazado":
            pres.rechazar(con, p, hace(max(dias - 6, 0)), "Ha encargado el trabajo a otro estudio")
        return p

    # 4. Vivienda de 200 m² por horas automático, urgente, con visado, impresión e hitos propios
    e = expediente("E26_004", "Vivienda unifamiliar en La Granja (200 m²)", "PROYECTO_DO", c6, "Segovia",
                   "Real Sitio de San Ildefonso")
    exp.fijar_dato(con, e, "obra.sup_construida", "200")
    presupuesto(e, calc.Entrada(
        tipo="PROYECTO_DO", modo="horas", superficie=D(200), visitas=D(15), km_ida=D(12), plazo_semanas=D(10),
        urgencia_pct=D("0.20"), visado_provincia="Segovia", impresion=True,
        hitos=[{"nombre": "Firma del encargo", "pct": D("0.20")},
               {"nombre": "Proyecto básico", "pct": D("0.25")},
               {"nombre": "Proyecto de ejecución", "pct": D("0.30")},
               {"nombre": "Dirección de obra (por certificaciones)", "pct": D("0.20")},
               {"nombre": "Certificado final", "pct": D("0.05")}]), "aceptado", 25)

    # 5. ITE de una comunidad, por tareas con las cantidades del encargo
    e = expediente("E26_005", "ITE del edificio Avda. Fernández Ladreda 21", "IEE_ITE", c4, "Segovia", "Segovia")
    presupuesto(e, calc.Entrada(tipo="IEE_ITE", modo="horas", superficie=D(2100), unidades=D(18), km_ida=D(3),
                                visado_provincia="Segovia"), "enviado", 10)

    # 6. Reforma de local por estimación por PEM y superficies
    e = expediente("E26_006", "Reforma de local para cafetería en Salamanca", "PROYECTO_BASICO_EJECUCION", c3,
                   "Salamanca", "Salamanca")
    presupuesto(e, calc.Entrada(
        tipo="PROYECTO_BASICO_EJECUCION", modo="superficie", km_ida=D(180), pem=D(95000),
        usos=[{"superficie": D(140), "uso": "Hostelería", "tipologia": "Bar / cafetería",
               "intervencion": "Reforma general"}],
        factores={"Instalaciones": "Alto", "Formal": "Alto"}, visado_provincia="Salamanca", impresion=True,
        descuento_pct=D("0.05")), "borrador", 3)

    # 7. Estudio de detalle (urbanismo)
    e = expediente("E26_007", "Estudio de detalle de la manzana M-4 de Villacastín", "URB_ESTUDIO_DETALLE", c5,
                   "Segovia", "Villacastín", procedencia="Ayuntamiento")
    presupuesto(e, calc.Entrada(tipo="URB_ESTUDIO_DETALLE", modo="urbanismo", urb_x=D("1.8"), km_ida=D(35),
                                visitas=D(3), visado_provincia="Segovia"), "enviado", 15)

    # 8. Certificado energético de unifamiliar a precio cerrado
    e = expediente("E26_008", "Certificado energético de vivienda en Palazuelos", "CEE_UNIFAM", c6, "Segovia",
                   "Palazuelos de Eresma", procedencia="Recomendación")
    presupuesto(e, calc.Entrada(tipo="CEE_UNIFAM", modo="precio", km_ida=D(8)), "aceptado", 30)
    exp.cambiar_estado(con, e, "terminado")

    # 9. Levantamiento de planos por tareas, rechazado
    e = expediente("E26_009", "Levantamiento de planos de nave en Armilla", "LEVANTAMIENTO", c2, "Granada",
                   "Armilla")
    cfg = calc.cargar_config(con, date.today().year)
    tareas = [calc.tarea_de_catalogo(cfg.catalogo[t]) for t in cfg.tipos["LEVANTAMIENTO"].sugeridas]
    presupuesto(e, calc.Entrada(tipo="LEVANTAMIENTO", modo="tareas", superficie=D(850), km_ida=D(10),
                                tareas=tareas), "rechazado", 40)
    exp.cambiar_estado(con, e, "rechazado")

    # 10. Tasación por horas escritas a mano
    e = expediente("E26_010", "Tasación de vivienda para herencia", "TASACION", c1, "Granada", "Ogíjares")
    presupuesto(e, calc.Entrada(tipo="TASACION", modo="horas", horas_totales=D(6), km_ida=D(5),
                                urgencia_pct=D("0.30")), "aceptado", 12)

    # 11. Dirección de obra de un proyecto ajeno, por horas con las visitas
    e = expediente("E26_011", "Dirección de obra de ampliación de vivienda en Segovia", "DIRECCION_OBRA", c6,
                   "Segovia", "Segovia")
    presupuesto(e, calc.Entrada(tipo="DIRECCION_OBRA", modo="horas", superficie=D(90), visitas=D(12),
                                km_ida=D(4), visado_provincia="Segovia"), "borrador", 1)

    # 12. Licencia ambiental por tareas con descuento
    e = expediente("E26_012", "Licencia ambiental para taller mecánico", "LICENCIA_DR", c2, "Granada", "Armilla")
    cfg_t = cfg.tipos["LICENCIA_DR"].sugeridas or [t for t, x in cfg.catalogo.items() if x.categoria == "OTROS"][:4]
    presupuesto(e, calc.Entrada(tipo="LICENCIA_DR", modo="tareas", superficie=D(320), km_ida=D(10),
                                descuento_pct=D("0.10"),
                                tareas=[calc.tarea_de_catalogo(cfg.catalogo[t]) for t in cfg_t]), "enviado", 6)


def completar_demo_planificacion(con) -> None:
    """P3: festivos, una semana de vacaciones, responsables y plazos para ver la planificación."""
    from datetime import date, timedelta

    from . import personas

    hoy = date.today()
    lunes = hoy - timedelta(days=hoy.weekday())
    for anio in (hoy.year, hoy.year + 1):
        for mes, dia, nombre in ((1, 1, "Año Nuevo"), (1, 6, "Reyes"), (5, 1, "Fiesta del Trabajo"),
                                 (8, 15, "Asunción"), (10, 12, "Fiesta Nacional"), (11, 1, "Todos los Santos"),
                                 (12, 6, "Constitución"), (12, 8, "Inmaculada"), (12, 25, "Navidad")):
            personas.anadir_festivo(con, date(anio, mes, dia).isoformat(), nombre)
    yo = con.execute("SELECT id FROM personas_equipo WHERE nombre = 'Arquitecto del estudio'").fetchone()[0]
    with transaccion(con):
        con.execute("UPDATE personas_equipo SET horas_semana = 40 WHERE id = ?", (yo,))
    personas.anadir_ausencia(con, yo, (lunes + timedelta(weeks=2)).isoformat(),
                             (lunes + timedelta(weeks=2, days=4)).isoformat(), "vacaciones")
    for codigo, semanas in (("E26_010", 3), ("E26_004", 14)):
        fila = con.execute("SELECT id FROM expedientes WHERE codigo = ?", (codigo,)).fetchone()
        if fila:
            exp.cambiar_planificacion(con, fila[0], responsable_id=yo,
                                      fecha_entrega=(lunes + timedelta(weeks=semanas, days=4)).isoformat())


def completar_demo_agenda(con) -> None:
    """P17: reuniones, una visita, una llamada, una reunión semanal, dos festivos locales y fechas de hitos, para que
    la agenda no salga vacía. Las anotaciones las apunta «david» (el socio que crea la web)."""
    from datetime import date, timedelta

    from . import agenda
    from . import agenda_anotaciones as an
    from . import personas

    hoy = date.today()
    lunes = hoy - timedelta(days=hoy.weekday())
    yo = con.execute("SELECT id FROM personas_equipo WHERE nombre = 'Arquitecto del estudio'").fetchone()[0]
    ctx = agenda.Contexto("david", hoy, {"agenda": 2}, None, True, yo)

    def exp_id(codigo):
        fila = con.execute("SELECT id FROM expedientes WHERE codigo = ?", (codigo,)).fetchone()
        return fila[0] if fila else ""

    for datos in (
        {"titulo": "Reunión con la clienta: distribución de planta baja", "fecha": lunes + timedelta(days=3),
         "hora_inicio": "10:00", "hora_fin": "11:00", "expediente_id": exp_id("E26_001"), "lugar": "Estudio",
         "con_quien": "María López"},
        {"titulo": "Visita de obra: replanteo", "clase": "visita", "fecha": lunes + timedelta(days=8),
         "hora_inicio": "09:30", "expediente_id": exp_id("E26_001"), "lugar": "C/ Olivo 12"},
        {"titulo": "Llamar al Ayuntamiento por la licencia", "clase": "llamada", "fecha": hoy + timedelta(days=1),
         "expediente_id": exp_id("E26_004"), "aviso_dias": "1"},
        {"titulo": "Reunión semanal del estudio", "fecha": lunes, "hora_inicio": "09:00", "hora_fin": "09:30",
         "repeticion": "semanal"},
        {"titulo": "Revisar el seguro de responsabilidad civil", "clase": "recordatorio",
         "fecha": hoy + timedelta(days=12), "aviso_dias": "7", "visibilidad": "privado"},
    ):
        datos = {**datos, "fecha": datos["fecha"].isoformat(), "participantes": [yo]}
        an.guardar(con, datos, ctx)
    for dias, nombre in ((6, "Fiesta local (inventada)"), (20, "Feria (inventada)")):
        fecha = (hoy + timedelta(days=dias)).isoformat()
        if not con.execute("SELECT 1 FROM festivos WHERE fecha = ?", (fecha,)).fetchone():
            personas.anadir_festivo(con, fecha, nombre)
    if e3 := exp_id("E26_003"):
        exp.cambiar_visita(con, e3, (hoy + timedelta(days=2)).isoformat())
    # Fechas previstas de los hitos pendientes que no la tengan: uno cada tres semanas.
    from . import hitos

    for n, (id_h,) in enumerate(con.execute("SELECT id FROM hitos_facturacion WHERE estado = 'pendiente'"
                                            " AND fecha_prevista IS NULL ORDER BY expediente_id, orden LIMIT 4").fetchall()):
        hitos.cambiar_fecha(con, id_h, (hoy + timedelta(days=5 + 21 * n)).isoformat())


def completar_demo_superficies(con) -> None:
    """P3C: superficies y usos de dos viviendas, escritas una sola vez en el expediente."""
    from decimal import Decimal as D

    from . import superficies as sup

    ejemplos = {
        "E26_001": [("VIV_UNI_AISLADA", "distribuida", "156,40", "Vivienda"), ("VIV_UNI_AISLADA", "porches", "30", "Porche")],
        "E26_004": [("VIV_UNI_AISLADA", "distribuida", "170", "Vivienda"), ("VIV_UNI_AISLADA", "garaje", "30", "Garaje"),
                    ("VIV_UNI_AISLADA", "piscina", "32", "Piscina"),
                    ("VIV_UNI_AISLADA", "urbanizacion", "250", "Jardín y accesos")],
    }
    for codigo, filas in ejemplos.items():
        fila = con.execute("SELECT id FROM expedientes WHERE codigo = ?", (codigo,)).fetchone()
        if fila:
            sup.guardar_filas(con, fila[0], [sup.Fila(t, c, "obra_nueva", D(m2.replace(",", ".")), concepto=n)
                                             for t, c, m2, n in filas])


def completar_demo_seguimiento(con, carpeta_expedientes: Path | str | None = None) -> None:
    """P9: pasos de los encargos y un expediente de dirección de obra (E26_001) con plazos, un trámite, cinco
    entradas del diario (con fotos si hay carpeta de expedientes), dos certificaciones, un hito ligado a un paso y
    su fila para el seguro de RC."""
    from datetime import date, timedelta

    from . import obra
    from . import seguimiento as seg

    for (id_e,) in con.execute("SELECT id FROM expedientes WHERE estado = 'encargo'").fetchall():
        seg.copiar_pasos(con, id_e)
    fila = con.execute("SELECT id FROM expedientes WHERE codigo = 'E26_001'").fetchone()
    if fila is None:
        return
    e = fila[0]
    hoy = date.today()
    dia = lambda n: (hoy + timedelta(days=n)).isoformat()           # noqa: E731
    pasos = seg.pasos(con, e)
    for p in pasos[:9]:
        seg.marcar_paso(con, p["id"], True, dia(-120 + 10 * pasos.index(p)))
    seg.crear_plazo(con, e, "caducidad", "Caducidad de la licencia: empezar las obras", dia(20), 15)
    seg.crear_plazo(con, e, "requerimiento", "Aportar el certificado de eficiencia energética del proyecto",
                    dia(-3), 5, "Lo pide el Ayuntamiento antes de la primera ocupación")
    seg.crear_tramite(con, e, "Ayuntamiento de Ogíjares", "Licencia de obra mayor", estado="resuelto",
                      fecha_presentacion=dia(-90), numero_registro="2026/00123")
    seg.crear_tramite(con, e, "Compañía eléctrica", "Suministro provisional de obra", estado="presentado",
                      fecha_presentacion=dia(-20), proxima_revision=dia(5))
    obra.guardar_datos(con, e, fecha_inicio=dia(-30), fecha_fin_prevista=dia(300), contratista="Construcciones Ejemplo SL",
                       importe_contrata_cent=24500000, control_economico=True)
    foto = None
    if carpeta_expedientes:
        try:
            import io

            from PIL import Image

            b = io.BytesIO()
            Image.new("RGB", (320, 240), (150, 140, 120)).save(b, "JPEG")
            foto = b.getvalue()
        except ImportError:
            foto = None
    entradas = [
        ("visita", -28, "Replanteo de la vivienda con el constructor. Se comprueban alineaciones y cotas.",
         "Jefe de obra, promotora", dia(-21)),
        ("orden", -28, "Ejecutar la cimentación según el plano E-01, con hormigón HA-25.", None, None),
        ("visita", -21, "Cimentación terminada. Se revisan las armaduras de las zapatas antes de hormigonar.",
         "Jefe de obra", dia(-7)),
        ("asistencia", -14, "Asistencia a la recepción del hormigón de la cimentación.", None, None),
        ("visita", -7, "Estructura de planta baja en curso. Sin incidencias.", "Jefe de obra, aparejadora", dia(7)),
    ]
    for clase, n, texto, asistentes, proxima in entradas:
        adjuntos = [(f"foto_{clase}.jpg", foto)] if foto and clase == "visita" else []
        obra.anotar(con, e, clase=clase, texto=texto, fecha=dia(n), asistentes=asistentes, proxima_visita=proxima,
                    adjuntos=adjuntos, carpeta_expedientes=carpeta_expedientes if adjuntos else None)
    ultima = obra.diario(con, e, "visita")[0]
    obra.guardar_borrador(con, ultima["id"], "La estructura de planta baja avanza según lo previsto.")
    obra.anadir_certificacion(con, e, dia(-15), 3675000, "Movimiento de tierras y cimentación")
    obra.anadir_certificacion(con, e, dia(-1), 4900000, "Estructura de planta baja")
    hito = con.execute("SELECT id FROM hitos_facturacion WHERE expediente_id = ? AND estado = 'pendiente'"
                       " ORDER BY orden LIMIT 1", (e,)).fetchone()
    pendiente = seg.proximo_paso(con, e)
    if hito and pendiente:
        seg.ligar_hito(con, hito[0], pendiente["id"])
    seg.guardar_rc(con, e, seg.propuesta_rc(con, e, hoy.year))


FUENTE_DEMO = "Inventado para la demostración: no sale de ningún boletín"


def completar_demo_p26(con) -> str | None:
    """P26: la delineante, empleada con el convenio de oficinas de Salamanca (nivel ADM, a jornada completa), y precios
    del convenio inventados para 2026, para probar la nómina por cantidades: recargo de la hora extra del 75 %,
    0,30 €/km (pasa del exento: se ve la parte que tributa), media dieta de 20 €, dieta completa de 60 € y teletrabajo
    a 3 € el día con un máximo de 25 € al mes. Aparte de `crear_demo`, como la de P23: la llaman el lanzador, la demo
    aislada del navegador y la prueba de todas las pantallas. Devuelve el id del empleado."""
    from . import nominas_precios as np_
    from . import personal as pers

    fila = con.execute("SELECT id FROM personas_equipo WHERE nombre LIKE 'Delineante%'").fetchone()
    if fila is None:
        return None
    hecho = con.execute("SELECT id FROM empleados WHERE persona_id = ?", (fila[0],)).fetchone()
    if hecho:
        return hecho[0]
    id_e = pers.guardar(con, fila[0], {
        "clase": "empleado", "fecha_alta": "2026-01-01", "nif": "00000000T", "anio_nacimiento": "1994",
        "situacion_familiar": "3", "jornada_horas_semana": "38", "grupo_cotizacion": "5", "contrato": "1",
        "convenio_id": "oficinas_sa", "nivel": "ADM", "nss": "281234567840"})
    for clave, valor in (("recargo_hora_extra_pct", "75"), ("km", "0,30"), ("dieta_media", "20"),
                         ("dieta_completa", "60"), ("teletrabajo_dia", "3"), ("teletrabajo_mes", "25")):
        np_.guardar(con, "oficinas_sa", 2026, clave, None, valor, FUENTE_DEMO, "revisar")
    return id_e


def completar_demo_p18(con) -> None:
    """P18: tareas en varios estados (una sale de un paso), un plan de la semana, una ausencia solicitada y un día de
    teletrabajo, el avance de dos meses de E26_004 y un subcontrato con una factura del colaborador.

    Producción de E26_004 calculada a mano: hace dos meses, firma 100 % (5.186,00) y básico 40 % (2.593,00) = 7.779,00 €;
    el mes pasado, básico hasta el 100 % (3.889,50) y ejecución 20 % (1.555,80) = 5.445,30 €."""
    from datetime import date, timedelta

    from . import personas, produccion, seguimiento, subcontratos, tareas
    from . import operaciones as op

    hoy = date.today()
    lunes = hoy - timedelta(days=hoy.weekday())
    dia = lambda n: (lunes + timedelta(days=n)).isoformat()      # noqa: E731

    def uno(sql, *args):
        fila = con.execute(sql, args).fetchone()
        return fila[0] if fila else None

    yo = uno("SELECT id FROM personas_equipo WHERE nombre = 'Arquitecto del estudio'")
    delineante = uno("SELECT id FROM personas_equipo WHERE nombre LIKE 'Delineante%'")
    e1, e4 = uno("SELECT id FROM expedientes WHERE codigo = 'E26_001'"), uno("SELECT id FROM expedientes WHERE codigo = 'E26_004'")
    if not (yo and delineante and e1 and e4):
        return
    # Tareas
    paso = seguimiento.proximo_paso(con, e1)
    if paso:
        t = tareas.desde_paso(con, paso["id"], yo)
        tareas.guardar(con, t, {"dia_previsto": dia(2), "horas_previstas": "2"})
    memoria = tareas.crear(con, "Redactar la memoria de calidades", expediente_id=e4, persona_id=delineante,
                           dia_previsto=dia(1), vence=dia(4), horas_previstas="6", prioridad="alta")
    tareas.mover(con, memoria, "en_curso")
    tareas.comentar(con, memoria, "Usar la del último proyecto de vivienda como base.")
    calculo = tareas.crear(con, "Pedir presupuesto al calculista", expediente_id=e4, persona_id=yo,
                           detalle="Esperando a que conteste.")
    tareas.mover(con, calculo, "en_espera")
    tareas.crear(con, "Renovar el certificado digital del estudio", persona_id=yo,
                 vence=(hoy - timedelta(days=3)).isoformat())
    tareas.crear(con, "Revisar las mediciones del básico", expediente_id=e4, persona_id=delineante,
                 dia_previsto=dia(3), horas_previstas="4")
    hecha = tareas.crear(con, "Preparar la documentación para el Ayuntamiento", expediente_id=e4, persona_id=yo)
    tareas.mover(con, hecha, "hecha")
    # Ausencias: la delineante pide vacaciones (pendientes del visto bueno) y teletrabaja el viernes
    personas.anadir_ausencia(con, delineante, dia(21), dia(25), "vacaciones", "Puente", estado="solicitada")
    personas.anadir_ausencia(con, delineante, dia(4), dia(4), "teletrabajo")
    # Producción de dos meses en E26_004
    hitos = {h["nombre"]: h["id"] for h in produccion.hitos(con, expediente=e4)}
    este = f"{hoy.year:04d}-{hoy.month:02d}"
    anterior = produccion.mes_anterior(este)
    hace_dos = produccion.mes_anterior(anterior)
    if {"Firma del encargo", "Proyecto básico", "Proyecto de ejecución"} <= set(hitos):
        produccion.anotar(con, hitos["Firma del encargo"], hace_dos, "100")
        produccion.anotar(con, hitos["Proyecto básico"], hace_dos, "40")
        produccion.anotar(con, hitos["Proyecto básico"], anterior, "100")
        produccion.anotar(con, hitos["Proyecto de ejecución"], anterior, "20", "Plantas generales dibujadas")
    # Subcontrato con una factura del colaborador (pagada, para no dejar nada pendiente de pago en la demo)
    from . import terceros as ter

    calculista = ter.crear_tercero(con, nombre="Estudio de cálculo (ejemplo)", es_proveedor=1)
    id_s = subcontratos.crear(con, e4, calculista, "Cálculo de la estructura y planos de estructura", "1.800",
                              fecha=f"{anterior}-05", estado="contratado", forma_pago="50 % al encargo y 50 % a la entrega",
                              nota="Incluye una visita a obra para resolver dudas.")
    id_f = op.apuntar(con, "gasto_factura", {"fecha": f"{anterior}-20", "tercero": calculista, "numero": "EC-2026-14",
                                             "total": "1089", "iva_pct": "21", "tipo_gasto": "623",
                                             "banco": "banco", "concepto": "50 % del cálculo de estructura",
                                             "expediente": e4})
    subcontratos.ligar(con, id_s, id_f)
