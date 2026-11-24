"""Migración del Excel personal de una persona física (hojas MENSUAL, ANUAL y GRUPOS de CUENTAS_<nombre>_<año>).

Cada fila de MENSUAL (un movimiento: importe, grupo, tipo, IVA, AEAT, retención y cuenta) se convierte en la
operación de CerenGEST que le corresponde, en la entidad de la persona:

- grupo EMPRESA → gasto de su actividad, con o sin factura según lleve IVA, deducible o no según la columna AEAT;
- grupo INGRESOS → factura emitida y su cobro (tipo FACTURAS) o ingreso personal (lo demás);
- grupos FIJOS, A_COMPARTIR, VARIABLES y OCASIONALES → gasto personal, en una categoría con el nombre del Excel;
- grupo TRASVASE → traspaso entre cuentas propias (no es ingreso ni gasto).

Cada cuenta de la columna CAJA es un banco de la entidad (el efectivo, la caja). Lo que no lleva cuenta va a un banco
«Sin cuenta (Excel)» y se anota como duda. Lo que no encaja se importa con la propuesta más razonable y se anota como
duda, con su motivo, para decidirlo: el informe lleva la columna «Decisión» y las decisiones se escriben en
`<excel>.decisiones.json` ({"fila": "tratamiento"}), como en la migración de la comunidad.

Al final se compara con el propio Excel: los totales del año de la hoja ANUAL (ingresos y gastos por grupos) y lo que
entra y sale de cada cuenta (la fila de cada mes de MENSUAL).

Solo lee el Excel. Uso:
    python -m cerengest.migracion_personal datos_prueba/CUENTAS_<nombre>_<año>.xlsm --entidad <id>
"""

from __future__ import annotations

import json
import re
import unicodedata
import warnings
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from . import economia
from . import operaciones as op
from .bd import id_fijo, transaccion
from .terceros import DatoInvalido

D = Decimal
MESES = ("ENERO", "FEBRERO", "MARZO", "ABRIL", "MAYO", "JUNIO", "JULIO", "AGOSTO", "SEPTIEMBRE", "OCTUBRE",
         "NOVIEMBRE", "DICIEMBRE")
# Columnas de MENSUAL (0 = A)
C_FECHA, C_CONCEPTO, C_IMPORTE, C_GRUPO, C_TIPO, C_IVA, C_AEAT, C_RET, C_CAJA = 1, 2, 3, 4, 5, 6, 8, 9, 10
C_PRIMERA_CUENTA = 14        # columna O: ENTRADA de la primera cuenta; después, SALIDA y la siguiente cuenta
GRUPOS_PERSONALES = {"FIJOS": "fijo", "A_COMPARTIR": "compartido", "VARIABLES": "variable", "OCASIONALES": "ocasional"}
# Filas de totales del año en la hoja ANUAL (columna B) → grupo de MENSUAL
RESUMEN_ANUAL = {"GASTOS FIJOS": "FIJOS", "A COMPARTIR": "A_COMPARTIR", "GASTOS VARIABLES": "VARIABLES",
                 "EMPRESA": "EMPRESA", "OCASIONALES": "OCASIONALES", "INGRESOS": "INGRESOS"}
C_TOTAL_ANUAL = 16           # columna Q de ANUAL
# Tipo de la fila (grupo EMPRESA), sin tildes y en mayúsculas → tipo de gasto de CerenGEST
GASTOS_EMPRESA = {"SUMINISTROS": "628", "COLEGIACION": "6294", "HNA SPP": "6421", "HNA SALUD": "625", "SEGUROS": "625",
                  "REPARACIONES": "622", "PROF_INDEPEND.": "623", "CONSUMOS_EXPL.": "600", "ARRENDAMIENTOS": "621",
                  "GAST_FINANCIEROS": "626", "OTROS": "629", "IMPUESTOS": "631", "EMPLEADOS": "640"}
SIN_CUENTA = "Sin cuenta (Excel)"
CLIENTE_DEL_EXCEL = "Clientes del Excel (sin identificar)"

