// Habla con CerenGEST (en este equipo) por la extensión: la página de la AEAT no puede
// leer de 127.0.0.1 por sí misma. Solo lectura: lista de proformas y datos de una.

async function config() {
  const c = await chrome.storage.local.get(["url", "clave"]);
  if (!c.url || !c.clave) throw new Error("Configura la extensión: dirección de CerenGEST y clave (Contabilidad → Facturas emitidas).");
  return {url: c.url.replace(/\/+$/, ""), clave: c.clave};
}

async function pedir(ruta) {
  const c = await config();
  let r;
  try {
    r = await fetch(c.url + ruta, {headers: {"X-CerenGEST-Clave": c.clave}});
  } catch (e) {
    throw new Error("No se puede conectar con CerenGEST en " + c.url + ". ¿Está abierto?");
  }
  const datos = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(datos.error || ("CerenGEST respondió " + r.status));
  return datos;
}

chrome.runtime.onMessage.addListener((msg, _remitente, responder) => {
  const ruta = msg.tipo === "lista" ? "/api/aeat/proformas"
             : msg.tipo === "ficha" ? "/api/aeat/proformas/" + encodeURIComponent(msg.id) : null;
  if (!ruta) return false;
  pedir(ruta).then(datos => responder({ok: true, datos}), e => responder({ok: false, error: e.message}));
  return true;   // respuesta asíncrona
});
