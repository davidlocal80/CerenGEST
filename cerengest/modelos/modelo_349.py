"""Modelo 349: operaciones intracomunitarias."""

from __future__ import annotations

from .. import operaciones as op
from .comun import Borrador, _comprobar_largo, _identificacion, an, nif9, num, texto_aeat
from .modelo_190 import _sustitutiva


# --- Modelo 349 -------------------------------------------------------------------------------------

def _borrador_349(con, ejercicio: int, periodo: str) -> Borrador:
    from .. import internacional as intl
    from .. import nif as nifmod

    desde, hasta = op.trimestre_fechas(f"{ejercicio}-{periodo}")
    b = Borrador("349", ejercicio, periodo, "Declaración recapitulativa de operaciones intracomunitarias", desde, hasta,
                 "", presentacion="Sede de la AEAT → Modelo 349 → Presentación mediante fichero (TGVI online): "
                                  "«Leer fichero», «Validar», revisa el resumen y «Firmar y enviar».")
    _identificacion(con, b)
    r = intl.resumen_349(con, f"{ejercicio}-{periodo}")
    for l in r["lineas"]:
        if not nifmod.prefijo_ue(l["nif_completo"]):
            b._c("error", f"«{l['nombre']}» no tiene un NIF-IVA de la UE válido.")
            continue
        v = intl.ultima_vies(con, l["nif_completo"])
        if v is None:
            b._c("aviso", f"El NIF-IVA {l['nif_completo']} ({l['nombre']}) no se ha comprobado en VIES.")
        elif not v["valido"]:
            b._c("error", f"VIES dijo que {l['nif_completo']} ({l['nombre']}) no es válido.")
        b.registros.append({"pais": l["pais"], "nif": l["nif"], "nombre": texto_aeat(l["nombre"]), "clave": l["clave"],
                            "base": l["base"]})
    if not b.registros:
        b._c("error", "No hay operaciones intracomunitarias en el periodo: no hay que presentar el 349.")
    if not r["cuadra"]:
        b._c("error", f"No cuadra con la casilla 10 del 303 ({op._eur(r['casilla10'])} €).")
    if not b.identificacion["telefono"] or not b.identificacion["contacto"]:
        b._c("error", "Falta el teléfono o la persona de contacto: ponlos en Configuración → Datos del estudio.")
    b.casillas = {"operadores": len(b.registros), "importe": sum(x["base"] for x in b.registros)}
    b.tipos_declaracion = [("T", "Presentación por fichero")]
    b.operaciones = [x[0] for x in con.execute(
        """SELECT DISTINCT o.id FROM iva_lineas l JOIN operaciones o ON o.id = l.operacion_id WHERE o.estado = 'activa'
           AND l.regimen IN ('ue_bienes', 'ue_servicios') AND l.fecha BETWEEN ? AND ?""", (desde, hasta))]
    b.secciones = [{"titulo": "Resumen", "filas": [
        ("", "Número total de operadores intracomunitarios", ("n", b.casillas["operadores"])),
        ("", "Importe de las operaciones intracomunitarias", b.casillas["importe"])]}]
    return b


def _fichero_349(d: dict) -> str:
    ident, ej, per = d["identificacion"], d["ejercicio"], d["periodo"]
    regs = d["registros"]
    t1 = ("1349" + str(ej) + nif9(ident["nif"]) + an(ident["nombre"], 40) + " " + num(int(ident["telefono"] or 0), 9)
          + an(ident["contacto"], 40) + d["opciones"]["numero"] + _sustitutiva(d) + per
          + num(len(regs), 9) + num(sum(r["base"] for r in regs), 15) + num(0, 9) + num(0, 15) + " " + " " * 204
          + " " * 9 + " " * 101)
    lineas = [_comprobar_largo(t1, 500, "349 registro 1")]
    for r in regs:
        t2 = ("2349" + str(ej) + nif9(ident["nif"]) + " " * 58 + an(r["pais"], 2) + an(r["nif"], 15) + an(r["nombre"], 40)
              + r["clave"] + num(r["base"], 13) + " " * 32 + " " * 17 + " " * 40 + " " * 265)
        lineas.append(_comprobar_largo(t2, 500, "349 registro 2"))
    return "\r\n".join(lineas) + "\r\n"