CATEGORIAS = {
    "sin_cuenta": "Sin cuenta: la columna CAJA está vacía",
    "sin_clasificar": "Grupo o tipo que CerenGEST no reconoce",
    "factura": "Facturas emitidas",
    "revisar": "A revisar",
    "no_importado": "No importado",
}
TRATAMIENTOS = {
    "no_importar": "No se importa.",
    "personal": "No es de la actividad: se importa como gasto personal.",
    "no_deducible": "Es de la actividad, pero no deducible en el IRPF.",
}


@dataclass
class Duda:
    fila: int
    fecha: str
    concepto: str
    importe: int
    categoria: str
    motivo: str
    hecho: str


@dataclass
class Resultado:
    contadores: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    dudas: list[Duda] = field(default_factory=list)
    notas: list[str] = field(default_factory=list)
    comparacion: list[tuple[str, int | None, int]] = field(default_factory=list)   # (qué, Excel, CerenGEST)

    def diferencias(self) -> list[tuple[str, int, int]]:
        return [(q, e, n) for q, e, n in self.comparacion if e is not None and e != n]


def _cent(v) -> int:
    if v is None or isinstance(v, str):
        return 0
    return int((D(str(v)) * 100).quantize(D(1), rounding=ROUND_HALF_UP))


def _txt(v) -> str:
    return "" if v is None else str(v).strip()


def _clave(v) -> str:
    """Texto del Excel para comparar: sin tildes, en mayúsculas y sin espacios de sobra."""
    t = unicodedata.normalize("NFKD", _txt(v)).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", t).upper()


def _eur(cent: int) -> str:
    return op._eur(cent)


def _pct(v) -> str:
    """0,21 del Excel → «21»; vacío → «0»."""
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return "0"
    valor = D(str(v)) * (100 if abs(v) <= 1 else 1)
    return format(valor.normalize(), "f")


@dataclass
class Fila:
    n: int
    mes: int
    celdas: tuple

    def v(self, columna: int):
        return self.celdas[columna] if columna < len(self.celdas) else None

    @property
    def importe(self) -> int:
        return _cent(self.v(C_IMPORTE))

    @property
    def concepto(self) -> str:
        return _txt(self.v(C_CONCEPTO))

    @property
    def grupo(self) -> str:
        return _clave(self.v(C_GRUPO))

    @property
    def tipo(self) -> str:
        return _clave(self.v(C_TIPO))

    @property
    def caja(self) -> str:
        return _clave(self.v(C_CAJA))

    def fecha(self, anio: int) -> str:
        """La fecha de la fila. Manda el bloque del mes en el que está (así lo cuenta el Excel): si la fecha
        escrita es de otro mes o de otro año, se conserva el día y se lleva al mes de su bloque."""
        valor = self.v(C_FECHA)
        if isinstance(valor, (datetime, date)):
            if (valor.year, valor.month) == (anio, self.mes):
                return valor.strftime("%Y-%m-%d")
            import calendar

            return f"{anio}-{self.mes:02d}-{min(valor.day, calendar.monthrange(anio, self.mes)[1]):02d}"
        return f"{anio}-{self.mes:02d}-01"

    def fecha_de_otro_mes(self, anio: int) -> bool:
        valor = self.v(C_FECHA)
        return isinstance(valor, (datetime, date)) and (valor.year, valor.month) != (anio, self.mes)


def leer_decisiones(ruta_excel: Path | str) -> dict[int, str]:
    ruta = Path(ruta_excel).with_suffix(".decisiones.json")
    if not ruta.exists():
        return {}
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    desconocidos = {v for v in datos.values() if v not in TRATAMIENTOS}
    if desconocidos:
        raise ValueError(f"Tratamientos desconocidos en {ruta.name}: {', '.join(sorted(desconocidos))}.")
    return {int(k): v for k, v in datos.items()}


