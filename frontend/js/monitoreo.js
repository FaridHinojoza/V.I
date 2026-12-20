/* Pantalla 4 — Monitoreo en Vivo (US-02 a US-07 / RF-03 a RF-12 / RNF-01 / CP-02 a CP-05).
 * Orquesta el acceso dual a cámara en vivo: Cámara Local (PC vía WebRTC/getUserMedia)
 * o Enlace de Cámara en Red (RTSP / IP vía WebSocket /ws/monitoreo), junto con la detección
 * de peatones con YOLO en CPU, seguimiento ByteTrack, ajuste de umbrales en vivo y estados del cerco.
 */
(function () {
  "use strict";

  var token = VI.getToken();
  var navegandoInternamente = false;
  var mediaStream = null;
  var socket = null;
  var origenSeleccionado = "local"; // "local" | "rtsp"
  var rtspActivo = false;
  var rtspConectando = false;
  var usuarioActual = "";
  var cercoPendienteRestaurar = null;
  var umbralesPendientesRestaurar = null;
  var estadoMonitoreoRestaurado = false;

  // Estado de Detección de Peatones con YOLO en CPU y RAM (US-04 / RF-07 / RNF-01)
  var deteccionesActivas = [];
  var esperandoDeteccion = false;
  var timerDeteccionCPU = null;
  var captureCanvas = document.createElement("canvas");
  var captureCtx = captureCanvas ? captureCanvas.getContext("2d") : null;

  // Elementos del DOM
  var btnModoLocal = VI.byId("modo-camara-local");
  var btnModoRtsp = VI.byId("modo-camara-rtsp");
  var filaConfigRtsp = VI.byId("rtsp-config-row");
  var inputRtspUrl = VI.byId("rtsp-url-input");
  var btnIniciarCamara = VI.byId("iniciar-camara");
  var badgeEstadoCamara = VI.byId("camara-estado");
  var cercoStatusHint = VI.byId("cerco-status-hint");
  var videoElement = VI.byId("video-stream");
  var rtspImgElement = VI.byId("rtsp-stream");
  var canvasElement = VI.byId("canvas-stage");
  var placeholderStage = VI.byId("stage-placeholder");
  var placeholderIdle = VI.byId("stage-idle");
  var placeholderLoading = VI.byId("stage-loading");
  var placeholderLoadingTitle = VI.byId("stage-loading-title");
  var placeholderLoadingText = VI.byId("stage-loading-text");
  var placeholderText = VI.byId("stage-placeholder-text");

  var ESQUEMA_CAMARA_RE = /^(?:rtsp|rtsps|http|https):\/\/[^\s<>]+$/i;

  // --- Verificación de sesión activa y utilidades de actualización de las 8 métricas en el DOM ---
  function goToLogin() {
    VI.clearToken();
    window.location.replace("/login");
  }

  function releaseSession(currentToken) {
    return fetch("/api/auth/logout", {
      method: "POST",
      headers: { "Authorization": "Bearer " + currentToken },
      keepalive: true
    });
  }

  if (!token) {
    goToLogin();
    return;
  }

  function persistirGuiaCompletada() {
    var current = VI.getToken();
    if (!current) { return; }
    fetch("/api/auth/guia-completada", {
      method: "POST",
      headers: { "Authorization": "Bearer " + current },
      keepalive: true
    }).catch(function () { /* Tolerado ante desconexión */ });
  }

  fetch("/api/auth/verificar", {
    headers: { "Authorization": "Bearer " + token },
    cache: "no-store"
  })
    .then(function (res) {
      if (!res.ok) { goToLogin(); return null; }
      return res.json().catch(function () { return null; });
    })
    .then(function (data) {
      if (data && data.usuario) {
        usuarioActual = data.usuario;
        if (VI.setHeaderUser) { VI.setHeaderUser(data.usuario); }
        restaurarEstadoMonitoreo(data.usuario);
      }
      if (data && data.mostrar_guia === true && guiaCtrl) {
        guiaCtrl.habilitarAutomatica(data.usuario);
      }
    })
    .catch(function () { /* Intermitencia de red tolerada */ });

  function mostrarEstadoCargaCamara(activo, titulo, subtitulo) {
    if (placeholderIdle) { placeholderIdle.classList.toggle("hidden", Boolean(activo)); }
    if (placeholderLoading) { placeholderLoading.classList.toggle("hidden", !activo); }
    if (activo && placeholderLoadingTitle) {
      placeholderLoadingTitle.textContent = titulo || "Conectando a la cámara...";
    }
    if (activo && placeholderLoadingText) {
      placeholderLoadingText.textContent = subtitulo || "Estableciendo conexión con la cámara. Espere un momento.";
    }
    if (activo && placeholderStage) { placeholderStage.classList.remove("hidden"); }
    if (btnIniciarCamara) {
      if (activo) {
        btnIniciarCamara.setAttribute("aria-busy", "true");
        btnIniciarCamara.textContent = "Conectando...";
        btnIniciarCamara.disabled = true;
      } else {
        btnIniciarCamara.removeAttribute("aria-busy");
      }
    }
  }

  function textoBotonIniciar() {
    return "Conectar Cámara";
  }

  function estaCamaraActiva() {
    return Boolean((mediaStream && mediaStream.active) || rtspActivo);
  }

  function enviarMensajeWS(payload) {
    if (socket && socket.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify(payload));
    }
  }

  function actualizarCeldaMetrica(id, texto) {
    var nodo = VI.byId(id);
    if (nodo) { nodo.textContent = texto; }
  }

  function actualizarMetricasDOM(metricas) {
    if (!metricas) { return; }
    if (metricas.fps !== undefined) {
      actualizarCeldaMetrica("metric-fps", Number(metricas.fps).toFixed(1) + " FPS");
    }
    if (metricas.inferencia_ms !== undefined) {
      actualizarCeldaMetrica("metric-ms", Number(metricas.inferencia_ms).toFixed(1) + " ms");
    }
    if (metricas.area_cerco_pct !== undefined) {
      actualizarCeldaMetrica("metric-area", Number(metricas.area_cerco_pct).toFixed(1) + " %");
    }
    if (metricas.cpu_pct !== undefined) {
      actualizarCeldaMetrica("metric-cpu", Number(metricas.cpu_pct).toFixed(1) + " %");
    }
    if (metricas.ram_mb !== undefined) {
      actualizarCeldaMetrica("metric-ram", Number(metricas.ram_mb).toFixed(0) + " MB");
    }
    if (metricas.gpu_pct !== undefined) {
      actualizarCeldaMetrica("metric-gpu", Number(metricas.gpu_pct).toFixed(1) + " %");
    }
    if (metricas.ancho_banda_kbs !== undefined) {
      actualizarCeldaMetrica("metric-bw", Number(metricas.ancho_banda_kbs).toFixed(1) + " KB/s");
    }
    if (metricas.peatones !== undefined && metricas.alertas !== undefined) {
      var pNum = Number(metricas.peatones) || 0;
      var aSes = alertasCtrl && alertasCtrl.contarAlertasSesion ? alertasCtrl.contarAlertasSesion() : 0;
      var aNum = Math.max(Number(metricas.alertas) || 0, aSes);
      actualizarCeldaMetrica("metric-conteo", pNum + " / " + aNum);
      actualizarCeldaMetrica("live-peatones-count", String(pNum));
      actualizarCeldaMetrica("live-alertas-count", String(aNum));
      var pillAlertas = VI.byId("live-alertas-pill");
      if (pillAlertas) { pillAlertas.classList.toggle("live-stat-pill-alert", aNum > 0); }
    }
  }

  function actualizarMetricaArea(porcentaje) {
    if (porcentaje !== undefined) {
      actualizarCeldaMetrica("metric-area", Number(porcentaje).toFixed(1) + " %");
    }
  }

  function reiniciarMetricasDOM() {
    actualizarCeldaMetrica("metric-fps", "-- FPS");
    actualizarCeldaMetrica("metric-ms", "-- ms");
    actualizarCeldaMetrica("metric-area", "-- %");
    actualizarCeldaMetrica("metric-cpu", "-- %");
    actualizarCeldaMetrica("metric-ram", "-- MB");
    actualizarCeldaMetrica("metric-gpu", "-- %");
    actualizarCeldaMetrica("metric-bw", "-- KB/s");
    var aSes = alertasCtrl && alertasCtrl.contarAlertasSesion ? alertasCtrl.contarAlertasSesion() : 0;
    actualizarCeldaMetrica("metric-conteo", "0 / " + aSes);
    actualizarCeldaMetrica("live-peatones-count", "0");
    actualizarCeldaMetrica("live-alertas-count", String(aSes));
    var pillAlertas = VI.byId("live-alertas-pill");
    if (pillAlertas) { pillAlertas.classList.toggle("live-stat-pill-alert", aSes > 0); }
  }

  // --- Instanciación de controladores modulares (guía contextual, cerco, umbrales y alertas) ---
  var btnDibujarCerco = VI.byId("dibujar-cerco");
  var btnCerrarCerco = VI.byId("cerrar-cerco");
  var btnEditarCerco = VI.byId("editar-cerco");
  var btnAbrirGuia = VI.byId("btn-abrir-guia");
  var inputUmbralTiempo = VI.byId("umbral-tiempo");
  var inputUmbralTrayectoria = VI.byId("umbral-trayectoria");
  var btnAplicarUmbrales = VI.byId("aplicar-umbrales");
  var videoStage = VI.byId("video-stage-container");
  var pasoManualMonitoreo = null;
  var pasoGuiaUmbrales = 0; // 0: tiempo, 1: recorrido repetitivo, 2: aplicar cambios, 3: fin
  var ultimoEstadoFlujo = { camaraActiva: false, modoCerco: "INACTIVO", vertices: 0 };
  var guiaCtrl = window.VIGuia
    ? window.VIGuia.crearGuiaContextual("monitoreo", {
      btnToggle: btnAbrirGuia,
      onPersistirCompletada: persistirGuiaCompletada
    })
    : null;

  function avanzarPasoGuiaUmbrales(siguientePaso) {
    pasoManualMonitoreo = null;
    pasoGuiaUmbrales = siguientePaso;
    actualizarGuiaMonitoreo(ultimoEstadoFlujo);
  }

  function construirListaPasosMonitoreo(estado) {
    var pasos = [];
    if (origenSeleccionado === "rtsp") {
      pasos.push({ objetivo: inputRtspUrl || filaConfigRtsp, titulo: "Ingrese el enlace de la cámara", texto: "Escriba el enlace RTSP o HTTP de la cámara en red para conectarla." });
    }
    pasos.push(
      { objetivo: btnIniciarCamara, titulo: "Conecte la cámara", texto: "Presione " + textoBotonIniciar() + " para activar el video en vivo." },
      { objetivo: btnDibujarCerco, titulo: "Trace el cerco virtual", texto: "Presione Dibujar Cerco para delimitar la zona de vigilancia sobre el video." },
      { objetivo: videoStage || canvasElement, posicion: "dentro-arriba", titulo: "Marque de 4 a 6 puntos sobre el video", texto: "Haga clic sobre el video para definir el perímetro. Lleva " + ((estado && estado.vertices) || 0) + " de 4 vértices mínimos." },
      { objetivo: btnCerrarCerco, titulo: "Cierre el cerco virtual", texto: "Presione Cerrar Cerco para activar la detección de merodeo." },
      { objetivo: inputUmbralTiempo, titulo: "Configure el tiempo máximo en la zona", texto: "Define cuántos segundos puede permanecer una persona dentro del cerco antes de activar una alerta. Deslice entre 5 y 300 segundos." },
      { objetivo: inputUmbralTrayectoria, titulo: "Configure el recorrido repetitivo", texto: "Detecta cuando una persona camina de ida y vuelta o da vueltas dentro de la zona. Use bajo para permitir más desplazamiento, medio para uso normal y alto para alertar más rápido." },
      { objetivo: btnAplicarUmbrales, titulo: "Aplique su configuración de alertas", texto: "Presione Aplicar Cambios para guardar sus ajustes en vivo sin detener la cámara. Si desea conservar los valores actuales, presione Finalizar." }
    );
    return pasos;
  }

  function obtenerIndiceAutoMonitoreo(estado) {
    var esRtsp = origenSeleccionado === "rtsp";
    var offset = esRtsp ? 1 : 0;
    var urlRtsp = inputRtspUrl ? inputRtspUrl.value.trim() : "";
    if (!estado || !estado.camaraActiva) {
      pasoGuiaUmbrales = 0;
      return (esRtsp && !ESQUEMA_CAMARA_RE.test(urlRtsp)) ? 0 : offset;
    }
    if (estado.modoCerco === "INACTIVO") { pasoGuiaUmbrales = 0; return 1 + offset; }
    if (estado.modoCerco === "DIBUJANDO" && estado.vertices < 4) { pasoGuiaUmbrales = 0; return 2 + offset; }
    if (estado.modoCerco === "DIBUJANDO" && estado.vertices >= 4) { pasoGuiaUmbrales = 0; return 3 + offset; }
    if (estado.modoCerco === "CERRADO" || estado.modoCerco === "EDITANDO") {
      return pasoGuiaUmbrales < 3 ? (4 + offset + pasoGuiaUmbrales) : -1;
    }
    return -1;
  }

  function construirPasoConControles(pasos, idx) {
    if (idx < 0 || idx >= pasos.length) { return null; }
    var p = Object.assign({}, pasos[idx], { etiquetaPaso: "Paso " + (idx + 1) + " de " + pasos.length });
    if (idx > 0) {
      p.anteriorTexto = "Anterior";
      p.onAnterior = function () { pasoManualMonitoreo = idx - 1; actualizarGuiaMonitoreo(null); };
    }
    p.accionTexto = idx === pasos.length - 1 ? "Finalizar" : "Siguiente";
    p.onAccion = function () {
      if (idx === pasos.length - 1) {
        pasoManualMonitoreo = null;
        pasoGuiaUmbrales = 3;
        guiaCtrl.mostrar(null);
        guiaCtrl.completar();
      } else {
        pasoManualMonitoreo = idx + 1;
        actualizarGuiaMonitoreo(null);
      }
    };
    return p;
  }

  function actualizarGuiaMonitoreo(estado) {
    if (!guiaCtrl) { return; }
    if (estado && estado.conectando) { guiaCtrl.ocultar(); return; }
    if (estado) { ultimoEstadoFlujo = estado; pasoManualMonitoreo = null; }
    var pasos = construirListaPasosMonitoreo(ultimoEstadoFlujo);
    var idx = pasoManualMonitoreo !== null ? pasoManualMonitoreo : obtenerIndiceAutoMonitoreo(ultimoEstadoFlujo);
    var paso = construirPasoConControles(pasos, idx);
    if (paso) { guiaCtrl.mostrar(paso); return; }
    guiaCtrl.mostrar(null);
    guiaCtrl.completar();
  }

  if (btnAbrirGuia && guiaCtrl) {
    btnAbrirGuia.addEventListener("click", function () {
      var pasos = construirListaPasosMonitoreo(ultimoEstadoFlujo);
      if (!guiaCtrl.estaActiva()) { pasoManualMonitoreo = 0; pasoGuiaUmbrales = 0; }
      guiaCtrl.alternarManual(construirPasoConControles(pasos, 0));
    });
  }

  if (inputUmbralTiempo) {
    inputUmbralTiempo.addEventListener("change", function () {
      if (guiaCtrl && guiaCtrl.estaActiva() && pasoGuiaUmbrales === 0) {
        avanzarPasoGuiaUmbrales(1);
      }
    });
  }
  if (inputUmbralTrayectoria) {
    inputUmbralTrayectoria.addEventListener("change", function () {
      if (guiaCtrl && guiaCtrl.estaActiva() && pasoGuiaUmbrales === 1) {
        avanzarPasoGuiaUmbrales(2);
      }
    });
  }
  if (btnAplicarUmbrales) {
    btnAplicarUmbrales.addEventListener("click", function () {
      if (guiaCtrl && guiaCtrl.estaActiva() && pasoGuiaUmbrales === 2) {
        avanzarPasoGuiaUmbrales(3);
      }
    });
  }

  var cercoCtrl = window.VICerco.crearControladorCerco({
    canvasElement: canvasElement,
    btnDibujarCerco: btnDibujarCerco,
    btnCerrarCerco: btnCerrarCerco,
    btnEditarCerco: VI.byId("editar-cerco"),
    btnLimpiarCerco: VI.byId("limpiar-cerco"),
    cercoVerticesBadge: VI.byId("cerco-vertices-badge"),
    cercoEstadoBadge: VI.byId("cerco-estado-badge"),
    cercoStatusHint: cercoStatusHint,
    estaCamaraActiva: estaCamaraActiva,
    enviarMensajeWS: enviarMensajeWS,
    alActualizarArea: actualizarMetricaArea,
    alCambiarEstadoFlujo: actualizarGuiaMonitoreo,
    alLimpiarDetecciones: function () {
      deteccionesActivas = [];
      esperandoDeteccion = false;
      actualizarMetricasDOM({ peatones: 0, alertas: 0 });
    }
  });

  var umbralesCtrl = window.VIUmbrales.crearControladorUmbrales({
    inputTiempo: VI.byId("umbral-tiempo"),
    labelTiempo: VI.byId("umbral-tiempo-valor"),
    inputTrayectoria: VI.byId("umbral-trayectoria"),
    labelTrayectoria: VI.byId("umbral-trayectoria-valor"),
    btnAplicar: VI.byId("aplicar-umbrales"),
    nodoFeedback: VI.byId("umbrales-feedback"),
    enviarMensajeWS: enviarMensajeWS,
    estaCanalAbierto: function () {
      return Boolean(socket && socket.readyState === WebSocket.OPEN);
    }
  });

  var alertasCtrl = window.VIAlertas.crearControladorAlertas({
    contenedorLista: VI.byId("alertas-lista"),
    estadoVacio: VI.byId("alertas-vacio"),
    modalOverlay: VI.byId("modal-visor-alerta"),
    modalImagen: VI.byId("visor-imagen-jpg"),
    nodoTrackId: VI.byId("visor-track-id"),
    nodoMotivo: VI.byId("visor-motivo"),
    nodoTiempo: VI.byId("visor-tiempo"),
    nodoFecha: VI.byId("visor-fecha"),
    nodoHora: VI.byId("visor-hora"),
    nodoArchivo: VI.byId("visor-archivo"),
    nodoEstadoCarga: VI.byId("visor-estado-carga"),
    btnDescargar: VI.byId("visor-descargar-jpg"),
    btnCerrarX: VI.byId("visor-cerrar-x"),
    obtenerToken: function () { return token; }
  });

  // ---------------------------------------------------------------------------
  // Captura de Fotogramas de Cámara Local con Backpressure hacia YOLO en CPU (US-04)
  // ---------------------------------------------------------------------------
  function capturarYEnviarFrameCerco() {
    if (esperandoDeteccion) { return; }
    if (!mediaStream || !mediaStream.active || !videoElement) { return; }
    if (!socket || socket.readyState !== WebSocket.OPEN) { return; }

    var vw = videoElement.videoWidth || 640;
    var vh = videoElement.videoHeight || 480;
    if (vw <= 0 || vh <= 0) { return; }

    if (!cercoCtrl.estaCerradoOEditando()) {
      esperandoDeteccion = true;
      socket.send(JSON.stringify({
        tipo: "procesar_frame",
        frame_b64: "",
        ancho: vw,
        alto: vh
      }));
      return;
    }

    if (!captureCanvas || !captureCtx) { return; }
    captureCanvas.width = vw;
    captureCanvas.height = vh;
    try {
      captureCtx.drawImage(videoElement, 0, 0, vw, vh);
      var frameB64 = captureCanvas.toDataURL("image/jpeg", 0.72);
      esperandoDeteccion = true;
      socket.send(JSON.stringify({
        tipo: "procesar_frame",
        frame_b64: frameB64,
        ancho: vw,
        alto: vh
      }));
    } catch (err) {
      esperandoDeteccion = false;
    }
  }

  function iniciarBucleDeteccionCPU() {
    detenerBucleDeteccionCPU();
    timerDeteccionCPU = setInterval(capturarYEnviarFrameCerco, 220);
  }

  function detenerBucleDeteccionCPU() {
    if (timerDeteccionCPU !== null) {
      clearInterval(timerDeteccionCPU);
      timerDeteccionCPU = null;
    }
    esperandoDeteccion = false;
  }

  // ---------------------------------------------------------------------------
  // Gestión del Canal WebSocket (/ws/monitoreo)
  // ---------------------------------------------------------------------------
  function conectarWebSocket(alAbrirCallback) {
    if (socket && socket.readyState === WebSocket.OPEN) {
      if (alAbrirCallback) { alAbrirCallback(); }
      return;
    }

    if (socket && socket.readyState === WebSocket.CONNECTING) {
      if (alAbrirCallback) {
        socket.addEventListener("open", alAbrirCallback, { once: true });
      }
      return;
    }

    var protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    var wsUrl = protocol + "//" + window.location.host + "/ws/monitoreo?token=" + encodeURIComponent(token);
    socket = new WebSocket(wsUrl);

    socket.onopen = function () {
      cercoCtrl.sincronizarConServidorSiCerrado();
      if (alAbrirCallback) { alAbrirCallback(); }
    };

    socket.onmessage = function (event) {
      try {
        procesarMensajeServidor(JSON.parse(event.data));
      } catch (err) {
        // Trama no JSON ignorada defensivamente
      }
    };

    socket.onclose = function () {
      socket = null;
      umbralesCtrl.deshabilitarPorDesconexion();
      if (rtspConectando || rtspActivo) {
        manejarFalloStreamRed("Se cerró el canal de transmisión con el servidor.");
      }
    };

    socket.onerror = function () {
      // Delegado al evento onclose
    };
  }

  // Despachador de mensajes entrantes del servidor (video RTSP, detecciones, alertas y telemetría)
  function procesarMensajeServidor(data) {
    if (!data || !data.tipo) { return; }

    if (data.tipo === "conexion_establecida") {
      umbralesCtrl.sincronizarAlConectar(data.umbrales_activos);
      if (umbralesPendientesRestaurar) {
        var uPend = umbralesPendientesRestaurar;
        umbralesPendientesRestaurar = null;
        var mapaNivel = { 1: "baja", 2: "media", 3: "alta" };
        enviarMensajeWS({
          tipo: "actualizar_umbrales",
          tiempo_permanencia_seg: uPend.tiempo,
          sensibilidad_trayectoria: mapaNivel[uPend.nivel] || "media"
        });
      }
      return;
    }

    if (data.tipo === "rtsp_conectado") {
      rtspConectando = false;
      rtspActivo = true;
      mostrarEstadoCargaCamara(false);
      VI.showFieldError("rtsp-url-input", "");

      if (videoElement) { videoElement.classList.add("hidden"); }
      if (rtspImgElement) { rtspImgElement.classList.remove("hidden"); }
      if (placeholderStage) { placeholderStage.classList.add("hidden"); }

      badgeEstadoCamara.textContent = "Cámara RTSP conectada";
      badgeEstadoCamara.className = "badge-pill badge-pill-live";
      btnIniciarCamara.textContent = "Desconectar";
      btnIniciarCamara.className = "btn btn-stop";
      btnIniciarCamara.disabled = false;

      cercoCtrl.habilitarAlConectar();
      aplicarCercoPendienteSiExiste();
      umbralesCtrl.habilitarParaSesion();
      return;
    }

    if (data.tipo === "fotograma_rtsp" && rtspActivo) {
      if (rtspImgElement && data.frame_b64) {
        rtspImgElement.src = "data:image/jpeg;base64," + data.frame_b64;
      }
      if (data.estado_cerco) {
        cercoCtrl.actualizarEstadoServidor(data.estado_cerco);
      }
      if (data.metricas) {
        actualizarMetricasDOM(data.metricas);
      }
      return;
    }

    if (data.tipo === "resultado_deteccion") {
      esperandoDeteccion = false;
      deteccionesActivas = Array.isArray(data.detecciones) ? data.detecciones : [];
      var estadoCerco = data.estado_cerco || (data.merodeo && data.merodeo.estado_cerco);
      cercoCtrl.actualizarDetecciones(deteccionesActivas, estadoCerco);
      if (data.metricas) {
        actualizarMetricasDOM(data.metricas);
      } else {
        actualizarMetricasDOM({
          inferencia_ms: data.inferencia_ms,
          area_cerco_pct: data.area_cerco_pct,
          peatones: data.peatones_detectados !== undefined ? data.peatones_detectados : deteccionesActivas.length,
          alertas: (data.merodeo && data.merodeo.alertas_confirmadas !== undefined) ? data.merodeo.alertas_confirmadas : 0
        });
      }
      return;
    }

    if (data.tipo === "alerta_generada" && data.alerta) {
      alertasCtrl.agregarAlerta(data.alerta);
      return;
    }

    if (data.tipo === "umbrales_actualizados") {
      umbralesCtrl.aplicarConfirmacionServidor(data.umbrales_activos);
      if (data.estado_cerco) {
        cercoCtrl.actualizarEstadoServidor(data.estado_cerco);
      }
      return;
    }

    if (data.tipo === "error_umbrales") {
      umbralesCtrl.mostrarErrorServidor(data.mensaje, data.umbrales_activos);
      return;
    }

    if (data.tipo === "error_procesamiento") {
      esperandoDeteccion = false;
      return;
    }

    if (data.tipo === "error_camara") {
      manejarFalloStreamRed(data.mensaje || "No se pudo abrir el enlace de la cámara.");
      return;
    }

    if (data.tipo === "telemetria" && data.metricas) {
      actualizarMetricasDOM(data.metricas);
    } else if (data.tipo === "cerco_confirmado") {
      actualizarMetricaArea(data.area_cerco_pct);
      cercoCtrl.actualizarEstadoServidor(data.estado);
    } else if (data.tipo === "cerco_limpiado") {
      deteccionesActivas = [];
      esperandoDeteccion = false;
      cercoCtrl.actualizarDetecciones([], data.estado || "verde");
      actualizarMetricaArea(0.0);
      actualizarMetricasDOM({ peatones: 0, alertas: 0 });
    } else if (data.tipo === "error_cerco") {
      var msgCerco = data.mensaje || "Error al validar cerco.";
      if (cercoStatusHint) { cercoStatusHint.textContent = msgCerco; }
      if (window.VI && window.VI.showToast) { window.VI.showToast(msgCerco, "error"); }
    }
  }

  function manejarFalloStreamRed(mensajeError) {
    rtspConectando = false;
    rtspActivo = false;
    mostrarEstadoCargaCamara(false);

    if (rtspImgElement) {
      rtspImgElement.removeAttribute("src");
      rtspImgElement.classList.add("hidden");
    }
    if (placeholderStage) { placeholderStage.classList.remove("hidden"); }

    badgeEstadoCamara.textContent = "Error en enlace";
    badgeEstadoCamara.className = "badge-pill badge-pill-error";
    btnIniciarCamara.textContent = textoBotonIniciar();
    btnIniciarCamara.className = "btn btn-primary";
    btnIniciarCamara.disabled = false;

    VI.showFieldError("rtsp-url-input", mensajeError);
    cercoCtrl.limpiar(false);
    umbralesCtrl.deshabilitarPorDesconexion();
  }

  function desconectarWebSocket() {
    if (!socket) { return; }
    try {
      if (socket.readyState === WebSocket.OPEN) {
        if (rtspActivo || rtspConectando) {
          socket.send(JSON.stringify({ tipo: "detener_rtsp" }));
        } else {
          socket.send(JSON.stringify({ tipo: "camara_estado", estado: "desconectada" }));
        }
      }
      socket.close(1000, "Vigilancia detenida por la sesión activa");
    } catch (e) {
      // Cierre defensivo
    }
    socket = null;
  }

  // ---------------------------------------------------------------------------
  // Conexión por Cámara Local (PC) y por Enlace RTSP / IP (RF-03 / CP-02)
  // ---------------------------------------------------------------------------
  function iniciarCamaraLocal() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      badgeEstadoCamara.textContent = "Navegador sin soporte de cámara";
      badgeEstadoCamara.className = "badge-pill badge-pill-error";
      return;
    }

    badgeEstadoCamara.textContent = "Conectando cámara...";
    badgeEstadoCamara.className = "badge-pill";
    mostrarEstadoCargaCamara(true, "Conectando a la cámara...", "Activando la cámara local. Espere un momento.");
    actualizarGuiaMonitoreo({ conectando: true });

    function onStreamSuccess(stream) {
      mediaStream = stream;
      mostrarEstadoCargaCamara(false);
      if (rtspImgElement) { rtspImgElement.classList.add("hidden"); }
      videoElement.srcObject = stream;
      videoElement.classList.remove("hidden");
      placeholderStage.classList.add("hidden");

      var playPromise = videoElement.play();
      if (playPromise !== undefined) {
        playPromise.catch(function () { /* Autoplay gestionado */ });
      }

      badgeEstadoCamara.textContent = "Cámara conectada";
      badgeEstadoCamara.className = "badge-pill badge-pill-live";
      btnIniciarCamara.textContent = "Desconectar";
      btnIniciarCamara.className = "btn btn-stop";
      btnIniciarCamara.disabled = false;

      cercoCtrl.habilitarAlConectar();
      aplicarCercoPendienteSiExiste();
      conectarWebSocket(function () {
        enviarMensajeWS({ tipo: "camara_estado", estado: "conectada" });
        cercoCtrl.sincronizarConServidorSiCerrado();
      });
      iniciarBucleDeteccionCPU();
    }

    function onStreamError(error) {
      mostrarEstadoCargaCamara(false);
      btnIniciarCamara.disabled = false;
      btnIniciarCamara.textContent = "Conectar Cámara";
      btnIniciarCamara.className = "btn btn-primary";
      actualizarGuiaMonitoreo({ camaraActiva: false, modoCerco: "INACTIVO", vertices: 0 });

      if (error && error.name === "OverconstrainedError") {
        navigator.mediaDevices.getUserMedia({ video: true, audio: false })
          .then(onStreamSuccess)
          .catch(function () {
            badgeEstadoCamara.textContent = "Resolución no soportada";
            badgeEstadoCamara.className = "badge-pill badge-pill-error";
          });
        return;
      }

      var mapaErrores = {
        NotAllowedError: "Permiso denegado en navegador",
        PermissionDeniedError: "Permiso denegado en navegador",
        NotFoundError: "Cámara local no encontrada",
        DevicesNotFoundError: "Cámara local no encontrada",
        NotReadableError: "Cámara en uso por otra aplicación",
        TrackStartError: "Cámara en uso por otra aplicación"
      };
      badgeEstadoCamara.textContent = (error && mapaErrores[error.name]) || "Error al conectar cámara";
      badgeEstadoCamara.className = "badge-pill badge-pill-error";
    }

    navigator.mediaDevices.getUserMedia({
      video: { width: { ideal: 640 }, height: { ideal: 480 } },
      audio: false
    }).then(onStreamSuccess).catch(onStreamError);
  }

  function validarEnlaceRtspCliente(valor) {
    var limpio = (valor || "").trim();
    if (!limpio) {
      return "Ingrese el enlace RTSP o HTTP de la cámara antes de iniciar.";
    }
    if (!ESQUEMA_CAMARA_RE.test(limpio)) {
      return "Use un enlace válido que inicie con rtsp://, rtsps://, http:// o https://.";
    }
    return "";
  }

  function iniciarCamaraRtsp() {
    var url = inputRtspUrl ? inputRtspUrl.value.trim() : "";
    var errorValidacion = validarEnlaceRtspCliente(url);
    if (errorValidacion) {
      VI.showFieldError("rtsp-url-input", errorValidacion);
      if (inputRtspUrl) { inputRtspUrl.focus(); }
      return;
    }

    VI.showFieldError("rtsp-url-input", "");
    rtspConectando = true;
    badgeEstadoCamara.textContent = "Conectando cámara...";
    badgeEstadoCamara.className = "badge-pill";
    mostrarEstadoCargaCamara(true);
    actualizarGuiaMonitoreo({ conectando: true });

    conectarWebSocket(function () {
      enviarMensajeWS({ tipo: "iniciar_rtsp", url: url });
    });
  }

  function detenerCamaraActiva() {
    detenerBucleDeteccionCPU();
    if (mediaStream) {
      mediaStream.getTracks().forEach(function (track) { track.stop(); });
      mediaStream = null;
    }

    var habiaRtsp = rtspActivo || rtspConectando;
    rtspActivo = false;
    rtspConectando = false;
    mostrarEstadoCargaCamara(false);

    if (videoElement) {
      videoElement.srcObject = null;
      videoElement.classList.add("hidden");
    }
    if (rtspImgElement) {
      rtspImgElement.removeAttribute("src");
      rtspImgElement.classList.add("hidden");
    }
    if (placeholderStage) {
      placeholderStage.classList.remove("hidden");
    }

    badgeEstadoCamara.textContent = "Cámara desconectada";
    badgeEstadoCamara.className = "badge-pill";
    btnIniciarCamara.textContent = textoBotonIniciar();
    btnIniciarCamara.className = "btn btn-primary";
    btnIniciarCamara.disabled = false;

    cercoCtrl.limpiar(false);
    umbralesCtrl.deshabilitarPorDesconexion();
    reiniciarMetricasDOM();

    if (habiaRtsp && socket && socket.readyState === WebSocket.OPEN) {
      enviarMensajeWS({ tipo: "detener_rtsp" });
    }
    desconectarWebSocket();
  }

  function capturarSnapshotActual() {
    return {
      usuario: usuarioActual || "",
      origen: origenSeleccionado,
      rtspUrl: inputRtspUrl ? inputRtspUrl.value.trim() : "",
      camaraActiva: estaCamaraActiva() || rtspConectando,
      cerco: cercoCtrl.obtenerSnapshot ? cercoCtrl.obtenerSnapshot() : null,
      umbralTiempo: inputUmbralTiempo ? Number(inputUmbralTiempo.value) : 15,
      umbralNivel: inputUmbralTrayectoria ? Number(inputUmbralTrayectoria.value) : 2
    };
  }

  function aplicarSnapshotGuardado(saved) {
    if (!saved) { return false; }
    if (saved.origen === "rtsp" && inputRtspUrl && saved.rtspUrl) { inputRtspUrl.value = saved.rtspUrl; }
    if (saved.umbralTiempo && saved.umbralNivel) {
      umbralesPendientesRestaurar = { tiempo: Number(saved.umbralTiempo) || 15, nivel: Number(saved.umbralNivel) || 2 };
      if (inputUmbralTiempo) { inputUmbralTiempo.value = String(umbralesPendientesRestaurar.tiempo); }
      if (inputUmbralTrayectoria) { inputUmbralTrayectoria.value = String(umbralesPendientesRestaurar.nivel); }
    }
    cercoPendienteRestaurar = (saved.cerco && Array.isArray(saved.cerco.vertices) && saved.cerco.vertices.length > 0) ? saved.cerco : null;
    if (saved.camaraActiva) {
      mostrarEstadoCargaCamara(true, "Restaurando monitoreo...", "Reconectando la cámara y recuperando su configuración.");
      if (origenSeleccionado === "rtsp" && inputRtspUrl && inputRtspUrl.value.trim()) { iniciarCamaraRtsp(); return true; }
      if (origenSeleccionado === "local") { iniciarCamaraLocal(); return true; }
    }
    return false;
  }

  function cambiarOrigenCamara(nuevoOrigen, omitirPersistencia) {
    if (origenSeleccionado === nuevoOrigen) { return; }
    if (!omitirPersistencia && VI.saveMonitoreoModeState) {
      VI.saveMonitoreoModeState(origenSeleccionado, capturarSnapshotActual());
    }
    if (estaCamaraActiva() || rtspConectando) {
      detenerCamaraActiva();
    }

    origenSeleccionado = nuevoOrigen;
    VI.showFieldError("rtsp-url-input", "");

    var esRtsp = (nuevoOrigen === "rtsp");
    if (btnModoLocal) {
      btnModoLocal.classList.toggle("source-option-active", !esRtsp);
      btnModoLocal.setAttribute("aria-pressed", esRtsp ? "false" : "true");
    }
    if (btnModoRtsp) {
      btnModoRtsp.classList.toggle("source-option-active", esRtsp);
      btnModoRtsp.setAttribute("aria-pressed", esRtsp ? "true" : "false");
    }
    if (filaConfigRtsp) {
      filaConfigRtsp.classList.toggle("hidden", !esRtsp);
    }
    if (placeholderText) {
      placeholderText.textContent = esRtsp
        ? "Ingrese el enlace RTSP/IP arriba y presione Conectar Cámara."
        : "Presione Conectar Cámara para conectar la transmisión en vivo.";
    }
    btnIniciarCamara.textContent = textoBotonIniciar();
    var restaurado = (!omitirPersistencia && VI.loadMonitoreoModeState)
      ? aplicarSnapshotGuardado(VI.loadMonitoreoModeState(nuevoOrigen, usuarioActual))
      : false;
    if (!restaurado) {
      if (esRtsp && inputRtspUrl) { inputRtspUrl.focus(); }
      actualizarGuiaMonitoreo({ camaraActiva: estaCamaraActiva(), modoCerco: "INACTIVO", vertices: 0 });
    }
  }

  // ---------------------------------------------------------------------------
  // Eventos de UI y Cierre de Sesión
  // ---------------------------------------------------------------------------
  if (btnModoLocal) {
    btnModoLocal.addEventListener("click", function () { cambiarOrigenCamara("local"); });
  }
  if (btnModoRtsp) {
    btnModoRtsp.addEventListener("click", function () { cambiarOrigenCamara("rtsp"); });
  }
  if (inputRtspUrl) {
    inputRtspUrl.addEventListener("input", function () {
      VI.showFieldError("rtsp-url-input", "");
      if (!estaCamaraActiva()) {
        actualizarGuiaMonitoreo({ camaraActiva: false, modoCerco: "INACTIVO", vertices: 0 });
      }
    });
    inputRtspUrl.addEventListener("keydown", function (ev) {
      if (ev.key === "Enter") {
        ev.preventDefault();
        if (!estaCamaraActiva() && !rtspConectando) { iniciarCamaraRtsp(); }
      }
    });
  }

  function guardarEstadoAntesDeNavegar() {
    var snap = capturarSnapshotActual();
    if (VI.saveMonitoreoState) { VI.saveMonitoreoState(snap); }
    if (VI.saveMonitoreoModeState) { VI.saveMonitoreoModeState(origenSeleccionado, snap); }
  }

  function aplicarCercoPendienteSiExiste() {
    if (!cercoPendienteRestaurar || !cercoCtrl.restaurarSnapshot) { return; }
    var snap = cercoPendienteRestaurar;
    cercoPendienteRestaurar = null;
    cercoCtrl.restaurarSnapshot(snap);
  }

  function restaurarEstadoMonitoreo(usuario) {
    if (estadoMonitoreoRestaurado || !VI.loadMonitoreoState) { return; }
    estadoMonitoreoRestaurado = true;
    var alertasRestauradas = alertasCtrl && alertasCtrl.restaurarAlertasSesion
      ? alertasCtrl.restaurarAlertasSesion()
      : 0;
    if (alertasRestauradas > 0) {
      actualizarMetricasDOM({ peatones: 0, alertas: alertasRestauradas });
    }
    var saved = VI.loadMonitoreoState(usuario);
    if (!saved) { return; }
    if (saved.origen === "rtsp") { cambiarOrigenCamara("rtsp", true); }
    aplicarSnapshotGuardado(saved);
  }

  btnIniciarCamara.addEventListener("click", function () {
    if (estaCamaraActiva() || rtspConectando) {
      if (VI.clearMonitoreoModeState) { VI.clearMonitoreoModeState(origenSeleccionado); }
      if (VI.saveMonitoreoState) { VI.saveMonitoreoState({ usuario: usuarioActual || "", origen: origenSeleccionado, camaraActiva: false }); }
      detenerCamaraActiva();
      return;
    }
    if (origenSeleccionado === "rtsp") {
      iniciarCamaraRtsp();
    } else {
      iniciarCamaraLocal();
    }
  });

  var tabEvaluacion = VI.byId("tab-evaluacion");
  if (tabEvaluacion) {
    tabEvaluacion.addEventListener("click", function () {
      navegandoInternamente = true;
      guardarEstadoAntesDeNavegar();
      detenerCamaraActiva();
      window.location.href = "/evaluacion";
    });
  }

  var tabHistorial = VI.byId("tab-historial");
  if (tabHistorial) {
    tabHistorial.addEventListener("click", function () {
      navegandoInternamente = true;
      guardarEstadoAntesDeNavegar();
      detenerCamaraActiva();
      window.location.href = "/historial";
    });
  }

  window.addEventListener("pagehide", function () {
    // Al recargar (F5) o navegar en la misma pestaña se detiene la cámara y se
    // preserva el estado, sin revocar el JWT; la sesión solo se cierra al pulsar
    // "Cerrar sesión" (#logout-button) o al expirar el token en el servidor.
    if (!navegandoInternamente && VI.getToken()) {
      guardarEstadoAntesDeNavegar();
    }
    detenerCamaraActiva();
  });

  VI.byId("logout-button").addEventListener("click", function () {
    navegandoInternamente = true;
    detenerCamaraActiva();
    var current = VI.getToken();
    VI.clearToken();
    if (!current) { window.location.replace("/login"); return; }
    releaseSession(current)
      .catch(function () { /* Expiración en servidor */ })
      .then(function () { window.location.replace("/login"); });
  });

  var estadoPrevio = VI.loadMonitoreoState ? VI.loadMonitoreoState("") : null;
  if (estadoPrevio && estadoPrevio.camaraActiva) {
    mostrarEstadoCargaCamara(true, "Restaurando monitoreo...", "Reconectando la cámara y recuperando su configuración.");
  }
  actualizarGuiaMonitoreo({ camaraActiva: estaCamaraActiva(), modoCerco: "INACTIVO", vertices: 0 });
})();
