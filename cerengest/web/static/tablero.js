// P18: arrastrar una tarjeta del tablero a otra columna (o a otro puesto de la suya). Sin librerías: arrastrar y
// soltar del navegador. Al soltar se rellena y se envía el formulario oculto «mover», que hace lo mismo que los
// botones de la tarjeta; el servidor lo comprueba todo otra vez.
(function () {
  'use strict';
  const formulario = document.getElementById('mover-tarea');
  if (!formulario) return;
  let arrastrada = null;

  document.querySelectorAll('.tarjeta[draggable="true"]').forEach(function (t) {
    t.addEventListener('dragstart', function (e) {
      arrastrada = t;
      t.classList.add('arrastrando');
      e.dataTransfer.effectAllowed = 'move';
      e.dataTransfer.setData('text/plain', t.dataset.id);
    });
    t.addEventListener('dragend', function () {
      t.classList.remove('arrastrando');
      document.querySelectorAll('.columna-tareas.encima').forEach(function (c) { c.classList.remove('encima'); });
      arrastrada = null;
    });
  });

  // La tarjeta delante de la que se suelta: la primera cuya mitad queda por debajo del puntero.
  function antesDe(columna, y) {
    const tarjetas = Array.from(columna.querySelectorAll('.tarjeta:not(.arrastrando)'));
    for (const t of tarjetas) {
      const caja = t.getBoundingClientRect();
      if (y < caja.top + caja.height / 2) return t.dataset.id;
    }
    return '';
  }

  document.querySelectorAll('.columna-tareas').forEach(function (columna) {
    columna.addEventListener('dragover', function (e) {
      if (!arrastrada) return;
      e.preventDefault();
      columna.classList.add('encima');
    });
    columna.addEventListener('dragleave', function (e) {
      if (!columna.contains(e.relatedTarget)) columna.classList.remove('encima');
    });
    columna.addEventListener('drop', function (e) {
      if (!arrastrada) return;
      e.preventDefault();
      const antes = antesDe(columna, e.clientY);
      if (antes === arrastrada.dataset.id) return;
      formulario.action = arrastrada.dataset.url;
      formulario.elements.estado.value = columna.dataset.estado;
      formulario.elements.antes_de.value = antes;
      formulario.submit();
    });
  });
})();
