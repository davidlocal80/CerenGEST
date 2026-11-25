"""Encadenamiento de los registros de un sistema (prototipo P21).

Orden HAC/1177/2024, art. 7: para un obligado, cada sistema produce **una única cadena**, con altas y anulaciones
juntas; cada registro lleva la identificación de la factura del registro anterior y su huella, y el primero lo dice
(`PrimerRegistro = S`). Con dos equipos que facturan sin conexión, cada equipo sería un sistema con su número de
instalación y su propia `Cadena` (ver `docs/verifactu/requisitos.md`, punto 4).

En el prototipo la cadena vive en memoria. En un programa de verdad, el último registro se guardaría en la base de
la entidad, solo para el equipo que lo generó, y nunca se encadenaría sobre un registro llegado de otro equipo.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from ..registros_aeat import huella
from ..registros_aeat.registro import NS_SF, Anterior, Factura, Sistema, alta, anulacion, fecha

_NS = {"sf": NS_SF}
_SIN_HUELLA = "0" * 64              # se sustituye por la de verdad nada más escribir el registro


class Cadena:
    """Los registros de un sistema, uno detrás de otro."""

    def __init__(self, sistema: Sistema, anterior: Anterior | None = None, ultima_hora: datetime | None = None):
        self.sistema = sistema
        self.anterior = anterior
        self.ultima_hora = ultima_hora
        self.registros: list = []

    def _comprobar_hora(self, momento: datetime) -> None:
        # OM art. 7.i.2.º: un registro no puede llevar una hora de más de un minuto antes que el anterior.
        if self.ultima_hora is not None and momento < self.ultima_hora - timedelta(minutes=1):
            raise ValueError("La hora del equipo es anterior a la del último registro: revisa el reloj.")

    def _cerrar(self, registro, emisor: str, num_serie: str, fecha_xml: str, momento: datetime):
        valor = huella.poner(registro)
        self.anterior = Anterior(emisor, num_serie, fecha_xml, valor)
        self.ultima_hora = momento
        self.registros.append(registro)
        return registro

    def alta(self, f: Factura, momento: datetime, incidencia: bool = False):
        self._comprobar_hora(momento)
        registro = alta(f, self.sistema, self.anterior, momento, _SIN_HUELLA, incidencia=incidencia)
        return self._cerrar(registro, f.emisor_nif, f.num_serie, fecha(f.fecha), momento)

    def anulacion(self, emisor_nif: str, num_serie: str, fecha_expedicion: date, momento: datetime):
        self._comprobar_hora(momento)
        registro = anulacion(emisor_nif, num_serie, fecha_expedicion, self.sistema, self.anterior, momento,
                             _SIN_HUELLA)
        return self._cerrar(registro, emisor_nif, num_serie, fecha(fecha_expedicion), momento)


def _identificacion(registro) -> tuple[str, str, str]:
    alta_ = registro.tag.endswith("RegistroAlta")
    sufijo = "" if alta_ else "Anulada"
    return tuple(registro.findtext(f"sf:IDFactura/sf:{campo}{sufijo}", namespaces=_NS)
                 for campo in ("IDEmisorFactura", "NumSerieFactura", "FechaExpedicionFactura"))


def comprobar(registros: list) -> list[str]:
    """Revisa una cadena ya escrita: la huella de cada registro y su enlace con el anterior. Devuelve los fallos."""
    fallos = []
    for i, registro in enumerate(registros, 1):
        if registro.findtext("sf:Huella", namespaces=_NS) != huella.de_registro(registro):
            fallos.append(f"Registro {i}: la huella no corresponde a sus datos.")
        primero = registro.find("sf:Encadenamiento/sf:PrimerRegistro", namespaces=_NS) is not None
        if i == 1:
            continue
        if primero:
            fallos.append(f"Registro {i}: dice ser el primero de la cadena y no lo es.")
            continue
        previo = registros[i - 2]
        ant = registro.find("sf:Encadenamiento/sf:RegistroAnterior", namespaces=_NS)
        esperado = (*_identificacion(previo), previo.findtext("sf:Huella", namespaces=_NS))
        visto = tuple(ant.findtext(f"sf:{c}", namespaces=_NS)
                      for c in ("IDEmisorFactura", "NumSerieFactura", "FechaExpedicionFactura", "Huella"))
        if visto != esperado:
            fallos.append(f"Registro {i}: no enlaza con el registro {i - 1}.")
    return fallos