class _Importador:
    def __init__(self, con, anio: int, cuentas: list[str]):
        self.con, self.anio = con, anio
        self.r = Resultado()
        self.bancos: dict[str, str] = {}          # nombre de la cuenta en el Excel → código de la bolsa
        self.movido: dict[str, int] = defaultdict(int)      # grupo del Excel → importe importado
        self.categorias = {_clave(c["nombre"]): c["id"] for c in economia.categorias(con, todas=True)}
        self._cliente = None
        for nombre in cuentas:
            self._banco(nombre)

    # --- Piezas ---
    def _banco(self, nombre_excel: str) -> str:
        clave = _clave(nombre_excel) or _clave(SIN_CUENTA)
        if clave not in self.bancos:
            if clave == "EFECTIVO":
                self.bancos[clave] = "caja"
            else:
                nombre = SIN_CUENTA if clave == _clave(SIN_CUENTA) else _txt(nombre_excel).title()
                codigo = op._codigo_bolsa(nombre, "banco_")
                if not self.con.execute("SELECT 1 FROM bolsas WHERE codigo = ?", (codigo,)).fetchone():
                    op.nuevo_banco(self.con, nombre)
                self.bancos[clave] = codigo
        return self.bancos[clave]

    def _categoria(self, nombre_excel: str, clase: str) -> str:
        clave = _clave(nombre_excel)
        if clave not in self.categorias:
            nombre = _txt(nombre_excel).replace("_", " ").capitalize() or "Sin tipo"
            existente = self.con.execute("SELECT id FROM categorias_personales WHERE lower(nombre) = lower(?)",
                                         (nombre,)).fetchone()
            self.categorias[clave] = existente[0] if existente else economia.crear_categoria(self.con, nombre, clase)
        return self.categorias[clave]

    def duda(self, f: Fila, categoria: str, motivo: str, hecho: str) -> None:
        self.r.dudas.append(Duda(f.n, f.fecha(self.anio), f.concepto, f.importe, categoria, motivo, hecho))
        self.r.contadores["dudas"] += 1

    def _apuntar(self, f: Fila, tipo: str, datos: dict, grupo: str | None = None) -> str:
        """Apunta y deja en la operación de qué fila y de qué grupo del Excel viene (para comparar después)."""
        datos = {**datos, "excel_fila": f.n, "excel_grupo": grupo or f.grupo, "excel_importe_cent": f.importe}
        id_op = op.apuntar(self.con, tipo, datos)
        self.r.contadores[op.TIPOS[tipo]["nombre"]] += 1
        return id_op

    def _cuenta_de(self, f: Fila) -> str:
        if not f.caja:
            self.duda(f, "sin_cuenta", "La fila no dice de qué cuenta sale o en cuál entra.",
                      f"Apuntado en «{SIN_CUENTA}»: muévelo a su cuenta con un traspaso o corrige el Excel.")
        return self._banco(f.caja)

    # --- Una fila ---
    def fila(self, f: Fila, decision: str | None) -> None:
        self.r.contadores["filas del Excel"] += 1
        if f.fecha_de_otro_mes(self.anio):
            self.duda(f, "revisar", "La fecha escrita no es del mes (o del año) del bloque en el que está la fila.",
                      "Apuntado en el mes de su bloque, que es donde lo cuenta el Excel, con el mismo día.")
        if decision == "no_importar":
            self.duda(f, "no_importado", "Decidido: no se importa.", "No se ha importado.")
            return
        if f.importe <= 0:
            self.duda(f, "no_importado", "El importe no es positivo (¿una devolución o una corrección?).",
                      "No se ha importado: apúntalo a mano.")
            return
        grupo = "PERSONAL" if decision == "personal" else f.grupo
        try:
            if grupo == "EMPRESA":
                self.gasto_actividad(f, no_deducible=decision == "no_deducible")
            elif grupo == "INGRESOS":
                self.ingreso(f)
            elif grupo == "TRASVASE":
                self.trasvase(f)
            elif grupo in GRUPOS_PERSONALES:
                self.gasto_personal(f, GRUPOS_PERSONALES[grupo])
            elif grupo == "PERSONAL":
                self.gasto_personal(f, "ocasional")
            else:
                self.duda(f, "sin_clasificar", f"Grupo «{_txt(f.v(C_GRUPO))}» desconocido.",
                          "No se ha importado.")
                return
        except DatoInvalido as exc:
            self.duda(f, "no_importado", f"CerenGEST no lo admite: {exc}", "No se ha importado.")
            return
        self.movido[f.grupo] += f.importe

    def gasto_actividad(self, f: Fila, *, no_deducible: bool = False) -> None:
        tipo_gasto = GASTOS_EMPRESA.get(f.tipo)
        if tipo_gasto is None:
            if f.tipo == "AMORTIZACIONES":
                raise DatoInvalido("las amortizaciones no se apuntan una a una: da de alta el bien en «Bienes y "
                                   "amortizaciones»")
            self.duda(f, "sin_clasificar", f"Tipo de gasto «{_txt(f.v(C_TIPO))}» que CerenGEST no tiene.",
                      "Apuntado como «Software, cuotas y otros servicios» (629).")
            tipo_gasto = "629"
        aeat = _clave(f.v(C_AEAT))
        datos = {"fecha": f.fecha(self.anio), "concepto": f.concepto or _txt(f.v(C_TIPO)), "tipo_gasto": tipo_gasto,
                 "grupo": "comunes", "banco": self._cuenta_de(f), "total": _eur(f.importe)}
        if no_deducible or aeat == "NO":
            datos["no_deducible"] = "1"
        elif aeat != "SI":
            self.duda(f, "revisar", "La columna AEAT no dice si es deducible.", "Apuntado como deducible.")
        if isinstance(f.v(C_IVA), (int, float)) and f.v(C_IVA):
            self._apuntar(f, "gasto_factura", {**datos, "iva_pct": _pct(f.v(C_IVA)), "ret_pct": _pct(f.v(C_RET)),
                                               "justificante": "factura"})
        else:
            self._apuntar(f, "gasto_sin_factura", datos)

    def ingreso(self, f: Fila) -> None:
        if f.tipo != "FACTURAS":
            categoria = (id_fijo("categoria_personal", "de_la_comunidad") if f.tipo == "SUELD_CEREN"
                         else self._categoria(_txt(f.v(C_TIPO)) or "Otros ingresos", "ingreso"))
            self._apuntar(f, "ingreso_personal", {"fecha": f.fecha(self.anio), "concepto": f.concepto,
                                                  "categoria": categoria, "importe": _eur(f.importe),
                                                  "banco": self._cuenta_de(f)})
            return
        if self._cliente is None:
            from . import terceros as ter

            fila = self.con.execute("SELECT id FROM terceros WHERE nombre = ?", (CLIENTE_DEL_EXCEL,)).fetchone()
            self._cliente = fila[0] if fila else ter.crear_tercero(self.con, nombre=CLIENTE_DEL_EXCEL, es_cliente=1)
        iva, ret = _pct(f.v(C_IVA)), _pct(f.v(C_RET))
        base, _, _ = op.desglose_desde_total(f.importe, D(iva) / 100, D(ret) / 100)
        numero = f"X{self.anio % 100:02d}_{f.n:04d}"
        id_f = self._apuntar(f, "factura_emitida", {
            "fecha": f.fecha(self.anio), "numero": numero, "concepto": f.concepto, "tercero": self._cliente,
            "base": _eur(base), "iva_pct": iva, "ret_pct": ret})
        self.duda(f, "factura", "El Excel no trae el número de la factura ni el cliente.",
                  f"Apuntada como {numero}, a nombre de «{CLIENTE_DEL_EXCEL}»: complétala con sus datos.")
        if f.caja:
            op.apuntar(self.con, "cobro", {"fecha": f.fecha(self.anio), "factura": id_f, "banco": self._banco(f.caja)})
            self.r.contadores["Cobro de una factura"] += 1
        else:
            self.duda(f, "sin_cuenta", "La factura no dice en qué cuenta se cobró.", "Queda pendiente de cobro.")

    def gasto_personal(self, f: Fila, clase: str) -> None:
        self._apuntar(f, "gasto_personal", {
            "fecha": f.fecha(self.anio), "concepto": f.concepto, "importe": _eur(f.importe),
            "categoria": self._categoria(_txt(f.v(C_TIPO)) or _txt(f.v(C_GRUPO)), clase),
            "banco": self._cuenta_de(f), "mi_parte_pct": "100"})

    def trasvase(self, f: Fila) -> None:
        destino = _txt(f.v(C_TIPO))
        if not _clave(destino).startswith("A ") or not f.caja:
            raise DatoInvalido("un trasvase necesita la cuenta de la que sale (CAJA) y a cuál va (tipo «A …»)")
        self._apuntar(f, "traspaso", {"fecha": f.fecha(self.anio), "concepto": f.concepto,
                                      "origen": self._banco(f.caja), "destino": self._banco(destino[2:]),
                                      "importe": _eur(f.importe)})


