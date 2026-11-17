// «Superficies y usos» (P3C): el grado solo en las filas de rehabilitación y «cerrado por tres lados» solo en porches.
(function () {
  function ajustar(fila) {
    const interv = fila.querySelector('[data-intervencion]');
    const grado = fila.querySelector('[data-solo-rehabilitacion]');
    if (interv && grado) grado.hidden = interv.value !== 'rehabilitacion';
    const clase = fila.querySelector('select[name*="clase:"]');
    const cerrado = fila.querySelector('[data-solo-clase="porches"]');
    if (clase && cerrado) cerrado.hidden = clase.value !== 'porches';
  }
  document.querySelectorAll('table.superficies tr').forEach(ajustar);
  document.addEventListener('change', function (e) {
    const fila = e.target.closest && e.target.closest('table.superficies tr');
    if (fila) ajustar(fila);
  });
})();
