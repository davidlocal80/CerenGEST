// Calculadora de honorarios: forma de cálculo, PEM de la ficha, cambio de tipo y «Marcar como enviado».
(function () {
  function cgModo(m) {
    document.querySelectorAll('[data-modo]').forEach(function (el) {
      el.style.display = el.dataset.modo.split(' ').indexOf(m) >= 0 ? '' : 'none';
    });
    // los campos de horas de otra forma de cálculo no se envían
    document.querySelectorAll('[data-modo-campo]').forEach(function (el) { el.disabled = el.dataset.modoCampo !== m; });
  }
  const inicial = document.querySelector('[data-modo-inicial]');
  if (inicial) cgModo(inicial.dataset.modoInicial);
  document.querySelectorAll('input[name=modo]').forEach(function (el) {
    el.addEventListener('change', function () { cgModo(el.value); });
  });

  const tipo = document.querySelector('select[data-recargar-con-tipo]');
  if (tipo) tipo.addEventListener('change', function () { location.search = '?tipo=' + encodeURIComponent(tipo.value); });

  document.querySelectorAll('[data-abrir-envio]').forEach(function (b) {
    b.addEventListener('click', function () {
      const d = document.getElementById('envio');
      d.open = true;
      d.scrollIntoView({behavior: 'smooth'});
    });
  });
})();