def _leer(ruta_excel: Path) -> tuple[list[Fila], list[str], dict[str, int], dict[str, tuple[int, int]]]:
    """(filas con importe, cuentas, totales del año de ANUAL por grupo, entradas y salidas del año por cuenta)."""
    import openpyxl

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        libro = openpyxl.load_workbook(ruta_excel, read_only=True, data_only=True)
        try:
            mensual = list(libro["MENSUAL"].iter_rows(values_only=True))
            anual = list(libro["ANUAL"].iter_rows(values_only=True)) if "ANUAL" in libro.sheetnames else []
        finally:
            libro.close()
    # Cabecera (fila 3): el nombre de cada cuenta, sobre su columna de ENTRADA; la de SALIDA es la siguiente
    cuentas = {}
    if len(mensual) >= 3:
        for col in range(C_PRIMERA_CUENTA, len(mensual[2]), 2):
            if _txt(mensual[2][col]):
                cuentas[col] = _txt(mensual[2][col])
    entra_y_sale = {_clave(nombre): [0, 0] for nombre in cuentas.values()}
    filas, mes = [], 0
    for n, celdas in enumerate(mensual, 1):
        etiqueta = _clave(celdas[C_FECHA] if len(celdas) > C_FECHA else None)
        if etiqueta in MESES:
            mes = MESES.index(etiqueta) + 1
            # la fila de cada mes lleva lo que entra y sale de cada cuenta en ese mes (la suma del año de la fila 1
            # del Excel no cubre todas las cuentas)
            for col, nombre in cuentas.items():
                entra_y_sale[_clave(nombre)][0] += _cent(celdas[col] if col < len(celdas) else None)
                entra_y_sale[_clave(nombre)][1] += _cent(celdas[col + 1] if col + 1 < len(celdas) else None)
            continue
        if mes and len(celdas) > C_IMPORTE and isinstance(celdas[C_IMPORTE], (int, float)) \
                and not isinstance(celdas[C_IMPORTE], bool) and (_txt(celdas[C_GRUPO]) or _txt(celdas[C_TIPO])):
            filas.append(Fila(n, mes, celdas))
    resumen: dict[str, int] = {}
    for celdas in anual:
        etiqueta = _clave(celdas[1] if len(celdas) > 1 else None)
        if etiqueta in RESUMEN_ANUAL and RESUMEN_ANUAL[etiqueta] not in resumen and len(celdas) > C_TOTAL_ANUAL:
            resumen[RESUMEN_ANUAL[etiqueta]] = _cent(celdas[C_TOTAL_ANUAL])
    return filas, list(cuentas.values()), resumen, {k: (e, s) for k, (e, s) in entra_y_sale.items()}


