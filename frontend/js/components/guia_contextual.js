/* Guía contextual no bloqueante paso a paso (Coach Marks — Learn by Doing).
 * Aparece automáticamente solo en el primer inicio de sesión de la cuenta
 * (respaldado por MongoDB /api/auth/verificar y /api/auth/guia-completada)
 * y puede reabrirse en cualquier momento desde el ícono "?" del encabezado.
 */
(function () {
  "use strict";

  function leerSessionFlag(clave) {
    try { return window.sessionStorage.getItem(clave) === "1"; } catch (e) { return false; }
  }

  function guardarSessionFlag(clave) {
    try { window.sessionStorage.setItem(clave, "1"); } catch (e) { /* ignorado */ }
  }

  function crearGuiaContextual(nombreVista, opciones) {
    var opts = opciones || {};
    var claveBase = "vi_guia_finalizada_" + (nombreVista || "general");
    var claveSession = claveBase;
    var btnToggle = opts.btnToggle || null;
    var onPersistirCompletada = typeof opts.onPersistirCompletada === "function"
      ? opts.onPersistirCompletada
      : null;

    var habilitada = false;
    var necesitaPersistir = false;
    var persistidaEnServidor = false;
    var mostrandoAvisoReabrir = false;
    var timerAvisoReabrir = null;
    var pasoActual = null;
    var ultimoConfig = null;
    var rafId = null;

    var nodo = document.createElement("aside");
    nodo.className = "guia-coach";
    nodo.setAttribute("role", "status");
    nodo.setAttribute("aria-live", "polite");
    nodo.setAttribute("aria-hidden", "true");

    var head = document.createElement("div");
    head.className = "guia-coach-head";

    var badgePaso = document.createElement("span");
    badgePaso.className = "guia-coach-paso";

    var btnCerrar = document.createElement("button");
    btnCerrar.type = "button";
    btnCerrar.className = "guia-coach-close";
    btnCerrar.setAttribute("aria-label", "Ocultar guía de pasos");
    btnCerrar.textContent = "\u00d7";

    head.appendChild(badgePaso);
    head.appendChild(btnCerrar);

    var tituloEl = document.createElement("p");
    tituloEl.className = "guia-coach-titulo";

    var textoEl = document.createElement("p");
    textoEl.className = "guia-coach-texto";

    var footerEl = document.createElement("div");
    footerEl.className = "guia-coach-footer hidden";

    var btnAnterior = document.createElement("button");
    btnAnterior.type = "button";
    btnAnterior.className = "guia-coach-btn-prev hidden";
    footerEl.appendChild(btnAnterior);

    var btnAccion = document.createElement("button");
    btnAccion.type = "button";
    btnAccion.className = "guia-coach-btn hidden";
    footerEl.appendChild(btnAccion);

    var flechaEl = document.createElement("span");
    flechaEl.className = "guia-coach-arrow";
    flechaEl.setAttribute("aria-hidden", "true");

    nodo.appendChild(head);
    nodo.appendChild(tituloEl);
    nodo.appendChild(textoEl);
    nodo.appendChild(footerEl);
    nodo.appendChild(flechaEl);
    document.body.appendChild(nodo);

    function sincronizarBotonToggle() {
      if (!btnToggle) { return; }
      var visible = Boolean(habilitada && pasoActual);
      btnToggle.setAttribute("aria-pressed", visible ? "true" : "false");
      var etiqueta = visible ? "Ocultar guía paso a paso" : "Mostrar guía paso a paso";
      btnToggle.setAttribute("aria-label", etiqueta);
      if (window.VI && window.VI.setTooltip) {
        window.VI.setTooltip(btnToggle, etiqueta, false);
      }
    }

    function notificarCompletadaAlServidor() {
      guardarSessionFlag(claveSession);
      if (!necesitaPersistir || persistidaEnServidor) { return; }
      persistidaEnServidor = true;
      necesitaPersistir = false;
      if (onPersistirCompletada) { onPersistirCompletada(); }
    }

    function limpiarTimerAviso() {
      if (timerAvisoReabrir) {
        window.clearTimeout(timerAvisoReabrir);
        timerAvisoReabrir = null;
      }
    }

    function ocultarVisual() {
      limpiarTimerAviso();
      mostrandoAvisoReabrir = false;
      pasoActual = null;
      nodo.className = "guia-coach";
      nodo.setAttribute("aria-hidden", "true");
      sincronizarBotonToggle();
    }

    function mostrarAvisoReabrir() {
      if (!btnToggle) { return; }
      limpiarTimerAviso();
      mostrandoAvisoReabrir = true;
      var rectBtn = btnToggle.getBoundingClientRect();
      if (rectBtn.top < 0 || rectBtn.bottom > window.innerHeight) {
        try { window.scrollTo({ top: 0, behavior: "smooth" }); } catch (e) { window.scrollTo(0, 0); }
      }
      renderizarPaso({
        objetivo: btnToggle,
        etiquetaPaso: "Tutorial finalizado",
        titulo: "Guía disponible siempre",
        texto: "Presione este botón de ayuda cuando desee volver a ejecutar el tutorial.",
        accionTexto: "Entendido",
        onAccion: ocultarVisual
      });
      timerAvisoReabrir = window.setTimeout(function () {
        if (mostrandoAvisoReabrir) { ocultarVisual(); }
      }, 12000);
    }

    function cerrarYRegistrar(mostrarAviso) {
      if (mostrandoAvisoReabrir) {
        ocultarVisual();
        return;
      }
      var eraPrimeraVez = necesitaPersistir;
      var estabaActiva = habilitada;
      habilitada = false;
      ocultarVisual();
      notificarCompletadaAlServidor();
      if (eraPrimeraVez || (mostrarAviso === true && estabaActiva)) {
        mostrarAvisoReabrir();
      }
    }

    function posicionar() {
      if ((!habilitada && !mostrandoAvisoReabrir) || !pasoActual || !pasoActual.objetivo) { return; }
      var rect = pasoActual.objetivo.getBoundingClientRect();
      if (rect.width === 0 && rect.height === 0) {
        nodo.classList.remove("guia-coach-visible");
        return;
      }

      var esDentro = pasoActual.posicion === "dentro-arriba";
      var tipRect = nodo.getBoundingClientRect();
      var margen = 12;

      if (esDentro) {
        var leftC = rect.left + (rect.width - tipRect.width) / 2;
        leftC = Math.max(margen, Math.min(window.innerWidth - tipRect.width - margen, leftC));
        var topC = Math.max(margen, Math.min(window.innerHeight - tipRect.height - margen, rect.top + 12));
        nodo.className = "guia-coach guia-coach-visible guia-coach-canvas";
        nodo.style.left = Math.round(leftC) + "px";
        nodo.style.top = Math.round(topC) + "px";
        return;
      }

      var centroObjetivo = rect.left + rect.width / 2;
      var left = centroObjetivo - tipRect.width / 2;
      left = Math.max(margen, Math.min(window.innerWidth - tipRect.width - margen, left));

      var colocarArriba = (rect.top - tipRect.height - 14) >= margen;
      var top = colocarArriba ? (rect.top - tipRect.height - 12) : (rect.bottom + 12);
      if (top < margen) { top = margen; }
      if (top + tipRect.height > window.innerHeight - margen) {
        top = Math.max(margen, window.innerHeight - tipRect.height - margen);
      }

      var flechaX = Math.max(18, Math.min(tipRect.width - 28, centroObjetivo - left - 5));
      flechaEl.style.left = Math.round(flechaX) + "px";

      nodo.className = "guia-coach guia-coach-visible " + (colocarArriba ? "guia-coach-arriba" : "guia-coach-abajo");
      nodo.style.left = Math.round(left) + "px";
      nodo.style.top = Math.round(top) + "px";
    }

    function programarReposicion() {
      if ((!habilitada && !mostrandoAvisoReabrir) || !pasoActual || rafId) { return; }
      rafId = window.requestAnimationFrame(function () {
        rafId = null;
        posicionar();
      });
    }

    function renderizarPaso(config) {
      if (!config || !config.objetivo) {
        ocultarVisual();
        return;
      }
      pasoActual = config;
      badgePaso.textContent = config.etiquetaPaso || "Guía";
      tituloEl.textContent = config.titulo || "";
      textoEl.textContent = config.texto || "";
      var tienePrev = Boolean(config.anteriorTexto && typeof config.onAnterior === "function");
      var tieneNext = Boolean(config.accionTexto && typeof config.onAccion === "function");
      if (tienePrev) {
        btnAnterior.textContent = config.anteriorTexto;
        btnAnterior.classList.remove("hidden");
      } else {
        btnAnterior.classList.add("hidden");
      }
      if (tieneNext) {
        btnAccion.textContent = config.accionTexto;
        btnAccion.classList.remove("hidden");
      } else {
        btnAccion.classList.add("hidden");
      }
      footerEl.classList.toggle("hidden", !(tienePrev || tieneNext));
      nodo.setAttribute("aria-hidden", "false");
      nodo.className = "guia-coach guia-coach-visible"
        + (config.posicion === "dentro-arriba" ? " guia-coach-canvas" : " guia-coach-arriba");
      sincronizarBotonToggle();
      posicionar();
      programarReposicion();
    }

    function mostrar(config) {
      ultimoConfig = config || null;
      if (!habilitada) {
        if (!mostrandoAvisoReabrir) { ocultarVisual(); }
        return;
      }
      renderizarPaso(config);
    }

    function habilitarAutomatica(usuario) {
      claveSession = usuario ? (claveBase + "_" + String(usuario)) : claveBase;
      if (leerSessionFlag(claveSession)) { return; }
      limpiarTimerAviso();
      mostrandoAvisoReabrir = false;
      habilitada = true;
      necesitaPersistir = true;
      if (ultimoConfig) { renderizarPaso(ultimoConfig); }
      sincronizarBotonToggle();
    }

    function alternarManual(configRespaldo) {
      if (mostrandoAvisoReabrir) {
        ocultarVisual();
      }
      if (habilitada && pasoActual) {
        cerrarYRegistrar();
        return;
      }
      habilitada = true;
      var objetivoMostrar = ultimoConfig || configRespaldo || null;
      if (objetivoMostrar) {
        renderizarPaso(objetivoMostrar);
        if (!btnAccion.hidden && btnAccion.focus) { btnAccion.focus(); }
        else if (btnCerrar && btnCerrar.focus) { btnCerrar.focus(); }
      } else {
        sincronizarBotonToggle();
      }
    }

    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape" && (habilitada && pasoActual || mostrandoAvisoReabrir)) {
        ev.preventDefault();
        cerrarYRegistrar(false);
        if (btnToggle && btnToggle.focus) { btnToggle.focus(); }
      }
    });

    btnCerrar.addEventListener("click", function () { cerrarYRegistrar(false); });
    btnAnterior.addEventListener("click", function () {
      if (pasoActual && typeof pasoActual.onAnterior === "function") {
        pasoActual.onAnterior();
      }
    });
    btnAccion.addEventListener("click", function () {
      if (pasoActual && typeof pasoActual.onAccion === "function") {
        pasoActual.onAccion();
      }
    });
    window.addEventListener("resize", programarReposicion);
    window.addEventListener("scroll", programarReposicion, true);

    return {
      mostrar: mostrar,
      ocultar: ocultarVisual,
      completar: function () { cerrarYRegistrar(true); },
      habilitarAutomatica: habilitarAutomatica,
      alternarManual: alternarManual,
      estaActiva: function () { return habilitada; }
    };
  }

  window.VIGuia = { crearGuiaContextual: crearGuiaContextual };
})();
