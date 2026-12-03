/* Controlador modular del panel Ajuste de Umbrales en vivo (US-07 / RF-10 / CP-05).
 * Permite modificar tiempo de permanencia (5..60 s) y sensibilidad de trayectoria recurrente
 * (Baja / Media / Alta) y aplicarlos en caliente por WebSocket sin reiniciar la cámara.
 */
(function () {
  "use strict";

  // --- Mapeo y normalización de rangos válidos (5..60 s y sensibilidad Baja/Media/Alta) ---
  var NIVEL_A_TEXTO = { 1: "baja", 2: "media", 3: "alta" };
  var NIVEL_A_ETIQUETA = { 1: "Baja", 2: "Media", 3: "Alta" };
  var TEXTO_A_NIVEL = { baja: 1, media: 2, alta: 3 };

  function normalizarTiempo(valor) {
    var num = Number(valor);
    if (!Number.isFinite(num)) { return 15; }
    return Math.max(5, Math.min(60, Math.round(num)));
  }

  function normalizarNivel(valor) {
    if (typeof valor === "string") {
      var clave = valor.trim().toLowerCase();
      if (TEXTO_A_NIVEL[clave]) { return TEXTO_A_NIVEL[clave]; }
    }
    var num = Number(valor);
    if (num === 1 || num === 2 || num === 3) { return num; }
    return 2;
  }

  // --- Controlador del panel de umbrales: sincronización con sliders y envío por WebSocket ---
  function crearControladorUmbrales(opciones) {
    var inputTiempo = opciones.inputTiempo;
    var labelTiempo = opciones.labelTiempo;
    var inputTrayectoria = opciones.inputTrayectoria;
    var labelTrayectoria = opciones.labelTrayectoria;
    var btnAplicar = opciones.btnAplicar;
    var nodoFeedback = opciones.nodoFeedback;
    var enviarMensajeWS = opciones.enviarMensajeWS;
    var estaCanalAbierto = opciones.estaCanalAbierto;

    var sesionActiva = false;
    var activos = { tiempo: 15, nivel: 2 };

    function leerSeleccionActual() {
      return {
        tiempo: normalizarTiempo(inputTiempo ? inputTiempo.value : activos.tiempo),
        nivel: normalizarNivel(inputTrayectoria ? inputTrayectoria.value : activos.nivel)
      };
    }

    function actualizarEtiquetas(tiempo, nivel) {
      if (labelTiempo) { labelTiempo.textContent = tiempo + " s"; }
      if (labelTrayectoria) {
        labelTrayectoria.textContent = NIVEL_A_ETIQUETA[nivel] || "Media";
      }
    }

    function establecerFeedback(texto, modificador) {
      if (!nodoFeedback) { return; }
      nodoFeedback.textContent = texto;
      nodoFeedback.className = "umbrales-feedback" + (modificador ? (" " + modificador) : "");
    }

    function textoResumen(tiempo, nivel) {
      return tiempo + " s · " + (NIVEL_A_ETIQUETA[nivel] || "Media");
    }

    function hayCambiosPendientes() {
      var sel = leerSeleccionActual();
      return sel.tiempo !== activos.tiempo || sel.nivel !== activos.nivel;
    }

    function reflejarEstadoBotones() {
      if (btnAplicar) {
        btnAplicar.disabled = !sesionActiva;
      }
    }

    function alMoverDeslizador() {
      var sel = leerSeleccionActual();
      actualizarEtiquetas(sel.tiempo, sel.nivel);
      if (!sesionActiva) {
        establecerFeedback("Preseleccionado: " + textoResumen(sel.tiempo, sel.nivel), "");
        return;
      }
      if (hayCambiosPendientes()) {
        establecerFeedback(
          "Cambios pendientes (" + textoResumen(sel.tiempo, sel.nivel) + ") — pulse Aplicar Umbrales.",
          "umbrales-feedback-pendiente"
        );
      } else {
        establecerFeedback("Umbrales activos: " + textoResumen(activos.tiempo, activos.nivel), "umbrales-feedback-ok");
      }
    }

    function aplicarUmbralesEnVivo() {
      if (!sesionActiva || (estaCanalAbierto && !estaCanalAbierto())) {
        establecerFeedback("Conecte una cámara para aplicar umbrales en vivo.", "umbrales-feedback-error");
        return;
      }
      var sel = leerSeleccionActual();
      if (inputTiempo) { inputTiempo.value = String(sel.tiempo); }
      if (inputTrayectoria) { inputTrayectoria.value = String(sel.nivel); }
      actualizarEtiquetas(sel.tiempo, sel.nivel);
      establecerFeedback("Aplicando umbrales en sesión...", "umbrales-feedback-pendiente");

      enviarMensajeWS({
        tipo: "actualizar_umbrales",
        tiempo_permanencia_seg: sel.tiempo,
        sensibilidad_trayectoria: NIVEL_A_TEXTO[sel.nivel] || "media"
      });
    }

    if (inputTiempo) {
      inputTiempo.addEventListener("input", alMoverDeslizador);
    }
    if (inputTrayectoria) {
      inputTrayectoria.addEventListener("input", alMoverDeslizador);
    }
    if (btnAplicar) {
      btnAplicar.addEventListener("click", aplicarUmbralesEnVivo);
    }

    var inicial = leerSeleccionActual();
    actualizarEtiquetas(inicial.tiempo, inicial.nivel);
    establecerFeedback("Umbrales activos: " + textoResumen(activos.tiempo, activos.nivel), "");
    reflejarEstadoBotones();

    // Interfaz pública usada por monitoreo.js ante conexión, confirmación o error del servidor
    return {
      habilitarParaSesion: function () {
        sesionActiva = true;
        reflejarEstadoBotones();
      },
      deshabilitarPorDesconexion: function () {
        sesionActiva = false;
        reflejarEstadoBotones();
        var sel = leerSeleccionActual();
        establecerFeedback("En espera (" + textoResumen(sel.tiempo, sel.nivel) + ")", "");
      },
      sincronizarAlConectar: function (umbralesServidor) {
        sesionActiva = true;
        reflejarEstadoBotones();
        if (umbralesServidor) {
          activos = {
            tiempo: normalizarTiempo(umbralesServidor.tiempo_permanencia_seg),
            nivel: normalizarNivel(
              umbralesServidor.sensibilidad_trayectoria || umbralesServidor.nivel_trayectoria
            )
          };
        }
        // Si el operador movió los deslizadores antes de iniciar la cámara, sincronizar en caliente
        if (hayCambiosPendientes()) {
          aplicarUmbralesEnVivo();
          return;
        }
        actualizarEtiquetas(activos.tiempo, activos.nivel);
        establecerFeedback("Umbrales activos: " + textoResumen(activos.tiempo, activos.nivel), "umbrales-feedback-ok");
      },
      aplicarConfirmacionServidor: function (umbralesServidor) {
        if (!umbralesServidor) { return; }
        activos = {
          tiempo: normalizarTiempo(umbralesServidor.tiempo_permanencia_seg),
          nivel: normalizarNivel(
            umbralesServidor.sensibilidad_trayectoria || umbralesServidor.nivel_trayectoria
          )
        };
        if (inputTiempo) { inputTiempo.value = String(activos.tiempo); }
        if (inputTrayectoria) { inputTrayectoria.value = String(activos.nivel); }
        actualizarEtiquetas(activos.tiempo, activos.nivel);
        establecerFeedback("Aplicados en vivo: " + textoResumen(activos.tiempo, activos.nivel), "umbrales-feedback-ok");
      },
      mostrarErrorServidor: function (mensaje, umbralesServidor) {
        if (umbralesServidor) {
          activos = {
            tiempo: normalizarTiempo(umbralesServidor.tiempo_permanencia_seg),
            nivel: normalizarNivel(
              umbralesServidor.sensibilidad_trayectoria || umbralesServidor.nivel_trayectoria
            )
          };
        }
        establecerFeedback(mensaje || "No se pudieron aplicar los umbrales.", "umbrales-feedback-error");
      },
      obtenerUmbralesActivos: function () {
        return {
          tiempo_permanencia_seg: activos.tiempo,
          sensibilidad_trayectoria: NIVEL_A_TEXTO[activos.nivel] || "media",
          nivel_trayectoria: activos.nivel
        };
      }
    };
  }

  window.VIUmbrales = { crearControladorUmbrales: crearControladorUmbrales };
})();
