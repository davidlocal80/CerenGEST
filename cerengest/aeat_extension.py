"""Datos de una proforma para rellenar la factura en la aplicación VERI*FACTU de la AEAT.

La extensión de Chrome «CerenGEST → AEAT» (carpeta extension_chrome/) los pide a CerenGEST,
que corre en este equipo (127.0.0.1), con una clave propia del equipo. La extensión solo
rellena el formulario: nunca emite la factura. La emite la persona, en la aplicación de la
AEAT, después de revisarla.

Los importes van como los escribe la aplicación de la AEAT: con coma decimal y sin puntos
de miles («1234,56»).
"""

from __future__ import annotations

import secrets
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from . import proformas
from .bd import transaccion
from .terceros import DatoInvalido

CLAVE = "clave_extension"     # en metadatos; es de este equipo: no se sincroniza


def carpeta() -> Path:
    """Dónde está la extensión en este equipo, para cargarla en Chrome: con el programa (instalado o no)."""
    from . import equipo

    return equipo.RAIZ / "extension_chrome"


class Conexiones:
    """Cuándo ha pedido datos la extensión por última vez, para comprobar en pantalla que conecta (P16). Va en la
    memoria del programa: no se guarda nada (lo anota un GET) y empieza de cero cada vez que se abre CerenGEST."""

    def __init__(self) -> None:
        self.buena: datetime | None = None
        self.mala: datetime | None = None

    def anotar(self, acertada: bool, ahora: datetime | None = None) -> None:
        ahora = ahora or datetime.now()
        if acertada:
            self.buena = ahora
        else:
            self.mala = ahora

    def estado(self) -> str:
        """«conecta», «clave» (ha llamado, pero con una clave que no es la de ahora) o «nada»."""
        if self.buena and (not self.mala or self.buena >= self.mala):
            return "conecta"
        return "clave" if self.mala else "nada"

    def cuando(self, hoy: date | None = None) -> str:
        """En llano, cuándo fue la llamada de la que habla `estado`."""
        momento = self.buena if self.estado() == "conecta" else self.mala
        if momento is None:
            return ""
        if momento.date() == (hoy or date.today()):
            return f"hoy a las {momento:%H:%M}"
        return f"el {momento:%d/%m/%Y} a las {momento:%H:%M}"


def clave(con) -> str | None:
    """La clave de la extensión de este equipo (solo lectura: se crea al arrancar con `asegurar_clave`)."""
    fila = con.execute("SELECT valor FROM metadatos WHERE clave = ?", (CLAVE,)).fetchone()
    return fila[0] if fila else None


def asegurar_clave(con) -> str:
    return clave(con) or nueva_clave(con)


def nueva_clave(con) -> str:
    valor = secrets.token_urlsafe(24)
    with transaccion(con):
        con.execute("INSERT INTO metadatos (clave, valor) VALUES (?, ?)"
                    " ON CONFLICT(clave) DO UPDATE SET valor = excluded.valor", (CLAVE, valor))
    return valor


def clave_valida(con, recibida: str | None) -> bool:
    fila = con.execute("SELECT valor FROM metadatos WHERE clave = ?", (CLAVE,)).fetchone()
    return bool(fila and recibida and secrets.compare_digest(fila[0], recibida))


def _imp(cent: int) -> str:
    return format(Decimal(cent) / 100, ".2f").replace(".", ",")


def _pct(valor) -> str:
    return format(Decimal(str(valor)).quantize(Decimal("0.1")), "f").replace(".", ",")


def lista(con) -> list[dict]:
    return [{"id": p["id"], "numero": p["numero"], "fecha": p["fecha"], "expediente": p["expediente"],
             "cliente": p["cliente"] or "", "concepto": p["concepto"], "total": _imp(p["total_cent"]),
             "cobrado": _imp(p["cobrado"])} for p in proformas.pendientes(con)]


