// Buscador de clientes y proveedores: sustituye a los desplegables con cientos de nombres.
// Marcado (ver _buscador.html): <span class="buscador" data-url data-tipo data-nuevo>
//   <input type="hidden" name="…"> <input class="buscador-texto"> <ul class="buscador-lista"></ul></span>
// Con data-nuevo, si no se elige a nadie se ofrece «+ Cliente nuevo», que lanza el evento «buscador:nuevo».
(function () {
  function iniciar(caja) {
    const oculto = caja.querySelector('input[type=hidden]');
    const texto = caja.querySelector('.buscador-texto');
    const lista = caja.querySelector('.buscador-lista');
    let resultados = [], activo = -1, espera = null, pedido = 0;

    function cerrar() { lista.hidden = true; activo = -1; }
    function elegir(r) {
      oculto.value = r.id;
      texto.value = r.nombre;
      texto.setCustomValidity('');
      caja.classList.add('elegido');
      cerrar();
      caja.dispatchEvent(new CustomEvent('buscador:elegido', {bubbles: true, detail: r}));
    }
    async function nuevo() {
      if (caja.dataset.alta) {         // alta al momento (proveedores, P3B): queda elegido sin salir de la pantalla
        const datos = new FormData();
        const token = (caja.closest('form') || document).querySelector('input[name=_token]')
          || document.querySelector('input[name=_token]');
        datos.append('_token', token ? token.value : '');
        datos.append('nombre', texto.value.trim());
        datos.append('tipo', caja.dataset.tipo || '');
        try {
          const r = await fetch(caja.dataset.alta, {method: 'POST', body: datos, headers: {'Accept': 'application/json'}});
          const j = await r.json();
          if (r.ok && j.id) { elegir(j); return; }
          texto.setCustomValidity(j.error || 'No se ha podido dar de alta.');
          texto.reportValidity();
        } catch (e) { /* sin conexión con CerenGEST: no se hace nada */ }
        return;
      }
      oculto.value = '';
      caja.classList.remove('elegido');
      cerrar();
      caja.dispatchEvent(new CustomEvent('buscador:nuevo', {bubbles: true, detail: {nombre: texto.value.trim()}}));
    }
    function pintar() {
      lista.innerHTML = '';
      resultados.forEach((r, i) => {
        const li = document.createElement('li');
        li.className = i === activo ? 'activo' : '';
        li.innerHTML = '<span></span> <small class="sub"></small>';
        li.firstChild.textContent = r.nombre;
        li.lastChild.textContent = [r.nif, r.municipio].filter(Boolean).join(' · ');
        li.addEventListener('mousedown', e => { e.preventDefault(); elegir(r); });
        lista.appendChild(li);
      });
      if (caja.dataset.nuevo && texto.value.trim()) {
        const li = document.createElement('li');
        li.className = 'nuevo' + (activo === resultados.length ? ' activo' : '');
        const quien = caja.dataset.tipo === 'proveedores' ? 'proveedor' : 'cliente';
        li.textContent = (caja.dataset.alta ? '+ Dar de alta el ' + quien + ' «' : '+ Cliente nuevo: «') + texto.value.trim() + '»';
        li.addEventListener('mousedown', e => { e.preventDefault(); nuevo(); });
        lista.appendChild(li);
      } else if (!resultados.length) {
        const li = document.createElement('li');
        li.className = 'sub';
        li.textContent = 'Nadie con ese nombre.';
        lista.appendChild(li);
      }
      lista.hidden = false;
    }
    async function consultar() {
      const q = texto.value.trim();
      if (!q) { resultados = []; cerrar(); return; }
      const n = ++pedido;
      const url = caja.dataset.url + '?q=' + encodeURIComponent(q) + '&tipo=' + encodeURIComponent(caja.dataset.tipo || '');
      try {
        const r = await fetch(url, {headers: {'Accept': 'application/json'}});
        if (n !== pedido) return;
        resultados = await r.json();
      } catch (e) { resultados = []; }
      activo = (resultados.length || caja.dataset.nuevo) ? 0 : -1;
      pintar();
    }
    texto.addEventListener('input', () => {
      oculto.value = '';
      caja.classList.remove('elegido');
      clearTimeout(espera);
      espera = setTimeout(consultar, 150);
    });
    texto.addEventListener('keydown', e => {
      const total = resultados.length + (caja.dataset.nuevo && texto.value.trim() ? 1 : 0);
      if (lista.hidden || !total) return;
      if (e.key === 'ArrowDown') { activo = (activo + 1) % total; pintar(); e.preventDefault(); }
      else if (e.key === 'ArrowUp') { activo = (activo - 1 + total) % total; pintar(); e.preventDefault(); }
      else if (e.key === 'Enter') {
        e.preventDefault();
        if (activo >= 0 && activo < resultados.length) elegir(resultados[activo]);
        else if (activo === resultados.length) nuevo();
      } else if (e.key === 'Escape') cerrar();
    });
    texto.addEventListener('blur', () => setTimeout(cerrar, 100));
    texto.addEventListener('focus', () => { if (texto.value.trim() && !oculto.value) consultar(); });
    // Obligatorio: hay que elegir a alguien de la lista (o pedir uno nuevo, si se permite)
    const form = caja.closest('form');
    if (form && caja.dataset.requerido) {
      form.addEventListener('submit', e => {
        const esNuevo = form.querySelector('[name=cliente_nuevo]');
        if (!oculto.value && !(esNuevo && esNuevo.value === '1')) {
          texto.setCustomValidity('Elige a alguien de la lista.');
          texto.reportValidity();
          e.preventDefault();
        }
      });
    }
  }
  function todos(raiz) { raiz.querySelectorAll('.buscador').forEach(iniciar); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => todos(document));
  else todos(document);
})();
