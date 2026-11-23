const url = document.getElementById("url"), clave = document.getElementById("clave"), estado = document.getElementById("estado");

chrome.storage.local.get(["url", "clave"]).then(c => { url.value = c.url || "http://127.0.0.1:8765/"; clave.value = c.clave || ""; });

// Al guardar se prueba la conexión: CerenGEST lo ve y lo enseña en «Facturas emitidas → Extensión».
async function probar(direccion, claveEscrita) {
  let r;
  try {
    r = await fetch(direccion.replace(/\/+$/, "") + "/api/aeat/proformas", {headers: {"X-CerenGEST-Clave": claveEscrita}});
  } catch (e) {
    return "Guardado, pero no se puede conectar con CerenGEST en " + direccion + ". ¿Está abierto?";
  }
  const datos = await r.json().catch(() => ({}));
  if (r.status === 401) return "Guardado, pero la clave no es la de CerenGEST: cópiala otra vez.";
  if (!r.ok) return "Guardado, pero CerenGEST respondió " + r.status + ".";
  return "Conecta con " + (datos.entidad || "CerenGEST") + ".";
}

document.getElementById("guardar").addEventListener("click", async () => {
  if (!/^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?\/?$/.test(url.value.trim())) {
    estado.textContent = "La dirección tiene que ser de este equipo (127.0.0.1).";
    return;
  }
  await chrome.storage.local.set({url: url.value.trim(), clave: clave.value.trim()});
  estado.textContent = "Guardado. Probando la conexión…";
  estado.textContent = await probar(url.value.trim(), clave.value.trim());
});
