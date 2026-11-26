"""Hace `hoja_de_pruebas.html` y `hoja_corta.html` (para imprimir y marcar) a partir de `pruebas.json`.

Uso, desde la carpeta del proyecto:

    .venv\\Scripts\\python.exe docs\\pruebas\\hacer_hoja.py

`pruebas.json` es lo único que se edita a mano. Tiene la versión, los avisos de «Antes de empezar» y los bloques;
cada bloque, su título, con quién y cuánto se tarda, una nota opcional y sus pruebas (título, pasos y «debe salir»).
Una fase que cierra añade su bloque al final de `bloques` y vuelve a hacer la hoja: los números salen solos.
La hoja corta lleva solo las pruebas con `"corta": true`: las imprescindibles antes de meter datos reales, con el
mismo número que en la larga. Un bloque con pruebas cortas puede llevar `con_corta` (con quién y cuánto, solo ellas).
Una fase marca como corta, como mucho, una o dos de sus pruebas: la hoja corta tiene que seguir cabiendo en una tarde.
En los textos, `**así**` va en negrita y entre acentos graves va el texto literal (rutas, órdenes).
"""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

AQUI = Path(__file__).parent

ESTILO = """
  :root { --tinta:#111; --gris:#555; --linea:#999; --suave:#f2f2f2; }
  * { box-sizing: border-box; }
  body { font: 10.5pt/1.35 "Segoe UI", Arial, sans-serif; color: var(--tinta); background: #fff; margin: 0; }
  main { max-width: 190mm; margin: 0 auto; padding: 10mm 6mm; }
  h1 { font-size: 18pt; margin: 0 0 2mm; }
  h2 { font-size: 13pt; margin: 0 0 1mm; padding-top: 2mm; border-top: 2px solid var(--tinta); }
  code { font-family: Consolas, monospace; font-size: 9.5pt; overflow-wrap: anywhere; }
  .sub { color: var(--gris); margin: 0 0 2mm; }
  .nota { background: var(--suave); border-left: 3px solid var(--tinta); padding: 2mm 3mm; margin: 2mm 0 3mm; }
  .datos { display: grid; grid-template-columns: repeat(3, 1fr); gap: 3mm; margin: 4mm 0; }
  .datos div { border-bottom: 1px solid var(--linea); padding-bottom: 5mm; color: var(--gris); font-size: 9pt; }
  ul.reglas { margin: 2mm 0 4mm 5mm; padding: 0; } ul.reglas li { margin-bottom: 1mm; }
  table.resumen { width: 100%; border-collapse: collapse; margin: 3mm 0 6mm; }
  table.resumen td, table.resumen th { border: 1px solid var(--linea); padding: 1.5mm 2mm; text-align: left; }
  table.resumen th { background: var(--suave); }
  section { margin-top: 6mm; }
  .prueba { display: grid; grid-template-columns: 9mm 1fr 34mm; gap: 2mm 3mm; border: 1px solid var(--linea);
            border-radius: 1mm; padding: 2.5mm; margin-bottom: 2.5mm; break-inside: avoid; page-break-inside: avoid; }
  .num { font-weight: 700; font-size: 10pt; }
  .titulo { font-weight: 700; margin-bottom: 1mm; }
  ol { margin: 0 0 1.5mm 4.5mm; padding: 0; } ol li { margin-bottom: .6mm; }
  .debe { border-top: 1px dotted var(--linea); padding-top: 1mm; }
  .debe b { font-weight: 700; }
  .marca { font-size: 9.5pt; }
  .marca label { display: flex; align-items: center; gap: 2mm; margin-bottom: 1.5mm; }
  .marca input { width: 4.2mm; height: 4.2mm; margin: 0; accent-color: #111; }
  .obs { grid-column: 2 / 4; border-bottom: 1px solid var(--linea); height: 6mm; color: var(--gris); font-size: 8.5pt; }
  footer { margin-top: 6mm; color: var(--gris); font-size: 9pt; border-top: 1px solid var(--linea); padding-top: 2mm; }
  .salto { break-before: page; page-break-before: always; }
  .junto { break-inside: avoid; page-break-inside: avoid; }
  @page { size: A4; margin: 12mm 10mm; }
  @media print { main { padding: 0; max-width: none; } .no-imprimir { display: none; } }
  @media (max-width: 700px) { .prueba { grid-template-columns: 8mm 1fr; } .marca, .obs { grid-column: 2; }
                              .datos { grid-template-columns: 1fr; } }
"""

MARCAS = ('<div class="marca"><label><input type="checkbox"> Bien</label><label><input type="checkbox"> Falla</label>'
          '<label><input type="checkbox"> No he podido</label></div><div class="obs">Notas:</div>')


