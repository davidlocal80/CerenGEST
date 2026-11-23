// Que ningún formulario pierda lo escrito si vuelve con un error.
// Al enviar se guarda lo escrito (en la sesión del navegador); si la página vuelve con un aviso de
// error, se repone en el formulario del mismo destino y se marca la casilla que hay que corregir.
(function () {
  const CLAVE = 'cerengest:formulario';
  const hayError = !!document.querySelector('.aviso.error');
  let formEnviado = null;   // el formulario que se envió y ha vuelto con error (para marcar SU casilla, no otra igual)

  // Los formularios de la página que van al mismo destino (puede haber varios: uno por fila de una tabla)
  function conDestino(accion) {
    return [...document.querySelectorAll('form[method=post], form[method=POST]')]
      .filter(f => (f.getAttribute('action') || location.pathname) === accion);
  }

  function guardar(form) {
    const campos = [];
    form.querySelectorAll('input, select, textarea').forEach(function (el) {
      if (!el.name || el.type === 'hidden' || el.type === 'file' || el.type === 'password' || el.name === '_token') return;
      if (el.type === 'checkbox' || el.type === 'radio') campos.push([el.name, el.value, el.checked]);
      else campos.push([el.name, el.value]);
    });
    const accion = form.getAttribute('action') || location.pathname;
    try {
      sessionStorage.setItem(CLAVE, JSON.stringify({accion: accion, indice: Math.max(0, conDestino(accion).indexOf(form)),
                                                    pagina: location.pathname + location.search, campos: campos}));
    } catch (e) { /* sin almacenamiento: no pasa nada */ }
  }

  function reponer() {
    let datos = null;
    try { datos = JSON.parse(sessionStorage.getItem(CLAVE) || 'null'); } catch (e) { datos = null; }
    try { sessionStorage.removeItem(CLAVE); } catch (e) { /* nada */ }
    if (!datos || !hayError) return;
    const iguales = conDestino(datos.accion);
    const form = iguales[datos.indice || 0] || iguales[0];
    if (!form) return;
    formEnviado = form;
    const vistos = {};
    datos.campos.forEach(function ([nombre, valor, marcado]) {
      const todos = [...form.querySelectorAll('[name="' + CSS.escape(nombre) + '"]')];
      if (!todos.length) return;
      const primero = todos[0];
      if (primero.type === 'checkbox' || primero.type === 'radio') {
        const el = todos.find(x => x.value === valor);
        if (el) el.checked = marcado;
      } else {
        const i = vistos[nombre] = (vistos[nombre] || 0);
        vistos[nombre] = i + 1;
        if (todos[i]) todos[i].value = valor;
      }
    });
    // los paneles plegados con algo escrito se abren
    form.querySelectorAll('details').forEach(function (d) {
      if ([...d.querySelectorAll('input:not([type=hidden]), textarea')].some(x => x.value && x.type !== 'checkbox')) d.open = true;
    });
    form.closest('details') && (form.closest('details').open = true);
    form.dispatchEvent(new Event('formulario:repuesto', {bubbles: true}));
  }

  function marcar() {
    document.querySelectorAll('[data-campo-error]').forEach(function (m) {
      const nombre = CSS.escape(m.dataset.campoError);
      // el campo por su nombre o un grupo de campos marcado con data-campo; primero en el formulario que se envió
      // (en «Copias y claves» hay tres casillas «contrasena», una por formulario) y, si no, en toda la página
      const selector = '[name="' + nombre + '"], [data-campo="' + nombre + '"]';
      const el = (formEnviado && formEnviado.querySelector(selector)) || document.querySelector('[name="' + nombre + '"]')
        || document.querySelector('[data-campo="' + nombre + '"]');
      if (!el) return;
      (el.closest('label') || el).classList.add('con-error');
      let d = el.closest('details'); while (d) { d.open = true; d = d.parentElement.closest('details'); }
      (el.matches('input, select, textarea') ? el : el.querySelector('input, select, textarea') || el).focus();
    });
  }

  // Tras una acción, volver a la misma altura de la misma pantalla (P3B): se guarda dónde se estaba al enviar y,
  // si la respuesta es esa misma pantalla, se vuelve allí. Si hay un error, manda la casilla que hay que corregir.
  const POSICION = 'cerengest:posicion';
  function guardarPosicion() {
    try {
      sessionStorage.setItem(POSICION, JSON.stringify({pagina: location.pathname + location.search, y: window.scrollY}));
    } catch (e) { /* nada */ }
  }
  function volverAPosicion() {
    let datos = null;
    try { datos = JSON.parse(sessionStorage.getItem(POSICION) || 'null'); sessionStorage.removeItem(POSICION); }
    catch (e) { datos = null; }
    if (!datos || datos.pagina !== location.pathname + location.search || location.hash) return;
    if (document.querySelector('[data-campo-error]')) return;
    window.scrollTo(0, datos.y);
  }

  document.addEventListener('submit', function (e) {
    const f = e.target;
    if ((f.method || '').toLowerCase() === 'post') { guardar(f); guardarPosicion(); }
  }, true);
  document.addEventListener('click', function (e) {
    const b = e.target.closest ? e.target.closest('.cerrar-aviso') : null;
    if (b) b.closest('.aviso').remove();
  });

  // Sin JavaScript en las plantillas (la política de seguridad lo prohíbe): las acciones se piden con atributos.
  // data-enviar-al-cambiar: el formulario se envía al cambiar la casilla (filtros por año, estado…).
  document.addEventListener('change', function (e) {
    const el = e.target;
    if (el.matches && el.matches('[data-enviar-al-cambiar]') && el.form) {
      if ((el.form.method || '').toLowerCase() === 'post') guardarPosicion();
      el.form.submit();
    }
  });
  // data-confirmar="pregunta": en un formulario o en un botón, pide confirmación antes de seguir.
  document.addEventListener('submit', function (e) {
    const f = e.target;
    if (f.dataset && f.dataset.confirmar && !confirm(f.dataset.confirmar)) e.preventDefault();
  });
  document.addEventListener('click', function (e) {
    const el = e.target.closest ? e.target.closest('[data-confirmar]') : null;
    if (el && el.tagName !== 'FORM' && !confirm(el.dataset.confirmar)) e.preventDefault();
  });
  reponer();
  marcar();
  volverAPosicion();
})();