def _comparar(imp: _Importador, resumen: dict[str, int], movimientos: dict[str, tuple[int, int]]) -> None:
    """Los totales del año de la hoja ANUAL y lo que entra y sale de cada cuenta, frente a lo importado."""
    nombres = {"INGRESOS": "Ingresos del año", "FIJOS": "Gastos fijos", "A_COMPARTIR": "Gastos a compartir",
               "VARIABLES": "Gastos variables", "EMPRESA": "Gastos de la actividad (EMPRESA)",
               "OCASIONALES": "Gastos ocasionales"}
    for grupo, nombre in nombres.items():
        importado = imp.con.execute(
            "SELECT COALESCE(SUM(json_extract(datos, '$.excel_importe_cent')), 0) FROM operaciones"
            " WHERE estado = 'activa' AND json_extract(datos, '$.excel_grupo') = ? AND substr(fecha, 1, 4) = ?",
            (grupo, str(imp.anio))).fetchone()[0]
        imp.r.comparacion.append((f"{nombre} (hoja ANUAL)", resumen.get(grupo), importado))
    desde, hasta = f"{imp.anio}-01-01", f"{imp.anio}-12-31"
    for clave, (entra, sale) in movimientos.items():
        bolsa = op._bolsa(imp.con, imp.bancos[clave])
        saldo = op._movimiento(imp.con, [op._cuenta_de(bolsa)], desde, hasta)
        imp.r.comparacion.append((f"{bolsa['nombre']}: lo que entra menos lo que sale en el año", entra - sale, saldo))


