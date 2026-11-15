// Botón «Rellenar desde CerenGEST» en la pantalla de nueva factura de la AEAT.

(function () {
  if (document.getElementById("cerengest-boton")) return;

  const pedir = msg => new Promise(r => chrome.runtime.sendMessage(msg, r));
  const esc = t => String(t ?? "").replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));

  const boton = document.createElement("button");
  boton.id = "cerengest-boton";
  boton.type = "button";
  boton.textContent = "Rellenar desde CerenGEST";
  document.body.appendChild(boton);

  const panel = document.createElement("div");
  panel.id = "cerengest-panel";
  panel.hidden = true;
  document.body.appendChild(panel);

  function mostrar(html) { panel.innerHTML = '<button type="button" class="cerrar" title="Cerrar">×</button>' + html; panel.hidden = false; }
  panel.addEventListener("click", e => { if (e.target.classList.contains("cerrar")) panel.hidden = true; });

  boton.addEventListener("click", async () => {
    mostrar("<p>Buscando proformas en CerenGEST…</p>");
    const r = await pedir({tipo: "lista"});
    if (!r || !r.ok) return mostrar(`<p class="error">${esc(r ? r.error : "Sin respuesta de la extensión.")}</p>`);
    const ps = r.datos.proformas;
    if (!ps.length) return mostrar("<p>No hay proformas pendientes de facturar en CerenGEST.</p>");
    mostrar(`<h3>${esc(r.datos.entidad)}: proformas pendientes</h3><ul>` + ps.map(p =>
      `<li><button type="button" data-id="${esc(p.id)}">${esc(p.numero)}</button> ${esc(p.expediente)} · ${esc(p.cliente)}
       · ${esc(p.total)} €${p.cobrado !== "0,00" ? ` <strong>(cobrado ${esc(p.cobrado)} €)</strong>` : ""}<br>
       <small>${esc(p.concepto)}</small></li>`).join("") + "</ul><p class=\"nota\">Rellena el formulario; no emite nada.</p>");
  });

  panel.addEventListener("click", async e => {
    const id = e.target.dataset && e.target.dataset.id;
    if (!id) return;
    mostrar("<p>Leyendo la proforma…</p>");
    const r = await pedir({tipo: "ficha", id});
    if (!r || !r.ok) return mostrar(`<p class="error">${esc(r ? r.error : "Sin respuesta.")}</p>`);
    const f = r.datos;
    mostrar(`<p>Rellenando con la proforma ${esc(f.proforma.numero)} (${esc(f.proforma.expediente)})…</p>`);
    let res;
    try {
      res = await window.CerenGEST_rellenar(f);
    } catch (err) {
      return mostrar(`<p class="error">No se ha podido terminar: ${esc(err.message)}. Revisa el formulario antes de seguir.</p>`);
    }
    if (!res.ok) return mostrar(`<p class="error">${esc(res.error)}</p>`);
    mostrar(`<h3>Rellenado con ${esc(f.proforma.numero)}</h3><ul>${res.hechos.map(h => `<li>${esc(h)}</li>`).join("")}</ul>` +
      (res.avisos.length ? `<div class="avisos"><strong>Revisa:</strong><ul>${res.avisos.map(a => `<li>${esc(a)}</li>`).join("")}</ul></div>` : "") +
      `<p><strong>Total: ${esc(res.total)} €.</strong> Revisa todo y pulsa tú «Validar/Generar Factura».
       Después, en CerenGEST, apunta la factura desde la proforma.</p>`);
  });
})();