def t(texto: str) -> str:
    """Escapa el texto y aplica las dos únicas marcas admitidas: `literal` y **negrita**."""
    partes = re.split(r"(`[^`]+`)", texto)
    salida = []
    for parte in partes:
        if len(parte) > 1 and parte.startswith("`") and parte.endswith("`"):
            salida.append(f"<code>{html.escape(parte[1:-1])}</code>")
        else:
            salida.append(re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", html.escape(parte)))
    return "".join(salida)


def hacer(hoja: dict, corta: bool = False) -> str:
    # Cada bloque con su número de la hoja larga, y cada prueba con el suyo, para que en las dos se llamen igual.
    bloques = []
    for n, b in enumerate(hoja["bloques"], 1):
        pruebas = [(m, p) for m, p in enumerate(b["pruebas"], 1) if not corta or p.get("corta")]
        if pruebas:
            bloques.append((n, b, pruebas, (b.get("con_corta") or b["con"]) if corta else b["con"]))
    total = sum(len(pruebas) for _, _, pruebas, _ in bloques)
    s = ['<!doctype html>\n<html lang="es"><head><meta charset="utf-8">',
         '<meta name="viewport" content="width=device-width, initial-scale=1">',
         f"<title>CerenGEST · Hoja de pruebas</title>\n<style>{ESTILO}</style></head><body><main>",
         '<p class="no-imprimir sub">Para imprimir: Ctrl + P. Las casillas también se pueden marcar en pantalla, '
         "pero no se guardan al cerrar.</p>",
         f"<h1>CerenGEST · Hoja de pruebas{' imprescindibles' if corta else ' reales'}</h1>",
         f'<p class="sub">Versión del {t(hoja["version"])} · pruebas con programas y equipos de verdad</p>',
         '<div class="datos"><div>Fecha</div><div>Quién prueba</div><div>Equipo y versión de CerenGEST</div></div>',
         '<div class="nota"><b>Antes de empezar.</b>\n<ul class="reglas">']
    if corta:
        s.append("<li>Son las imprescindibles antes de meter datos reales. Cada una lleva su número de la hoja larga "
                 "(<code>hoja_de_pruebas.html</code>); el resto se hace cuando toque usar esa parte.</li>")
    s += [f"<li>{t(a)}</li>" for a in hoja["antes"]]
    s.append("</ul></div>")
    s.append('<table class="resumen"><tr><th>Bloque</th><th>Con quién y cuánto</th><th>Pruebas</th><th>Bien</th>'
             "<th>Fallan</th></tr>")
    for n, b, pruebas, con in bloques:
        s.append(f'<tr><td>{n}. {t(b["titulo"])}</td><td>{t(con)}</td><td>{len(pruebas)}</td>'
                 "<td></td><td></td></tr>")
    s.append("</table>")
    for i, (n, b, pruebas, con) in enumerate(bloques):
        # El título del bloque va en la misma caja que su primera prueba, para que no se quede solo al pie de página.
        s.append(f'<section class="{"salto" if i and not corta else ""}"><div class="junto"><h2>{n}. '
                 f'{t(b["titulo"])}</h2><p class="sub">{t(con)}</p>')
        if b.get("nota"):
            s.append(f'<div class="nota">{t(b["nota"])}</div>')
        for j, (m, p) in enumerate(pruebas):
            pasos = "".join(f"<li>{t(x)}</li>" for x in p["pasos"])
            s.append(f'<div class="prueba"><div class="num">{n}.{m}</div><div><div class="titulo">{t(p["titulo"])}'
                     f'</div><ol>{pasos}</ol><div class="debe"><b>Debe salir:</b> {t(p["debe"])}</div></div>{MARCAS}'
                     "</div>" + ("</div>" if j == 0 else ""))
        s.append("</section>")
    s.append(f"<footer>{total} pruebas en {len(bloques)} bloques. Lo que falle o no se pueda hacer, con su nota, es lo "
             "que hay que arreglar antes de meter datos reales.</footer></main></body></html>")
    return "\n".join(s) + "\n"


if __name__ == "__main__":
    hoja = json.loads((AQUI / "pruebas.json").read_text(encoding="utf-8"))
    (AQUI / "hoja_de_pruebas.html").write_text(hacer(hoja), encoding="utf-8", newline="\n")
    (AQUI / "hoja_corta.html").write_text(hacer(hoja, corta=True), encoding="utf-8", newline="\n")
    cortas = [p for b in hoja["bloques"] for p in b["pruebas"] if p.get("corta")]
    print(f'{sum(len(b["pruebas"]) for b in hoja["bloques"])} pruebas en {len(hoja["bloques"])} bloques; '
          f'la hoja corta, {len(cortas)}')
