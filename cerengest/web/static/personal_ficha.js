// Ficha de personal: al elegir el convenio y el nivel (o cambiar las horas) se rehace lo que propone el convenio:
// la línea con el salario del año, el salario en gris dentro de la casilla del pactado, la categoría y el grupo de
// cotización. Lo que la persona haya cambiado a mano no se pisa. Sin este archivo, el servidor hace lo mismo al guardar.
(function () {
  const nivel = document.querySelector('[data-convenio-nivel]');
  if (!nivel) return;
  const linea = document.querySelector('[data-linea-convenio]');
  const categoria = document.querySelector('select[data-categoria]');
  const otra = document.querySelector('[data-categoria-otra]');
  const grupo = document.querySelector('select[data-grupo-cotizacion]');
  const horas = document.querySelector('[data-horas-semana]');
  const pactado = document.querySelector('[data-salario-pactado]');
  const complemento = document.querySelector('[data-complemento]');
  const mejora = document.querySelector('[data-mejora]');
  const OTRA = '_otra';

  // Céntimos (entero) → «1.234,56 €»
  function euros(cent) {
    const signo = cent < 0 ? '-' : '';
    cent = Math.abs(cent);
    const entero = String(Math.floor(cent / 100)).replace(/\B(?=(\d{3})+(?!\d))/g, '.');
    return signo + entero + ',' + String(cent % 100).padStart(2, '0') + ' €';
  }

  // Lo escrito («30.000», «30000,50», «1.234,56») → céntimos; null si no es un número.
  function centimos(texto) {
    let t = (texto || '').replace(/[\s€]/g, '');
    if (!t) return null;
    if (t.indexOf(',') >= 0) t = t.replace(/\./g, '').replace(',', '.');
    else if (/^\d{1,3}(\.\d{3})+$/.test(t)) t = t.replace(/\./g, '');
    if (!/^\d+(\.\d{1,2})?$/.test(t)) return null;
    const [e, d = ''] = t.split('.');
    return parseInt(e, 10) * 100 + parseInt((d + '00').slice(0, 2), 10);
  }

  function numero(texto) {
    const t = (texto || '').replace(',', '.').trim();
    return t && !isNaN(Number(t)) ? Number(t) : null;
  }

  // Lo que paga el convenio al año con las horas escritas (en céntimos), o null sin nivel.
  function propuesta() {
    const o = nivel.selectedOptions[0];
    if (!o || !o.value) return null;
    const completas = Number(o.dataset.horas);
    const h = numero(horas && horas.value) || completas;
    const coef = Math.min(h / completas, 1);
    return {
      anual: Math.round(Number(o.dataset.escalable) * coef) + Number(o.dataset.porDia),
      horas: h, anio: o.dataset.anio, revisar: o.dataset.revisar === '1', pagas: o.dataset.pagas,
      grupo: o.dataset.grupo, categorias: o.dataset.categorias ? o.dataset.categorias.split(';') : []
    };
  }

  function rehacerCategorias(p) {
    if (categoria.dataset.tocado) return;
    const actual = categoria.value;
    categoria.querySelectorAll('option').forEach(function (o) {
      if (o.value !== '' && o.value !== OTRA) o.remove();
    });
    const ultima = categoria.querySelector('option[value="' + OTRA + '"]');
    (p ? p.categorias : []).forEach(function (c) {
      const o = document.createElement('option');
      o.textContent = c;
      o.value = c;
      categoria.insertBefore(o, ultima);
    });
    categoria.value = p && p.categorias.length ? p.categorias[0] : (actual === OTRA ? OTRA : '');
  }

  function rehacer(cambioDeNivel) {
    const p = propuesta();
    if (linea) {
      linea.textContent = p
        ? 'Según el convenio (tabla de ' + p.anio + (p.revisar ? ', a revisar' : '') + '): ' + euros(p.anual) +
          ' al año con ' + String(p.horas).replace('.', ',') + ' h a la semana (' + p.pagas + ' pagas extra).'
        : 'Elige el convenio y el nivel y aquí sale lo que paga el convenio.';
    }
    if (pactado) pactado.placeholder = p ? euros(p.anual) + ' (convenio)' : '';
    if (cambioDeNivel) {
      rehacerCategorias(p);
      if (grupo && !grupo.dataset.tocado && p && p.grupo) grupo.value = p.grupo;
    }
    if (mejora) {
      const escrito = centimos(pactado && pactado.value);
      const extra = (centimos(complemento && complemento.value) || 0) * 12;
      if (!p) mejora.textContent = '';
      else if (escrito === null) mejora.textContent = 'Salario pactado vacío: se paga el del convenio.';
      else if (escrito < p.anual) mejora.textContent = 'El salario pactado no puede ser menor que el del convenio.';
      else if (escrito - p.anual - extra > 0) {
        mejora.textContent = 'Mejora sobre el convenio: ' + euros(Math.round((escrito - p.anual - extra) / 12)) +
          ' al mes (12 meses), hasta el salario pactado.';
      } else mejora.textContent = 'El salario pactado ya lo cubren el convenio y el complemento fijo.';
    }
    mostrarOtra();
  }

  function mostrarOtra() {
    if (otra) otra.hidden = categoria.value !== OTRA;
  }

  nivel.addEventListener('change', function () { rehacer(true); });
  [horas, pactado, complemento].forEach(function (c) {
    if (c) c.addEventListener('input', function () { rehacer(false); });
  });
  categoria.addEventListener('change', function () { categoria.dataset.tocado = '1'; mostrarOtra(); });
  if (grupo) grupo.addEventListener('change', function () { grupo.dataset.tocado = '1'; });
  mostrarOtra();
})();
