// Provincia y municipio de la ficha (P4): al cambiar la provincia, el desplegable de municipios se rellena con los
// de esa provincia (los del Catastro); en las forales, el municipio se escribe a mano.
(function () {
  const provincia = document.querySelector('select[data-provincia]');
  if (!provincia) return;
  provincia.addEventListener('change', async function () {
    const actual = document.querySelector('[data-municipio]');
    if (!actual) return;
    let lista = [];
    try {
      const r = await fetch(provincia.dataset.url + '?provincia=' + encodeURIComponent(provincia.value),
                            {headers: {'Accept': 'application/json'}});
      lista = await r.json();
    } catch (e) { lista = []; }
    let nuevo;
    if (lista.length) {
      nuevo = document.createElement('select');
      const vacio = document.createElement('option');
      vacio.value = ''; vacio.textContent = '—';
      nuevo.appendChild(vacio);
      lista.forEach(function (m) {
        const o = document.createElement('option');
        o.textContent = m;
        nuevo.appendChild(o);
      });
    } else {
      nuevo = document.createElement('input');
      nuevo.placeholder = provincia.value ? 'escríbelo (provincia foral)' : 'elige antes la provincia';
    }
    nuevo.name = actual.name;
    nuevo.setAttribute('data-municipio', '');
    actual.replaceWith(nuevo);
    const aviso = nuevo.parentElement.querySelector('.aviso.error');
    if (aviso) aviso.remove();
  });
})();
