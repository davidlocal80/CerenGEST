"""Migración desde CUENTAS_CEREN_<año>.xlsx (hojas CLIENTES, EXPEDIENTES y FACTURAS).

Reglas:
- Solo lee el Excel; nunca lo modifica. Usar siempre la copia de datos_prueba/.
- Todo se importa en una única transacción: o entra todo, o nada.
- Se puede repetir: lo que ya existe (mismo código) se salta.
- Lo dudoso no se inventa: se importa lo seguro y se anota un aviso en el informe.
- Las facturas no se importan todavía (fase 5): se usan para completar el
  cliente de los expedientes y crear los expedientes de años anteriores que
  se facturaron en este.

Uso:
    python -m cerengest.migracion datos_prueba/CUENTAS_CEREN_2025.xlsx --entidad ceren_prueba
"""

from __future__ import annotations

import re
import warnings
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from . import expedientes as exp
from . import nif as nifmod
from . import terceros as ter
from .bd import transaccion

# Columnas (0 = A) de cada hoja, según la fila de cabecera 3.
FILA_DATOS = 4
CLI = dict(codigo=0, nif=1, nombre=2, provincia=3, municipio=4, cp=5, direccion=6, telefono=7, email=8, observaciones=9)
EXP = dict(ref=0, fecha=1, provincia=2, acep=3, tipo=4, sup=5, precio=6, procedencia=7, concepto=8,
           fecha_visita=9, cliente=10, archivado=19, observaciones=20)
FAC = dict(numero=0, expediente=1, fecha=2, concepto=3, base=5, cliente=12)

_CODIGO_CLIENTE = re.compile(r"^C_\d+$")


@dataclass
class Aviso:
    nivel: str      # 'revisar' (hay que mirarlo) o 'info' (decisión tomada, para saberlo)
    hoja: str
    ref: str
    mensaje: str


@dataclass
class Informe:
    contadores: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    avisos: list[Aviso] = field(default_factory=list)

    def aviso(self, nivel, hoja, ref, mensaje):
        self.avisos.append(Aviso(nivel, hoja, str(ref), mensaje))

    def resumen(self) -> str:
        lineas = [f"  {k}: {v}" for k, v in self.contadores.items()]
        revisar = sum(1 for a in self.avisos if a.nivel == "revisar")
        lineas.append(f"  avisos para revisar: {revisar} · informativos: {len(self.avisos) - revisar}")
        return "\n".join(lineas)


# --- Utilidades de lectura ---------------------------------------------------------

