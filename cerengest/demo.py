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
                              tipo_encargo="PROY_VIV", estado="encargo", cliente_id=c1,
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
                              tipo_encargo="CEE_PISO", estado="terminado", cliente_id=c3,
                              procedencia="Inmobiliaria", importe_cent=16500)
    exp.asignar_persona(con, e2, c3, "promotor")
    exp.asignar_tecnico(con, e2, t1, "proyectista")

    exp.crear_expediente(con, "E26_003", "Reforma de nave en Armilla", tipo_encargo="PROY_REF",
                         cliente_id=c2, procedencia="Web", importe_cent=600000)

    cont.registrar_asiento(con, "2026-02-15", "Factura 2026-001 · E26_002", [
        Linea("430", debe_cent=17325, tercero_id=c3, expediente_id=e2),
        Linea("705", haber_cent=14318, expediente_id=e2),
        Linea("477", haber_cent=3007),
    ])
    cont.registrar_asiento(con, "2026-02-20", "Cobro factura 2026-001", [
        Linea("572", debe_cent=17325),
        Linea("430", haber_cent=17325, tercero_id=c3),
    ])
    cont.registrar_asiento(con, "2026-03-01", "Papelería", [
        Linea("629", debe_cent=4000), Linea("472", debe_cent=840), Linea("572", haber_cent=4840),
    ])
    return con, recuperacion