def importar(con, ruta_excel: Path | str, anio: int | None = None,
             decisiones: dict[int, str] | None = None) -> Resultado:
    """Importa la hoja MENSUAL en la entidad de la persona (que tiene que llevar su economía personal)."""
    from . import persona

    if not persona.con_economia(con):
        raise DatoInvalido("El Excel personal se importa en la entidad de una persona física que lleve su economía "
                           "personal.")
    ruta_excel = Path(ruta_excel)
    anio = anio or int(re.search(r"(20\d\d)", ruta_excel.name)[1])
    decisiones = decisiones if decisiones is not None else leer_decisiones(ruta_excel)
    if con.execute("SELECT 1 FROM operaciones WHERE estado = 'activa' AND substr(fecha, 1, 4) = ?"
                   " AND json_extract(datos, '$.excel_fila') IS NOT NULL LIMIT 1", (str(anio),)).fetchone():
        raise DatoInvalido(f"Esta entidad ya tiene importado un Excel de {anio}: repetirlo duplicaría los apuntes.")
    filas, cuentas, resumen, movimientos = _leer(ruta_excel)
    with transaccion(con):
        imp = _Importador(con, anio, cuentas)
        for f in sorted(filas, key=lambda f: (f.grupo == "TRASVASE", f.mes, f.n)):
            imp.fila(f, decisiones.get(f.n))
    _comparar(imp, resumen, movimientos)
    imp.r.notas = [
        "Fechas: el Excel solo dice el mes de la mayoría de las filas. Las que no traen fecha se apuntan el día 1 de "
        "su mes; para los trimestres del IVA y del 130 da igual. Una fecha escrita que no es del mes de su bloque "
        "se lleva a ese mes (queda en las dudas).",
        "Gastos de la actividad (grupo EMPRESA): con IVA en su columna, gasto con factura (se deduce el IVA); sin él, "
        "gasto sin factura. La columna AEAT dice si es deducible en el IRPF.",
        "Seguro de salud: se apunta en «Seguros». Su deducción tiene un límite anual por persona que CerenGEST no "
        "aplica: revísalo en el resumen para la renta.",
        "Sistema de previsión profesional (mutualidad): se apunta como «Mutualidad o cuota de autónomos». Su límite "
        "deducible de cada año está pendiente de confirmar con la asesoría.",
        "Facturas emitidas: el Excel no trae su número ni su cliente. Se apuntan con un número provisional (X…) y "
        f"a nombre de «{CLIENTE_DEL_EXCEL}», para completarlas.",
        "Gastos personales: cada tipo del Excel es una categoría con su nombre, en la clase de su grupo (fijos, "
        "compartidos, variables u ocasionales). Los «a compartir» se importan enteros como gasto tuyo.",
        "Ingresos que no son facturas: ingreso personal en una categoría con el nombre del Excel, sin efecto en la "
        "renta de partida. Revisa en «Categorías» cuáles van a la renta (dividendos, ventas, donaciones…).",
        "Trasvases entre cuentas propias: traspaso; no son ingreso ni gasto.",
        "La parte de la comunidad de bienes que el Excel lleva tecleada en la hoja AEAT no se importa: llega con la "
        "imputación que publica la comunidad.",
    ]
    return imp.r


