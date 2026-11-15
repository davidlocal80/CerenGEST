// Rellena el formulario «Nueva factura» de la aplicación VERI*FACTU de la AEAT con la ficha
// que da CerenGEST (/api/aeat/proformas/<id>). Sigue los mismos pasos que una persona:
// «Nuevo destinatario», «Añadir producto/servicio» → «Calcular cuotas» → «Añadir»,
// «Añadir ajustes de factura», «Añadir datos de pago» y «Calcular totales».
//
// NUNCA pulsa «Validar/Generar Factura» ni «Guardar borrador»: eso lo hace la persona.
// Si falta algún campo (la AEAT ha cambiado el formulario), no toca nada y lo dice.

(function () {
  const CAMPOS = [
    "idchkboxemi", "idemailemi", "idtelefonoemi", "idwebemi", "idchkboxdest", "idemaildest", "idtelefdest",
    "idobservacionesp", "idnombrerazon", "idtipopersonaemi", "idpaisemi", "idviaemision", "idcpemision", "idpoblacionemi", "idprovinciaemi",
    "idBtnNuevoCliente", "idEmisorContraparte-1", "idNifContraparte", "idtipopersonarec", "idNombreContraparte",
    "idpaisrec", "idviareceptor", "idcpreceptor", "idpoblacionrec", "idprovinciarec",
    "idtipofacturaopc-F", "idradtipofact-F1", "idserieemisor", "idfactemisor", "idnfechaexpfe", "idobjetofactura",
    "mostrar-modal", "iddescripcionbien", "idcantidad", "idimporteunitario", "idtipoimpositivosel", "idBtnCuotas",
    "idInsertarModal", "checkbox-ajustes", "idconceptoret", "idbaseimpret", "idporcentajeret", "idimporteret",
    "idimportespl", "idfechaanti", "idimporteanti", "checkbox-pago", "idmetodopago", "idcuenta", "idimportepago",
    "idBtnTotal", "idimportetot",
  ];
  const PROHIBIDOS = ["botonaceptar", "botonborrador"];   // emitir y guardar borrador: solo la persona

  const $ = id => document.getElementById(id);
  const espera = ms => new Promise(r => setTimeout(r, ms));

  function avisar(e, tipos) { for (const t of tipos) e.dispatchEvent(new Event(t, {bubbles: true})); }

  // Escribe un valor. sinCambio: no lanza «change» (el código postal abriría la ventana de municipios).
  function poner(id, valor, {sinCambio = false} = {}) {
    const e = $(id);
    e.value = valor ?? "";
    avisar(e, sinCambio ? ["input"] : ["input", "change", "blur"]);
  }

  function elegir(id, valor) {
    const e = $(id);
    if (![...e.options].some(o => o.value === valor)) throw new Error(`«${valor}» no es una opción de ${id}.`);
    e.value = valor;
    avisar(e, ["change"]);
  }

  function marcar(id, valor = true) {
    const e = $(id);
    if (e.type === "radio") { if (!e.checked) e.click(); return; }
    if (e.checked !== valor) { e.checked = valor; avisar(e, ["change"]); }
  }

  function pulsar(id) {
    if (PROHIBIDOS.includes(id)) throw new Error("La extensión no emite ni guarda facturas.");
    $(id).click();
  }

  const numero = t => parseFloat(String(t || "0").replace(/\./g, "").replace(",", ".")) || 0;

  async function rellenar(f) {
    const faltan = CAMPOS.filter(id => !$(id));
    if (faltan.length) {
      return {ok: false, error: "La pantalla de la AEAT ha cambiado y no encuentro: " + faltan.join(", ") +
              ". No he rellenado nada: avisa para actualizar la extensión."};
    }
    const hechos = [], avisos = [...(f.avisos || [])];

    // La serie solo se elige con el botón «Series» de la AEAT: la extensión no puede ponerla.
    if ($("idserieemisor").value !== f.factura.serie) {
      return {ok: false, error: `Elige primero la serie ${f.factura.serie} con el botón «Series» de la AEAT ` +
              `(ahora está «${$("idserieemisor").value || "vacía"}») y vuelve a pulsar «Rellenar desde CerenGEST». ` +
              "No he rellenado nada."};
    }

    // 0. Emisor: solo si «Mis datos» de la AEAT está vacío (la casilla «Actualizar datos de emisor en
    //    Mis Datos» de la AEAT los guarda al emitir, y la próxima vez ya vienen puestos).
    if (!$("idnombrerazon").value.trim() && f.emisor) {
      const e = f.emisor;
      poner("idnombrerazon", e.nombre);
      try { elegir("idtipopersonaemi", e.persona); } catch (err) { avisos.push("Revisa el tipo de persona del emisor."); }
      try { elegir("idpaisemi", e.pais || "ES"); } catch (err) { avisos.push("Revisa el país del emisor."); }
      poner("idviaemision", e.via);
      poner("idcpemision", e.cp, {sinCambio: true});
      poner("idpoblacionemi", e.poblacion);
      poner("idprovinciaemi", e.provincia);
      hechos.push("Emisor (desde CerenGEST): " + e.nombre);
    }
    // Contacto del emisor: solo lo que esté vacío.
    if (f.emisor && (f.emisor.email || f.emisor.telefono || f.emisor.web)) {
      marcar("idchkboxemi");
      await espera(150);
      if (f.emisor.email && !$("idemailemi").value) poner("idemailemi", f.emisor.email);
      if (f.emisor.telefono && !$("idtelefonoemi").value) poner("idtelefonoemi", f.emisor.telefono);
      if (f.emisor.web && !$("idwebemi").value) poner("idwebemi", f.emisor.web);
    }

    // 1. Destinatario
    pulsar("idBtnNuevoCliente");
    await espera(300);
    marcar("idEmisorContraparte-1");
    poner("idNifContraparte", f.destinatario.nif);
    elegir("idtipopersonarec", f.destinatario.persona === "juridica" ? "J" : "F");
    poner("idNombreContraparte", f.destinatario.nombre);
    try { elegir("idpaisrec", f.destinatario.pais || "ES"); } catch (e) { avisos.push("Revisa el país del destinatario."); }
    poner("idviareceptor", f.destinatario.via);
    poner("idcpreceptor", f.destinatario.cp, {sinCambio: true});
    poner("idpoblacionrec", f.destinatario.poblacion);
    poner("idprovinciarec", f.destinatario.provincia);
    if (f.destinatario.email || f.destinatario.telefono) {
      marcar("idchkboxdest");
      await espera(150);
      if (f.destinatario.email) poner("idemaildest", f.destinatario.email);
      if (f.destinatario.telefono) poner("idtelefdest", f.destinatario.telefono);
    }
    hechos.push("Destinatario: " + f.destinatario.nombre);

    // 2. Identificación de la factura
    marcar("idtipofacturaopc-F");
    marcar("idradtipofact-F1");
    poner("idfactemisor", f.factura.numero);
    if ($("idfactemisor").value !== f.factura.numero) {
      avisos.push(`La AEAT ha cambiado el número a «${$("idfactemisor").value}»: ¿la serie rellena con ceros?`);
    }
    poner("idobjetofactura", f.factura.descripcion);
    // La fecha de expedición la fija la AEAT (la del día): no se toca.
    hechos.push(`Factura ${f.factura.referencia}`);

    // 3. Líneas (cada una en la ventana «Nuevo producto/servicio»)
    for (const l of f.lineas) {
      pulsar("mostrar-modal");
      await espera(400);
      poner("iddescripcionbien", l.descripcion);
      poner("idcantidad", l.cantidad);
      poner("idimporteunitario", l.importe_unitario);
      if (l.tipo_iva) elegir("idtipoimpositivosel", l.tipo_iva);
      pulsar("idBtnCuotas");
      await espera(250);
      pulsar("idInsertarModal");
      await espera(400);
      hechos.push(`Línea: ${l.descripcion} · ${l.importe_unitario} € · IVA ${l.tipo_iva} %`);
    }

    // 4. Ajustes: retención, anticipos y otros gastos (suplidos)
    const anticipo = (f.anticipos || []).reduce((s, a) => s + numero(a.importe), 0);
    if (f.retencion || f.suplidos || anticipo) {
      marcar("checkbox-ajustes");
      await espera(250);
      if (f.retencion) {
        poner("idconceptoret", f.retencion.concepto);
        poner("idbaseimpret", f.retencion.base);
        poner("idporcentajeret", f.retencion.pct);
        if (!$("idimporteret").value) poner("idimporteret", f.retencion.importe);
        hechos.push(`Retención ${f.retencion.pct} %: ${f.retencion.importe} €`);
      }
      if (anticipo) {
        const ultimo = f.anticipos[f.anticipos.length - 1];
        poner("idfechaanti", ultimo.fecha);
        poner("idimporteanti", anticipo.toFixed(2).replace(".", ","));
        if (f.anticipos.length > 1) avisos.push("Hay varios cobros a cuenta: se ponen sumados, con la fecha del último.");
        hechos.push(`Anticipo: ${anticipo.toFixed(2).replace(".", ",")} €`);
      }
      if (f.suplidos) {
        poner("idimportespl", f.suplidos);
        hechos.push(`Suplidos (otros gastos): ${f.suplidos} €`);
      }
    }

    // 5. Pago
    if (f.pago && !f.pago.iban) avisos.push("Sin datos de pago: falta el IBAN en Configuración → Datos del estudio.");
    if (f.pago && f.pago.iban) {
      marcar("checkbox-pago");
      await espera(250);
      elegir("idmetodopago", f.pago.forma);
      poner("idcuenta", f.pago.iban);
      if (f.pago.observaciones) poner("idobservacionesp", f.pago.observaciones);
      // El importe y el vencimiento (a 60 días) los pone la AEAT al calcular los totales.
      hechos.push("Pago por transferencia a " + f.pago.iban);
    }

    // 6. Totales y comprobación
    pulsar("idBtnTotal");
    await espera(300);
    const total = ($("idimportetotal") && $("idimportetotal").value) || $("idimportetot").value;
    if (Math.abs(numero(total) - numero(f.totales.total)) > 0.01) {
      avisos.push(`El total de la AEAT (${total} €) no coincide con el de la proforma (${f.totales.total} €). Revísalo.`);
    }
    return {ok: true, hechos, avisos, total};
  }

  window.CerenGEST_rellenar = rellenar;
})();