def ficha(con, id_proforma: str, hoy: date | None = None) -> dict:
    """Todo lo que la extensión escribe en el formulario de nueva factura de la AEAT."""
    from .operaciones import siguiente_factura

    p = proformas.obtener(con, id_proforma)
    if p["estado"] != "emitida":
        raise DatoInvalido(f"La proforma {p['numero']} ya está facturada o anulada.")
    e = con.execute("SELECT * FROM expedientes WHERE id = ?", (p["expediente_id"],)).fetchone()
    t = con.execute("SELECT * FROM terceros WHERE id = ?", (e["cliente_id"],)).fetchone() if e["cliente_id"] else None
    if t is None:
        raise DatoInvalido(f"El expediente {e['codigo']} no tiene cliente.")
    falta = [n for n, v in (("NIF", t["nif"]), ("dirección", t["direccion"]), ("código postal", t["cp"]),
                            ("población", t["municipio"]), ("provincia", t["provincia"])) if not v]
    hoy = hoy or date.today()
    ref = siguiente_factura(con, hoy.year)                  # «F26_001»
    serie, numero = ref[:4], ref[4:]                        # serie «F26_» (creada en la AEAT) y número «001»
    anticipos = con.execute(
        "SELECT fecha, importe_cent FROM operaciones WHERE tipo = 'cobro_proforma' AND estado = 'activa'"
        " AND json_extract(datos, '$.proforma') = ? ORDER BY fecha", (p["id"],)).fetchall()
    meta = dict(con.execute("SELECT clave, valor FROM metadatos").fetchall())
    iban = (meta.get("iban"),) if meta.get("iban") else None
    # Datos del emisor (Configuración → Datos del estudio): la extensión los pone solo si en la AEAT
    # están vacíos («Mis datos» sin rellenar).
    emisor = {"nombre": meta.get("nombre", ""), "nif": meta.get("nif", ""),
              "persona": "F" if meta.get("tipo") == "persona_fisica" else "J", "pais": "ES",
              "via": meta.get("direccion", ""), "cp": meta.get("cp", ""), "poblacion": meta.get("municipio", ""),
              "provincia": meta.get("provincia", ""), "email": meta.get("email", ""),
              "telefono": meta.get("telefono", ""), "web": meta.get("web", "")}
    falta_emisor = [n for n, k in (("dirección", "via"), ("código postal", "cp"), ("población", "poblacion"),
                                   ("provincia", "provincia")) if not emisor[k]]
    a_pagar = p["total_cent"] - sum(a["importe_cent"] for a in anticipos)
    return {
        "proforma": {"id": p["id"], "numero": p["numero"], "expediente": e["codigo"]},
        "avisos": ([f"Al cliente le falta: {', '.join(falta)}. Complétalo en CerenGEST o en la AEAT."] if falta else [])
                  + ([f"A los datos del estudio les falta: {', '.join(falta_emisor)} (Configuración → Datos del "
                      "estudio)."] if falta_emisor else []),
        "emisor": emisor,
        "destinatario": {"nif": t["nif"] or "", "nombre": t["nombre"], "persona": t["tipo_persona"],
                         "pais": t["pais"] or "ES", "via": t["direccion"] or "", "cp": t["cp"] or "",
                         "poblacion": t["municipio"] or "", "provincia": t["provincia"] or "",
                         "email": t["email"] or "", "telefono": t["telefono"] or ""},
        "factura": {"serie": serie, "numero": numero, "referencia": ref, "fecha_expedicion": hoy.isoformat(),
                    "descripcion": p["concepto"] if e["codigo"] in p["concepto"] else f"{e['codigo']} · {p['concepto']}"},
        "lineas": [{"descripcion": l["descripcion"], "cantidad": "1", "importe_unitario": _imp(l["base_cent"]),
                    "base": _imp(l["base_cent"]), "tipo_iva": _pct(p["iva_pct"]), "clave_regimen": "01",
                    "calificacion": "S1" if p["iva_pct"] else ""} for l in proformas.lineas_de(p)],
        "retencion": ({"concepto": "Retención IRPF", "base": _imp(p["base_cent"]), "pct": _pct(p["ret_pct"]),
                       "importe": _imp(p["ret_cent"])} if p["ret_cent"] else None),
        "suplidos": _imp(p["suplidos_cent"]) if p["suplidos_cent"] else None,
        "anticipos": [{"fecha": a["fecha"], "importe": _imp(a["importe_cent"])} for a in anticipos],
        "pago": {"forma": "30", "iban": iban[0] if iban else "", "importe": _imp(max(a_pagar, 0)),
                 "observaciones": "Transferencia bancaria. Indique el número de factura en el concepto."},
        "totales": {"base": _imp(p["base_cent"]), "iva": _imp(p["iva_cent"]), "total": _imp(p["total_cent"])},
    }
