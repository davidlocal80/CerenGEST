"""Lectura de Outlook clásico por automatización (P8, tarea 2). Solo lee y deja borradores: nunca envía ni borra.

- Si Outlook clásico no está instalado (o solo está el «nuevo Outlook», que no admite automatización), `disponible()`
  lo dice y la pantalla ofrece la alternativa: arrastrar los .msg a `Correos/Entrada` del expediente.
- Se leen la bandeja de entrada y los enviados de la cuenta principal; nunca la de correo no deseado.
- El identificador que se guarda es el Message-ID de internet (el mismo en todos los equipos); el EntryID de Outlook
  solo sirve para volver a pedir el mensaje en este equipo al archivarlo.

No se prueba en la suite (no hay Outlook): `tests/test_correo.py` sustituye este módulo por uno falso.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

from .correo import Mensaje
from .terceros import DatoInvalido

_CARPETAS = {"entrada": 6, "enviados": 5}         # olFolderInbox, olFolderSentMail
_CABECERAS = "http://schemas.microsoft.com/mapi/proptag/0x007D001F"     # PR_TRANSPORT_MESSAGE_HEADERS
_MESSAGE_ID = "http://schemas.microsoft.com/mapi/proptag/0x1035001F"    # PR_INTERNET_MESSAGE_ID
_SMTP = "http://schemas.microsoft.com/mapi/proptag/0x39FE001F"          # PR_SMTP_ADDRESS
_MAX = 400

NO_DISPONIBLE = ("No se puede leer Outlook en este equipo: hace falta el Outlook clásico de escritorio (el «nuevo "
                 "Outlook» no permite que otros programas lean el correo).")


@contextmanager
def _sesion():
    try:
        import pythoncom
        import win32com.client
    except ImportError as ex:
        raise DatoInvalido(NO_DISPONIBLE) from ex
    pythoncom.CoInitialize()
    app = None
    try:
        try:
            app = win32com.client.Dispatch("Outlook.Application")
            ns = app.GetNamespace("MAPI")
        except Exception as ex:
            raise DatoInvalido(NO_DISPONIBLE) from ex
        yield app, ns
    finally:
        app = None
        pythoncom.CoUninitialize()


def disponible() -> tuple[bool, str]:
    try:
        with _sesion() as (_, ns):
            ns.GetDefaultFolder(6)
        return True, ""
    except DatoInvalido as ex:
        return False, str(ex)
    except Exception as ex:          # Outlook abierto pero sin perfil, o pidiendo algo en pantalla
        return False, f"{NO_DISPONIBLE} Detalle: {ex}"


def _texto(objeto, atributo: str, defecto: str = "") -> str:
    try:
        return str(getattr(objeto, atributo) or defecto)
    except Exception:
        return defecto


def _propiedad(item, etiqueta: str) -> str:
    try:
        return str(item.PropertyAccessor.GetProperty(etiqueta) or "")
    except Exception:
        return ""


def _direccion(item) -> str:
    """Dirección SMTP real del remitente (en cuentas Exchange, la del usuario de Exchange)."""
    if _texto(item, "SenderEmailType") == "EX":
        try:
            usuario = item.Sender.GetExchangeUser()
            if usuario is not None:
                return str(usuario.PrimarySmtpAddress)
        except Exception:
            pass
        try:
            return str(item.Sender.PropertyAccessor.GetProperty(_SMTP))
        except Exception:
            pass
    return _texto(item, "SenderEmailAddress")


def _destinatarios(item) -> list[str]:
    """P27: direcciones SMTP de los destinatarios (para y copia). En cuentas Exchange, la del usuario de Exchange."""
    direcciones = []
    try:
        for i in range(1, item.Recipients.Count + 1):
            r = item.Recipients.Item(i)
            d = ""
            try:
                usuario = r.AddressEntry.GetExchangeUser()
                if usuario is not None:
                    d = str(usuario.PrimarySmtpAddress)
            except Exception:
                pass
            d = d or _propiedad(r, _SMTP) or _texto(r, "Address")
            if "@" in d:
                direcciones.append(d.strip().lower())
    except Exception:
        pass
    return direcciones


def _mensaje(item, carpeta: str) -> Mensaje:
    fecha = item.ReceivedTime if carpeta == "entrada" else item.SentOn
    fecha = datetime(fecha.year, fecha.month, fecha.day, fecha.hour, fecha.minute).isoformat(timespec="minutes")
    entry = _texto(item, "EntryID")
    adjuntos = []
    try:
        for i in range(1, item.Attachments.Count + 1):
            a = item.Attachments.Item(i)
            if int(getattr(a, "Type", 1)) == 1:         # olByValue (los incrustados y enlaces, no)
                adjuntos.append(str(a.FileName))
    except Exception:
        pass
    return Mensaje(id_outlook=_propiedad(item, _MESSAGE_ID).strip() or entry, fecha=fecha,
                   de_nombre=_texto(item, "SenderName"), de_direccion=_direccion(item), para=_texto(item, "To"),
                   asunto=_texto(item, "Subject"), cuerpo=_texto(item, "Body")[:20000], adjuntos=adjuntos,
                   cabeceras=_propiedad(item, _CABECERAS), carpeta=carpeta, entry_id=entry,
                   para_direcciones=_destinatarios(item))


def mensajes(dias: int = 7) -> list[Mensaje]:
    """Los mensajes de los últimos `dias` de la bandeja de entrada y de enviados, del más nuevo al más viejo."""
    limite = datetime.now() - timedelta(days=dias)
    resultado: list[Mensaje] = []
    with _sesion() as (_, ns):
        for carpeta, numero in _CARPETAS.items():
            items = ns.GetDefaultFolder(numero).Items
            campo = "[ReceivedTime]" if carpeta == "entrada" else "[SentOn]"
            items.Sort(campo, True)
            item = items.GetFirst()
            n = 0
            while item is not None and n < _MAX:
                n += 1
                if int(getattr(item, "Class", 0)) == 43:           # olMail (no citas ni avisos de lectura)
                    m = _mensaje(item, carpeta)
                    if datetime.fromisoformat(m.fecha) < limite:
                        break
                    resultado.append(m)
                item = items.GetNext()
    return sorted(resultado, key=lambda m: m.fecha, reverse=True)


def archivar_desde_outlook(con, entry_id: str, carpeta: str, id_expediente: str | None, carpeta_expedientes,
                           id_tercero: str | None = None, usuario: str | None = None) -> str:
    """Vuelve a pedir el mensaje a Outlook y lo archiva con `correo.archivar` (.msg y adjuntos permitidos), en el
    cliente o el proveedor y, si se elige, en el expediente (P27)."""
    from . import correo

    if carpeta not in _CARPETAS:
        raise DatoInvalido("Carpeta de Outlook desconocida.")
    with _sesion() as (_, ns):
        try:
            item = ns.GetItemFromID(entry_id)
        except Exception as ex:
            raise DatoInvalido("Ese correo ya no está en Outlook (¿se ha movido o borrado?). Vuelve a cargar la lista.") from ex
        m = _mensaje(item, carpeta)

        def guardar(destino: Path, adjuntos: list[str]) -> list[str]:
            item.SaveAs(str(destino / "mensaje.msg"), 9)            # 9 = olMSGUnicode
            usados, guardados = {"mensaje.msg"}, []
            for i in range(1, item.Attachments.Count + 1):
                a = item.Attachments.Item(i)
                if str(a.FileName) in adjuntos and int(getattr(a, "Type", 1)) == 1:
                    final = correo_nombre_libre(str(a.FileName), usados)
                    a.SaveAsFile(str(destino / final))
                    guardados.append(final)
            return guardados

        return correo.archivar(con, m, id_expediente, carpeta_expedientes, guardar, id_tercero, usuario)


def correo_nombre_libre(nombre: str, usados: set[str]) -> str:
    """Nombre de adjunto sin carpetas ni caracteres prohibidos y que no repita otro del mismo correo."""
    from .archivo import nombre_seguro

    limpio = nombre_seguro(Path(nombre).name, 120) or "adjunto"
    base, ext = Path(limpio).stem, Path(limpio).suffix
    final, n = limpio, 1
    while final.lower() in usados:
        n += 1
        final = f"{base}_{n}{ext}"
    usados.add(final.lower())
    return final


def borrador(para: str, asunto: str, cuerpo: str, adjuntos: list[Path]) -> None:
    """Crea el mensaje en Borradores y lo abre en pantalla. Nunca llama a Send."""
    with _sesion() as (app, _):
        try:
            item = app.CreateItem(0)                 # olMailItem
            item.To = para or ""
            item.Subject = asunto or ""
            item.Body = cuerpo or ""
            for a in adjuntos:
                item.Attachments.Add(str(Path(a).resolve()))
            item.Save()
            item.Display(False)
        except Exception as ex:
            raise DatoInvalido(f"Outlook no ha podido crear el borrador: {ex}") from ex