def _texto(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    t = str(v).strip()
    return t or None


def _fecha(v) -> str | None:
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    t = _texto(v)
    if not t:
        return None
    for formato in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(t, formato).date().isoformat()
        except ValueError:
            pass
    return None


def _centimos(v) -> int | None:
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return int((Decimal(str(v)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    from .contabilidad import a_centimos

    return a_centimos(str(v))


def _cp(v) -> str | None:
    t = _texto(v)
    if t and t.isdigit() and len(t) < 5:
        t = t.zfill(5)  # Excel pierde el cero inicial: 6480 → 06480
    return t


def _filas(hoja):
    for n, fila in enumerate(hoja.iter_rows(min_row=FILA_DATOS, values_only=True), start=FILA_DATOS):
        yield n, fila


def _col(fila, i):
    return fila[i] if i < len(fila) else None


# --- Importación ---------------------------------------------------------------------

def _importar_clientes(con, hoja, inf: Informe) -> dict[str, str]:
    ids: dict[str, str] = {}
    existentes = {f["codigo"]: f["id"] for f in con.execute("SELECT id, codigo FROM terceros WHERE codigo IS NOT NULL")}
    por_nif: dict[str, list[str]] = defaultdict(list)

    for n, fila in _filas(hoja):
        codigo = _texto(_col(fila, CLI["codigo"]))
        if not codigo:
            continue
        nombre = _texto(_col(fila, CLI["nombre"]))
        resto = [_col(fila, i) for k, i in CLI.items() if k not in ("codigo", "nombre")]
        if not nombre:
            if any(v is not None for v in resto):
                inf.aviso("revisar", "CLIENTES", codigo, f"Fila {n}: tiene datos pero no nombre; no se importa.")
            else:
                inf.contadores["clientes: códigos vacíos (no se importan)"] += 1
            continue
        if codigo in existentes:
            ids[codigo] = existentes[codigo]
            inf.contadores["clientes: ya existían"] += 1
            continue

        notas = []
        nif_original = _texto(_col(fila, CLI["nif"]))
        nif = None
        if nif_original:
            try:
                nif = nifmod.validar(nif_original).valor
                por_nif[nif].append(codigo)
            except nifmod.NifInvalido as exc:
                notas.append(f"NIF en el Excel (no válido): {nif_original}")
                inf.aviso("revisar", "CLIENTES", codigo, f"{nombre}: NIF «{nif_original}» no válido ({exc}). Importado sin NIF.")
        if obs := _texto(_col(fila, CLI["observaciones"])):
            notas.append(obs)

        ids[codigo] = ter.crear_tercero(
            con, codigo=codigo, nombre=nombre, nif=nif,
            provincia=_texto(_col(fila, CLI["provincia"])), municipio=_texto(_col(fila, CLI["municipio"])),
            cp=_cp(_col(fila, CLI["cp"])), direccion=_texto(_col(fila, CLI["direccion"])),
            telefono=_texto(_col(fila, CLI["telefono"])), email=_texto(_col(fila, CLI["email"])),
            notas="\n".join(notas) or None, es_cliente=1,
        )
        inf.contadores["clientes: importados"] += 1

    for nif, codigos in por_nif.items():
        if len(codigos) > 1:
            inf.aviso("revisar", "CLIENTES", ", ".join(codigos),
                      f"Mismo NIF {nif} en varios códigos: ¿es el mismo cliente? Se han importado todos.")
    return ids


def _leer_facturas(hoja) -> dict[str, list[dict]]:
    """Facturas por expediente (solo cabeceras; las líneas de continuación se ignoran)."""
    por_exp: dict[str, list[dict]] = defaultdict(list)
    for _, fila in _filas(hoja):
        numero = _texto(_col(fila, FAC["numero"]))
        if not numero or not (_col(fila, FAC["fecha"]) or _col(fila, FAC["base"]) or _col(fila, FAC["cliente"])):
            continue
        ref = (_texto(_col(fila, FAC["expediente"])) or "").upper()
        por_exp[ref].append({
            "numero": numero, "fecha": _fecha(_col(fila, FAC["fecha"])),
            "concepto": _texto(_col(fila, FAC["concepto"])), "cliente": _texto(_col(fila, FAC["cliente"])),
        })
    return por_exp


def _importar_expedientes(con, hoja, ids_clientes, facturas, inf: Informe) -> None:
    existentes = {f[0] for f in con.execute("SELECT codigo FROM expedientes")}
    vistos = set()

    def crear(codigo, titulo, fecha_alta, estado, cliente_codigo, notas, origen_cliente=None, **extra):
        cliente_id = ids_clientes.get(cliente_codigo) if cliente_codigo else None
        id_e = exp.crear_expediente(con, codigo, titulo, fecha_alta=fecha_alta, estado=estado,
                                    cliente_id=cliente_id, notas="\n".join(notas) or None, **extra)
        if cliente_id:
            exp.asignar_persona(con, id_e, cliente_id, "promotor")
            if origen_cliente:
                inf.aviso("info", "EXPEDIENTES", codigo, f"Cliente {cliente_codigo} tomado de la factura {origen_cliente}.")
        return id_e

    for n, fila in _filas(hoja):
        codigo = (_texto(_col(fila, EXP["ref"])) or "").upper()
        if not codigo:
            continue
        if all(_col(fila, i) is None for k, i in EXP.items() if k != "ref"):
            inf.contadores["expedientes: referencias vacías (no se importan)"] += 1
            continue
        vistos.add(codigo)
        if codigo in existentes:
            inf.contadores["expedientes: ya existían"] += 1
            continue

        notas = []
        facs = facturas.get(codigo, [])
        acep = (_texto(_col(fila, EXP["acep"])) or "").upper()
        estado = {"SI": "encargo", "NO": "rechazado"}.get(acep, "encargo" if facs else "presupuesto")

        cliente_txt = _texto(_col(fila, EXP["cliente"]))
        cliente_codigo, origen = None, None
        if cliente_txt and _CODIGO_CLIENTE.match(cliente_txt) and cliente_txt in ids_clientes:
            cliente_codigo = cliente_txt
        elif cliente_txt:
            notas.append(f"Cliente en el Excel: {cliente_txt}")
            inf.aviso("revisar", "EXPEDIENTES", codigo,
                      f"Cliente «{cliente_txt}» no es un código de cliente existente; anotado en notas.")
        if not cliente_codigo and facs and facs[0]["cliente"] in ids_clientes:
            cliente_codigo, origen = facs[0]["cliente"], facs[0]["numero"]
        if cliente_codigo and any(f["cliente"] and f["cliente"] != cliente_codigo for f in facs):
            otros = sorted({f["cliente"] for f in facs if f["cliente"] != cliente_codigo})
            inf.aviso("info", "EXPEDIENTES", codigo,
                      f"Facturado a otro cliente ({', '.join(otros)}) distinto del cliente del expediente ({cliente_codigo}).")

        fecha_alta = _fecha(_col(fila, EXP["fecha"]))
        if not fecha_alta:
            fecha_alta = f"20{codigo[1:3]}-01-01" if re.match(r"^E\d{2}_", codigo) else date.today().isoformat()
            inf.aviso("revisar", "EXPEDIENTES", codigo, f"Sin fecha: se ha puesto {fecha_alta}.")

        concepto = _texto(_col(fila, EXP["concepto"]))
        tipo = _texto(_col(fila, EXP["tipo"]))
        if obs := _texto(_col(fila, EXP["observaciones"])):
            notas.append(obs)
        extra = {}
        if tipo:
            extra["tipo_encargo"] = tipo
        if proc := _texto(_col(fila, EXP["procedencia"])):
            extra["procedencia"] = proc
        if fv := _fecha(_col(fila, EXP["fecha_visita"])):
            extra["fecha_visita"] = fv
        precio = _col(fila, EXP["precio"])
        if precio is not None:
            extra["importe_cent"] = _centimos(precio)

        id_e = crear(codigo, concepto or tipo or codigo, fecha_alta, estado, cliente_codigo, notas, origen, **extra)
        if prov := _texto(_col(fila, EXP["provincia"])):
            exp.fijar_dato(con, id_e, "emplazamiento.provincia", prov)
        sup = _col(fila, EXP["sup"])
        if sup is not None:
            try:
                exp.fijar_dato(con, id_e, "obra.sup_construida", sup)
            except ter.DatoInvalido:
                inf.aviso("revisar", "EXPEDIENTES", codigo, f"Superficie «{sup}» no es un número; no se importa.")
        inf.contadores[f"expedientes: importados ({estado})"] += 1

    # Expedientes de años anteriores que solo aparecen en las facturas
    for codigo, facs in sorted(facturas.items()):
        if not codigo or codigo in vistos or codigo in existentes:
            continue
        f0 = facs[0]
        crear(codigo, f0["concepto"] or codigo, f0["fecha"] or date.today().isoformat(), "encargo",
              f0["cliente"], [f"Creado en la migración a partir de la factura {f0['numero']}: "
                              "el expediente no estaba en la hoja EXPEDIENTES de este año."])
        existentes.add(codigo)
        inf.contadores["expedientes: creados desde facturas (años anteriores)"] += 1
        inf.aviso("info", "FACTURAS", codigo,
                  f"Expediente creado desde la factura {f0['numero']}; fecha de alta = fecha de la factura. Revisa título y datos.")


def importar_cuentas(con, ruta_excel: Path | str) -> Informe:
    """Importa clientes y expedientes de un CUENTAS_CEREN_<año>.xlsx."""
    import openpyxl

    ruta_excel = Path(ruta_excel)
    with warnings.catch_warnings():
        # openpyxl avisa de formatos condicionales y validaciones que no lee; no afectan a los datos.
        warnings.simplefilter("ignore", UserWarning)
        libro = openpyxl.load_workbook(ruta_excel, read_only=True, data_only=True)
        try:
            for hoja in ("CLIENTES", "EXPEDIENTES", "FACTURAS"):
                if hoja not in libro.sheetnames:
                    raise ValueError(f"El Excel no tiene la hoja {hoja}.")
            inf = Informe()
            with transaccion(con):
                ids = _importar_clientes(con, libro["CLIENTES"], inf)
                facturas = _leer_facturas(libro["FACTURAS"])
                _importar_expedientes(con, libro["EXPEDIENTES"], ids, facturas, inf)
            inf.contadores["facturas leídas (se importarán en la fase 5)"] = sum(len(v) for v in facturas.values())
        finally:
            libro.close()
    return inf


def guardar_informe(inf: Informe, destino: Path | str) -> Path:
    """Informe en Excel: resumen y lista de avisos (contiene datos personales)."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    from .excel import anadir_fila

    destino = Path(destino)
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Resumen"
    anadir_fila(hoja, ["Concepto", "Cantidad"])
    for k, v in inf.contadores.items():
        anadir_fila(hoja, [k, v])
    hoja.column_dimensions["A"].width = 60
    avisos = libro.create_sheet("Avisos")
    anadir_fila(avisos, ["Nivel", "Hoja", "Referencia", "Aviso", "Revisado"])
    orden = sorted(inf.avisos, key=lambda a: (a.nivel != "revisar", a.hoja, a.ref))
    for a in orden:
        anadir_fila(avisos, [a.nivel, a.hoja, a.ref, a.mensaje, ""])
    for h in (hoja, avisos):
        for celda in h[1]:
            celda.font = Font(bold=True)
        h.freeze_panes = "A2"
    for col, ancho in zip("ABCDE", (10, 14, 22, 110, 10)):
        avisos.column_dimensions[col].width = ancho
    destino.parent.mkdir(parents=True, exist_ok=True)
    libro.save(destino)
    return destino


def main() -> None:
    import argparse

    from . import entidad

    raiz = Path(__file__).resolve().parents[1]
    p = argparse.ArgumentParser(description="Importa clientes y expedientes desde CUENTAS_CEREN_<año>.xlsx")
    p.add_argument("excel", type=Path)
    p.add_argument("--entidad", default="ceren_prueba")
    p.add_argument("--nombre", default="CEREN Arquitectura C.B. (prueba de migración)")
    args = p.parse_args()

    carpeta = raiz / "datos"
    ruta = entidad.ruta_entidad(carpeta, args.entidad)
    if ruta.exists():
        con = entidad.abrir_entidad(ruta)
    else:
        con, recuperacion = entidad.crear_entidad(carpeta, args.entidad, args.nombre, "comunidad_bienes")
        print(f"Entidad «{args.entidad}» creada. Clave de recuperación: {recuperacion}")
    from .bd import fijar_usuario
    from .usuarios import USUARIO_SISTEMA

    fijar_usuario(con, USUARIO_SISTEMA)     # lo que apunte la migración queda como «sistema»
    inf = importar_cuentas(con, args.excel)
    informe = guardar_informe(inf, raiz / "exportaciones" / f"informe_migracion_{args.entidad}_{datetime.now():%Y-%m-%d_%H%M%S}.xlsx")
    con.close()
    print(inf.resumen())
    print(f"Informe: {informe}")


if __name__ == "__main__":
    main()
