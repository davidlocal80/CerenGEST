"""Sincronización automática en segundo plano (P6 · A5.2).

Un hilo aparte sincroniza al abrir la entidad, cada `INTERVALO` segundos y al cerrar. Abre **su propia conexión**
a la base con la clave local (la de la web no se comparte entre hilos); las dos esperan hasta 5 segundos si la
otra está escribiendo (`busy_timeout`, en `entidad._conectar`). Si la carpeta de sincronización no está (Dropbox
parado, disco sin conectar), no es un error: queda anotado y se reintenta en la vuelta siguiente.
"""

from __future__ import annotations

import threading
from pathlib import Path

from . import claves, entidad
from . import sincronizacion as sync

INTERVALO = 300          # segundos (por defecto 5 minutos; pendiente de confirmar con David)


class Sincronizador:
    def __init__(self, ruta: Path, id_entidad: str, maestra: bytes | None, *, intervalo: float = INTERVALO,
                 avisar=print) -> None:
        self.ruta, self.id, self._maestra = Path(ruta), id_entidad, maestra
        self.intervalo = intervalo
        self.avisar = avisar
        self._despertar = threading.Event()
        self._parar = False
        self._cerrojo = threading.Lock()        # nunca dos sincronizaciones a la vez
        self._hilo: threading.Thread | None = None

    @property
    def activo(self) -> bool:
        return self._hilo is not None and self._hilo.is_alive()

    def arrancar(self) -> None:
        if self.activo:
            return
        self._parar = False
        self._hilo = threading.Thread(target=self._bucle, name=f"sincronizacion-{self.id}", daemon=True)
        self._hilo.start()

    def _bucle(self) -> None:
        while not self._parar:
            self.una_vez()
            self._despertar.wait(self.intervalo)
            self._despertar.clear()

    def una_vez(self) -> sync.Informe | None:
        """Sincroniza ya (en el hilo que llama) con una conexión propia. Devuelve el informe o None si ha fallado
        (el motivo queda en el estado de la sincronización)."""
        with self._cerrojo:
            try:
                con = entidad._conectar(self.ruta, claves.leer_local(self.id))
            except Exception as exc:          # la base no se abre: no hay dónde anotarlo
                self.avisar(f"Sincronización: no se ha podido abrir la base: {exc}")
                return None
            try:
                # La maestra se lee cada vez: tras un cambio de clave (B5) es otra. Un equipo limitado no tiene.
                maestra = claves.leer_de_almacen(self.id) or self._maestra
                informe = sync.sincronizar(con, maestra)
            except Exception as exc:
                sync.anotar_estado(con, error=str(exc) or exc.__class__.__name__)
                return None
            else:
                sync.anotar_estado(con, informe=informe)
                return informe
            finally:
                con.close()

    def parar(self, *, ultima: bool = True) -> None:
        """Para el hilo y, si `ultima`, sincroniza una última vez (al cerrar la entidad)."""
        self._parar = True
        self._despertar.set()
        if self._hilo is not None:
            self._hilo.join(timeout=120)
            self._hilo = None
        if ultima:
            self.una_vez()
