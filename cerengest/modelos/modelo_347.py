"""Modelo 347: operaciones con terceros."""

from __future__ import annotations

import json
from .. import limites
from .comun import Borrador, _comprobar_largo, _identificacion, an, nif9, num, texto_aeat
from .modelo_184 import _signo
from .modelo_190 import _provincia, _sustitutiva


# Los dos umbrales (importe anual con una misma persona y cobros en efectivo) están en el archivo de límites
# del ejercicio (`limites.del_anio`, P16).


def operaciones_347(con, ejercicio: int) -> list[dict]:
    """Clientes (clave B) y proveedores (clave A) que pasan del umbral del 347 en el año, IVA incluido.

    Solo operaciones interiores con factura: fuera quedan las compras y ventas con otros países (349,
    importaciones), los gastos sin factura y todo lo que lleva retención, que ya se declara en un 190:
    las compras a profesionales (en el nuestro) y las ventas en que el cliente nos retiene (en el suyo).
    """
    filas = con.execute(
        """SELECT o.id, o.tipo, o.fecha, o.tercero_id, o.datos,
                  SUM(l.base_cent + l.cuota_cent) AS importe
           FROM operaciones o JOIN iva_lineas l ON l.operacion_id = o.id
           WHERE o.estado = 'activa' AND substr(o.fecha, 1, 4) = ?
             AND o.tipo IN ('factura_emitida', 'gasto_factura', 'rectificativa_emitida', 'rectificativa_recibida')
             AND l.regimen = 'interior'
             AND l.lado = CASE WHEN o.tipo IN ('factura_emitida', 'rectificativa_emitida') THEN 'repercutido'
                               ELSE 'soportado' END
           GROUP BY o.id""", (str(ejercicio),)).fetchall()
    por_tercero: dict[tuple, dict] = {}
    for f in filas:
        datos = json.loads(f["datos"])
        if (datos.get("ret_pct") or "0").strip("0,. ") != "":
            continue                                    # con retención: ya está declarado en un 190 (RGAT 33.2.i)
        if datos.get("justificante") == "ticket":
            continue                                    # ticket sin nuestro NIF: no identifica al destinatario (33.2.a)
        clave = "B" if f["tipo"] in ("factura_emitida", "rectificativa_emitida") else "A"   # los abonos restan
        r = por_tercero.setdefault((f["tercero_id"], clave), {"total": 0, "trimestres": [0, 0, 0, 0]})
        r["total"] += f["importe"]
        r["trimestres"][(int(f["fecha"][5:7]) - 1) // 3] += f["importe"]
    # Cobros en efectivo (caja, 570) de cada cliente
    metalico = dict(con.execute(
        """SELECT o.tercero_id, SUM(ap.debe_cent - ap.haber_cent) FROM operaciones o
           JOIN apuntes ap ON ap.asiento_id = o.asiento_id
           WHERE o.estado = 'activa' AND o.tipo IN ('cobro', 'cobro_proforma') AND ap.cuenta LIKE '570%'
             AND substr(o.fecha, 1, 4) = ? GROUP BY o.tercero_id""", (str(ejercicio),)).fetchall())
    resultado = []
    del_anio = limites.del_anio(ejercicio)
    for (id_t, clave), r in por_tercero.items():
        if r["total"] <= del_anio.umbral_347_cent:
            continue
        t = con.execute("SELECT * FROM terceros WHERE id = ?", (id_t,)).fetchone() if id_t else None
        efectivo = metalico.get(id_t, 0) if clave == "B" else 0
        resultado.append({"tercero_id": id_t, "nif": (t["nif"] if t else "") or "", "nombre": t["nombre"] if t else "",
                          "cp": t["cp"] if t else None, "pais": (t["pais"] if t else "ES") or "ES", "clave": clave,
                          "total": r["total"], "trimestres": r["trimestres"],
                          "metalico": efectivo if efectivo > del_anio.umbral_347_metalico_cent else 0})
    return sorted(resultado, key=lambda x: (x["clave"], x["nombre"]))


def obligado_347(con, ejercicio: int) -> bool:
    """Si hay que presentar el 347: algún cliente o proveedor pasa del umbral en el año."""
    return bool(operaciones_347(con, ejercicio))


def _borrador_347(con, ejercicio: int, periodo: str) -> Borrador:
    desde, hasta = f"{ejercicio}-01-01", f"{ejercicio}-12-31"
    b = Borrador("347", ejercicio, "0A", "Declaración anual de operaciones con terceras personas", desde, hasta, "",
                 presentacion="Sede de la AEAT → Modelo 347 → Presentación mediante fichero (TGVI online): "
                              "«Leer fichero», «Validar», revisa el resumen y «Firmar y enviar».")
    _identificacion(con, b)
    umbral = limites.euros(limites.del_anio(ejercicio).umbral_347_cent)
    for x in operaciones_347(con, ejercicio):
        if not x["nif"]:
            b._c("error", f"«{x['nombre'] or 'Sin nombre'}» pasa de {umbral} € y no tiene NIF.")
        provincia = _provincia(x["cp"])
        if not provincia:
            b._c("error", f"«{x['nombre']}» no tiene código postal: el 347 pide su provincia.")
        b.registros.append({"nif": x["nif"], "nombre": texto_aeat(x["nombre"]), "provincia": provincia or "00",
                            "clave": x["clave"], "total": x["total"], "trimestres": x["trimestres"],
                            "metalico": x["metalico"]})
    if not b.registros:
        b._c("error", f"Nadie pasa de {umbral} € en el año: no hay que presentar el 347.")
    if not b.identificacion["telefono"] or not b.identificacion["contacto"]:
        b._c("error", "Falta el teléfono o la persona de contacto: ponlos en Configuración → Datos del estudio.")
    b.casillas = {"declarados": len(b.registros), "importe": sum(r["total"] for r in b.registros)}
    b.tipos_declaracion = [("T", "Presentación por fichero")]
    b.secciones = [{"titulo": "Resumen", "filas": [
        ("", "Número total de personas y entidades", ("n", b.casillas["declarados"])),
        ("", "Importe total anual de las operaciones", b.casillas["importe"])]}]
    return b


def _fichero_347(d: dict) -> str:
    ident, ej, regs, c = d["identificacion"], d["ejercicio"], d["registros"], d["casillas"]
    t1 = ("1347" + str(ej) + nif9(ident["nif"]) + an(ident["nombre"], 40) + "T" + num(int(ident["telefono"] or 0), 9)
          + an(ident["contacto"], 40) + d["opciones"]["numero"] + _sustitutiva(d) + num(c["declarados"], 9)
          + _signo(c["importe"], 15) + num(0, 9) + _signo(0, 15) + " " * 205 + " " * 9 + " " * 88 + " " * 13)
    lineas = [_comprobar_largo(t1, 500, "347 registro 1")]
    for r in regs:
        trimestres = "".join(_signo(v, 15) + _signo(0, 15) for v in r["trimestres"])
        t2 = ("2347" + str(ej) + nif9(ident["nif"]) + nif9(r["nif"]) + " " * 9 + an(r["nombre"], 40) + "D"
              + r["provincia"] + "  " + " " + r["clave"] + _signo(r["total"], 15) + " " + " "
              + num(r["metalico"], 15) + _signo(0, 15) + (str(ej) if r["metalico"] else "0000") + trimestres
              + " " * 17 + " " + " " + " " + _signo(0, 15) + "000000" + " " * 195)
        lineas.append(_comprobar_largo(t2, 500, "347 registro de declarado"))
    return "\r\n".join(lineas) + "\r\n"
