"""Entidad de demostración con datos inventados, para probar la interfaz."""

from __future__ import annotations

from pathlib import Path

from . import contabilidad as cont
from . import entidad
from . import expedientes as exp
from . import terceros as ter
from .contabilidad import Linea

ID_DEMO = "demo"


def crear_demo(carpeta: Path | str):
    """Crea la entidad «demo» con datos de ejemplo. Devuelve (conexión, clave de recuperación)."""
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
    exp.fijar_dato(con, e1, "obra.pem", "245.000", fase="ejecucion")

    e2 = exp.crear_expediente(con, "E26_002", "Certificado energético piso C/ Manuel de Falla",
                              tipo_encargo="CEE_PISO", estado="presupuesto", cliente_id=c3,
                              procedencia="Inmobiliaria", importe_cent=16500)
    exp.asignar_persona(con, e2, c3, "promotor")
    exp.asignar_tecnico(con, e2, t1, "proyectista")

    e3 = exp.crear_expediente(con, "E26_003", "Informe de patologías en nave de Armilla", tipo_encargo="INFORME",
                              cliente_id=c2, procedencia="Web")

    completar_demo_fase2(con, e1, e2, e3)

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
    return con, recuperacion


def completar_demo_fase2(con, id_vivienda: str | None = None, id_cee: str | None = None,
                         id_informe: str | None = None) -> None:
    """Configuración de la calculadora y presupuestos de ejemplo (fase 2)."""
    from datetime import date, timedelta
    from decimal import Decimal as D

    from . import calculadora as calc
    from . import presupuestos as pres
    from .calculadora_config import CONFIG_DEMO

    from . import horas

    calc.cargar_configuracion(con, CONFIG_DEMO, date.today().year)
    yo = horas.crear_persona(con, "Arquitecto del estudio", "Arquitecto titular", 30, "31,50")
    colab = horas.crear_persona(con, "Delineante (ejemplo)", "Delineación", 20, "25")
    dia = lambda n: (date.today() - timedelta(days=n)).isoformat()  # noqa: E731
    horas.registrar(con, dia(2), yo, "1,5", actividad="GESTION", nota="Facturas y correo")
    horas.registrar(con, dia(3), yo, 2, actividad="COMERCIAL", nota="Visita a cliente")
    if id_cee:
        p = pres.crear(con, id_cee, calc.Entrada(tipo="CEE_PISO", modo="horas", horas_doc=D(5), km_ida=D(5)))
        pres.enviar(con, p)
        pres.aceptar(con, p)
        horas.registrar(con, dia(9), yo, 2, expediente_id=id_cee, nota="Visita y toma de datos")
        horas.registrar(con, dia(8), colab, 3, expediente_id=id_cee, nota="Modelización CE3X")
        horas.registrar(con, dia(7), yo, "1,5", expediente_id=id_cee, nota="Informe y registro")
        horas.registrar(con, dia(9), yo, "0,5", expediente_id=id_cee, tipo="VIAJE")
        exp.cambiar_estado(con, id_cee, "terminado")
    if id_informe:
        hace = (date.today() - timedelta(days=20)).isoformat()
        p = pres.crear(con, id_informe, calc.Entrada(tipo="INFORME", modo="horas", horas_doc=D(9), km_ida=D(12)),
                       fecha=hace)
        pres.enviar(con, p, hace)
    if id_vivienda:
        pres.crear(con, id_vivienda, calc.Entrada(
            tipo="PROYECTO_DO", modo="superficie", visitas=D(20), km_ida=D(15), pem=D(245000),
            usos=[{"superficie": D("186.4"), "uso": "Residencial", "tipologia": "Unifamiliar",
                   "intervencion": "Nueva planta"}],
            subuso="Unifamiliar aislada", factores_casa={"Topográfica": "Alto"}, plazo_semanas=D(16)))
        horas.registrar(con, dia(4), yo, 5, expediente_id=id_vivienda, nota="Anteproyecto")
        horas.registrar(con, dia(1), colab, 6, expediente_id=id_vivienda, nota="Planos de estado actual")
