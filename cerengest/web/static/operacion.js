// Formulario de una operación (P7): «Más opciones» se abre sola al elegir un tipo de gasto que la necesita
// (profesional con retención, bien de inversión, comidas, vehículo...). Nunca se cierra sola.
(function () {
  document.addEventListener('change', function (e) {
    const el = e.target;
    if (!el.matches || !el.matches('select[name="tipo_gasto"]')) return;
    const form = el.form;
    const mas = form && form.querySelector('details.mas-opciones');
    if (!mas) return;
    const tipos = (mas.getAttribute('data-tipos-con-opciones') || '').split(' ');
    if (tipos.indexOf(el.value) >= 0) mas.open = true;
  });
})();
