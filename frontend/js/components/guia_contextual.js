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
    var claveSession = "vi_guia_finalizada_" + (nombreVista || "general");
    var btnToggle = opts.btnToggle || null;
    var onPersistirCompletada = typeof opts.onPersistirCompletada === "function"
      ? opts.onPersistirCompletada
      : null;

    var habilitada = false;
    var necesitaPersistir = false;
    var persistidaEnServidor = false;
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

    var flechaEl = document.createElement("span");
    flechaEl.className = "guia-coach-arrow";
    flechaEl.setAttribute("aria-hidden", "true");

    nodo.appendChild(head);
    nodo.appendChild(tituloEl);
    nodo.appendChild(textoEl);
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

    function ocultarVisual() {
      pasoActual = null;
      nodo.className = "guia-coach";
      nodo.setAttribute("aria-hidden", "true");
      sincronizarBotonToggle();
    }

    function cerrarYRegistrar() {
      habilitada = false;
      ocultarVisual();
      notificarCompletadaAlServidor();
    }

    function posicionar() {
      if (!habilitada || !pasoActual || !pasoActual.objetivo) { return; }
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
      if (!habilitada || !pasoActual || rafId) { return; }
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
        ocultarVisual();
        return;
      }
      renderizarPaso(config);
    }

    function habilitarAutomatica() {
      if (leerSessionFlag(claveSession)) { return; }
      habilitada = true;
      necesitaPersistir = true;
      if (ultimoConfig) { renderizarPaso(ultimoConfig); }
      sincronizarBotonToggle();
    }

    function alternarManual(configRespaldo) {
      if (habilitada && pasoActual) {
        cerrarYRegistrar();
        return;
      }
      habilitada = true;
      var objetivoMostrar = ultimoConfig || configRespaldo || null;
      if (objetivoMostrar) {
        renderizarPaso(objetivoMostrar);
      } else {
        sincronizarBotonToggle();
      }
    }

    btnCerrar.addEventListener("click", cerrarYRegistrar);
    window.addEventListener("resize", programarReposicion);
    window.addEventListener("scroll", programarReposicion, true);

    return {
      mostrar: mostrar,
      ocultar: ocultarVisual,
      completar: cerrarYRegistrar,
      habilitarAutomatica: habilitarAutomatica,
      alternarManual: alternarManual,
      estaActiva: function () { return habilitada; }
    };
  }

  window.VIGuia = { crearGuiaContextual: crearGuiaContextual };
})();
