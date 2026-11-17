// Ficha del tipo de encargo: los campos que se ven dependen de la forma de cálculo elegida.
(function () {
  const sel = document.getElementById('metodo-tipo');
  if (!sel) return;
  const ver = () => {
    document.querySelectorAll('[data-urbanismo]').forEach(el => el.hidden = sel.value !== 'urbanismo');
    document.querySelectorAll('[data-superficie]').forEach(el => el.hidden = sel.value !== 'superficie');
  };
  sel.addEventListener('change', ver); ver();
})();
