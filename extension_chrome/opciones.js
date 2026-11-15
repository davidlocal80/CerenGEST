const url = document.getElementById("url"), clave = document.getElementById("clave"), estado = document.getElementById("estado");

chrome.storage.local.get(["url", "clave"]).then(c => { url.value = c.url || "http://127.0.0.1:8765/"; clave.value = c.clave || ""; });

document.getElementById("guardar").addEventListener("click", async () => {
  if (!/^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?\/?$/.test(url.value.trim())) {
    estado.textContent = "La dirección tiene que ser de este equipo (127.0.0.1).";
    return;
  }
  await chrome.storage.local.set({url: url.value.trim(), clave: clave.value.trim()});
  estado.textContent = "Guardado.";
});
