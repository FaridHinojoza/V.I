/* Controlador modular del panel Ajuste de Umbrales en vivo (US-07 / RF-10 / CP-05).
 * Permite modificar tiempo de permanencia (5..300 s, default 15 s) y sensibilidad de trayectoria
 * recurrente (Baja / Media / Alta, mapeada a presets de Zhang et al., 2023) en caliente sin reiniciar cámara.
 */
(function () {
  "use strict";

  // --- Mapeo y normalización de rangos válidos (5..300 s y presets Zhang Baja/Media/Alta) ---
  var NIVEL_A_TEXTO = { 1: "baja", 2: "media", 3: "alta" };
  var NIVEL_A_ETIQUETA = { 1: "Bajo", 2: "Medio", 3: "Alto" };
  var TEXTO_A_NIVEL = { baja: 1, bajo: 1, media: 2, medio: 2, alta: 3, alto: 3 };

  function normalizarTiempo(valor) {
    var num = Number(valor);
    if (!Number.isFinite(num)) { return 15; }
    return Math.max(5, Math.min(300, Math.round(num)));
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
    var confirmacionPendiente = false;
    var activos = { tiempo: 15, nivel: 2 };

    function leerSeleccionActual() {
      return {
        tiempo: normalizarTiempo(inputTiempo ? inputTiempo.value : activos.tiempo),
        nivel: normalizarNivel(inputTrayectoria ? inputTrayectoria.value : activos.nivel)
      };
    }

    function actualizarEtiquetas(tiempo, nivel) {
      var etqNivel = NIVEL_A_ETIQUETA[nivel] || "Medio";
      if (labelTiempo) { labelTiempo.textContent = tiempo + " s"; }
      if (labelTrayectoria) { labelTrayectoria.textContent = etqNivel; }
      if (inputTiempo) { inputTiempo.setAttribute("aria-valuetext", tiempo + " segundos"); }
      if (inputTrayectoria) { inputTrayectoria.setAttribute("aria-valuetext", etqNivel); }
    }

    function establecerFeedback(texto, modificador) {
      if (!nodoFeedback) { return; }
      nodoFeedback.textContent = texto || "";
      nodoFeedback.className = "umbrales-feedback sr-only"
        + (modificador ? (" " + modificador) : "");
    }

    function textoResumen(tiempo, nivel) {
      return tiempo + " s · " + (NIVEL_A_ETIQUETA[nivel] || "Medio");
    }

    function hayCambiosPendientes() {
      var sel = leerSeleccionActual();
      return sel.tiempo !== activos.tiempo || sel.nivel !== activos.nivel;
    }

    function reflejarEstadoBotones() {
      if (!btnAplicar) { return; }
      var habilitado = sesionActiva && hayCambiosPendientes();
      btnAplicar.disabled = !habilitado;
      btnAplicar.setAttribute("aria-disabled", habilitado ? "false" : "true");
      if (window.VI && window.VI.setTooltip) {
        var razon = !sesionActiva
          ? "Inicie la cámara para aplicar cambios en la configuración de alertas."
          : "Modifique alguno de los valores para aplicar nuevos cambios.";
        window.VI.setTooltip(btnAplicar, razon, true);
      }
    }

    function alMoverDeslizador() {
      var sel = leerSeleccionActual();
      actualizarEtiquetas(sel.tiempo, sel.nivel);
      reflejarEstadoBotones();
      if (!sesionActiva) {
        establecerFeedback("", "");
        return;
      }
      if (hayCambiosPendientes()) {
        establecerFeedback(
          "Cambios sin aplicar: " + textoResumen(sel.tiempo, sel.nivel) + ". Presione Aplicar Cambios.",
          "umbrales-feedback-pendiente"
        );
      } else {
        establecerFeedback("Configuración activa: " + textoResumen(activos.tiempo, activos.nivel), "umbrales-feedback-ok");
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
      confirmacionPendiente = true;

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
    establecerFeedback("", "");
    reflejarEstadoBotones();

    // Interfaz pública usada por monitoreo.js ante conexión, confirmación o error del servidor
    return {
      habilitarParaSesion: function () {
        sesionActiva = true;
        reflejarEstadoBotones();
      },
      deshabilitarPorDesconexion: function () {
        sesionActiva = false;
        confirmacionPendiente = false;
        reflejarEstadoBotones();
        establecerFeedback("", "");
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
        // Si se movieron los deslizadores antes de iniciar la cámara, sincronizar en caliente
        if (hayCambiosPendientes()) {
          aplicarUmbralesEnVivo();
          return;
        }
        actualizarEtiquetas(activos.tiempo, activos.nivel);
        reflejarEstadoBotones();
        establecerFeedback("", "");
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
        reflejarEstadoBotones();
        establecerFeedback("Los umbrales se han aplicado correctamente.", "umbrales-feedback-ok");
        if (confirmacionPendiente) {
          confirmacionPendiente = false;
          if (window.VI && window.VI.showToast) {
            window.VI.showToast("Los umbrales se han aplicado correctamente.", "success");
          }
        }
      },
      mostrarErrorServidor: function (mensaje, umbralesServidor) {
        confirmacionPendiente = false;
        if (umbralesServidor) {
          activos = {
            tiempo: normalizarTiempo(umbralesServidor.tiempo_permanencia_seg),
            nivel: normalizarNivel(
              umbralesServidor.sensibilidad_trayectoria || umbralesServidor.nivel_trayectoria
            )
          };
        }
        var msgError = mensaje || "No se pudieron aplicar los umbrales.";
        establecerFeedback(msgError, "umbrales-feedback-error");
        if (window.VI && window.VI.showToast) {
          window.VI.showToast(msgError, "error");
        }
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
