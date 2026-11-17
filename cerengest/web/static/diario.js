// Asiento a mano: nombres de cuenta, sumas y cuadre, más líneas y ayuda para rellenar con IVA y retención.
(function () {
  const nombres = {};
  document.querySelectorAll('#lista-cuentas option').forEach(o => nombres[o.value] = o.textContent.slice(o.value.length + 1));
  const tabla = document.getElementById('lineas-asiento');
  const cent = t => { t = (t || '').trim().replace(/\./g, '').replace(',', '.'); const n = parseFloat(t); return isNaN(n) ? 0 : Math.round(n * 100); };
  const txt = c => (c / 100).toLocaleString('es-ES', {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const filas = () => [...tabla.querySelectorAll('tr')].filter(r => r.querySelector('input[name=cuenta]'));
  function recalcular() {
    let d = 0, h = 0;
    filas().forEach(r => {
      d += cent(r.querySelector('[name=debe]').value); h += cent(r.querySelector('[name=haber]').value);
      r.querySelector('.nombre-cuenta').textContent = nombres[r.querySelector('[name=cuenta]').value.trim()] || '';
    });
    document.getElementById('suma-debe').textContent = txt(d);
    document.getElementById('suma-haber').textContent = txt(h);
    const c = document.getElementById('cuadre');
    c.textContent = d === h ? (d ? 'Cuadra.' : '') : 'Descuadre: ' + txt(Math.abs(d - h)) + ' € ' + (d > h ? 'más en el debe' : 'más en el haber');
    c.className = d === h ? 'sub' : 'negativo';
  }
  function nuevaFila() {
    const r = filas()[0].cloneNode(true);
    r.querySelectorAll('input').forEach(i => i.value = '');
    r.querySelector('.nombre-cuenta').textContent = '';
    tabla.querySelector('#fila-sumas').before(r);
    return r;
  }
  tabla.addEventListener('input', recalcular);
  document.getElementById('mas-linea').addEventListener('click', nuevaFila);
  document.getElementById('ay-rellenar').addEventListener('click', () => {
    const base = cent(document.getElementById('ay-base').value);
    const pct = id => parseFloat((document.getElementById(id).value || '0').replace(',', '.')) || 0;
    const iva = Math.round(base * pct('ay-iva') / 100), ret = Math.round(base * pct('ay-ret') / 100);
    const venta = document.getElementById('ay-clase').value === 'venta';
    const cuenta = document.getElementById('ay-cuenta').value.trim() || (venta ? '705' : '623');
    const contra = document.getElementById('ay-contra').value.trim() || (venta ? '430' : '410');
    const total = base + iva - ret;
    // [cuenta, debe, haber]
    const lineas = venta
      ? [[contra, total, 0], [ret ? '473' : '', ret, 0], [cuenta, 0, base], [iva ? '477' : '', 0, iva]]
      : [[cuenta, base, 0], [iva ? '472' : '', iva, 0], [ret ? '4751' : '', 0, ret], [contra, 0, total]];
    const usar = lineas.filter(l => l[0]);
    while (filas().length < usar.length) nuevaFila();
    filas().forEach((r, i) => {
      const l = usar[i] || ['', 0, 0];
      r.querySelector('[name=cuenta]').value = l[0];
      r.querySelector('[name=debe]').value = l[1] ? txt(l[1]) : '';
      r.querySelector('[name=haber]').value = l[2] ? txt(l[2]) : '';
    });
    recalcular();
  });
})();