def guardar_informe(r: Resultado, destino: Path | str) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    from .excel import anadir_fila

    destino = Path(destino)
    libro = Workbook()
    h = libro.active
    h.title = "Comparación"
    anadir_fila(h, ["Qué", "Excel (€)", "CerenGEST (€)", "Diferencia (€)"])
    for que, excel, nuestro in r.comparacion:
        anadir_fila(h, [que, None if excel is None else excel / 100, nuestro / 100,
                        None if excel is None else (nuestro - excel) / 100])
    h.column_dimensions["A"].width = 70
    d = libro.create_sheet("Dudas")
    anadir_fila(d, ["Categoría", "Fila Excel", "Fecha", "Concepto", "Importe (€)", "Por qué", "Qué he hecho", "Decisión"])
    for x in sorted(r.dudas, key=lambda x: (list(CATEGORIAS).index(x.categoria), x.fecha or "", x.fila)):
        anadir_fila(d, [CATEGORIAS[x.categoria], x.fila, x.fecha, x.concepto, x.importe / 100, x.motivo, x.hecho, ""])
    for col, ancho in zip("ABCDEFGH", (40, 10, 11, 45, 12, 70, 60, 30)):
        d.column_dimensions[col].width = ancho
    t = libro.create_sheet("Decisiones posibles")
    anadir_fila(t, ["Escribe en el archivo de decisiones", "Qué hace"])
    for clave, texto in TRATAMIENTOS.items():
        anadir_fila(t, [clave, texto])
    t.column_dimensions["A"].width = 40
    t.column_dimensions["B"].width = 80
    n = libro.create_sheet("Criterios")
    anadir_fila(n, ["Criterio aplicado"])
    for nota in r.notas:
        anadir_fila(n, [nota])
    n.column_dimensions["A"].width = 140
    s = libro.create_sheet("Resumen")
    anadir_fila(s, ["Concepto", "Cantidad"])
    for k, v in r.contadores.items():
        anadir_fila(s, [k, v])
    s.column_dimensions["A"].width = 60
    for hoja in libro.worksheets:
        for celda in hoja[1]:
            celda.font = Font(bold=True)
        hoja.freeze_panes = "A2"
    destino.parent.mkdir(parents=True, exist_ok=True)
    libro.save(destino)
    return destino


def main() -> None:
    import argparse

    from . import entidad, equipo
    from .bd import fijar_usuario
    from .usuarios import USUARIO_SISTEMA

    p = argparse.ArgumentParser(description="Importa el Excel personal en la entidad de una persona física.")
    p.add_argument("excel", type=Path)
    p.add_argument("--entidad", required=True, help="identificador de la entidad de la persona (ya creada)")
    p.add_argument("--informe", type=Path, default=None)
    args = p.parse_args()
    rutas = equipo.leer()
    ruta = entidad.ruta_entidad(rutas["datos"], args.entidad)
    if not ruta.exists():
        raise SystemExit(f"No existe la entidad «{args.entidad}» en {rutas['datos']}: créala antes en «Entidades», "
                         "como persona física.")
    con = entidad.abrir_entidad(ruta)
    try:
        fijar_usuario(con, USUARIO_SISTEMA)       # lo que apunte la migración queda como «sistema»
        r = importar(con, args.excel)
        informe = guardar_informe(r, args.informe or args.excel.with_name(args.excel.stem + "_migracion.xlsx"))
    finally:
        con.close()
    for k, v in r.contadores.items():
        print(f"{k}: {v}")
    print(f"Diferencias con el Excel: {len(r.diferencias())}. Informe: {informe}")


if __name__ == "__main__":
    main()
