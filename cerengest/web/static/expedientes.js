// Alta de expediente: si el cliente no existe, se piden sus datos en el mismo formulario.
(function () {
  const datos = document.getElementById('datos-cliente-nuevo');
  if (!datos) return;
  const form = datos.closest('form'), flag = form.querySelector('[name=cliente_nuevo]');
  const aviso = document.getElementById('aviso-cliente-nuevo');
  function mostrar(si, nombre) {
    datos.hidden = !si; aviso.hidden = !si; flag.value = si ? '1' : '0';
    form.querySelector('[name=nuevo_nombre]').required = si;
    if (si) { form.querySelector('[name=nuevo_nombre]').value = nombre || ''; form.querySelector('[name=nuevo_nif]').focus(); }
  }
  form.addEventListener('buscador:nuevo', e => mostrar(true, e.detail.nombre));
  form.addEventListener('buscador:elegido', () => mostrar(false));
  document.getElementById('cancelar-cliente-nuevo').addEventListener('click', e => {
    e.preventDefault(); mostrar(false); form.querySelector('.buscador-texto').focus();
  });
})();
