/* Pantalla 6 — Modo Evaluación Experimental .MP4 (US-09 / RF-15 / RNF-04..07 / CP-07).
 * Permite cargar un video .mp4, trazar de 4 a 6 vértices sobre el primer fotograma,
 * ejecutar la comparativa dual (Con Cerco vs. Escena Completa) y descargar el reporte .json.
 */
(function () {
  "use strict";

  var token = VI.getToken();
  var navegandoInternamente = false;
  var archivoMp4 = null;
  var imagenBase = null;
  var imagenBaseDataUrl = "";
  var imagenResultado = null;
  var vertices = [];
  var modoCerco = "INACTIVO"; // "INACTIVO" | "DIBUJANDO" | "CERRADO" | "EDITANDO"
  var arrastrandoIdx = null;
  var evaluando = false;
  var ultimaEvaluacion = null;
  var usuarioActual = "";
  var estadoRestaurado = false;

  var inputMp4 = VI.byId("eval-input-mp4");
  var campoNombre = VI.byId("eval-nombre-archivo");
  var btnSeleccionar = VI.byId("btn-seleccionar-mp4");
  var pillEstado = VI.byId("eval-estado-pill");
  var nodoError = VI.byId("eval-error");
  var badgeCerco = VI.byId("eval-cerco-badge");
  var placeholder = VI.byId("eval-placeholder");
  var evalStage = VI.byId("eval-stage");
  var btnAbrirGuia = VI.byId("btn-abrir-guia");
  var canvas = VI.byId("eval-canvas");
  var ctx = canvas ? canvas.getContext("2d") : null;
  var guiaCtrl = window.VIGuia
    ? window.VIGuia.crearGuiaContextual("evaluacion", {
      btnToggle: btnAbrirGuia,
      onPersistirCompletada: persistirGuiaCompletada
    })
    : null;
  var hintCerco = VI.byId("eval-cerco-hint");
  var btnDibujar = VI.byId("btn-dibujar-cerco");
  var btnCerrar = VI.byId("btn-cerrar-cerco");
  var btnEditar = VI.byId("btn-editar-cerco");
  var btnLimpiar = VI.byId("btn-limpiar-cerco");
  var btnEjecutar = VI.byId("btn-ejecutar-comparativa");
  var btnDescargarJson = VI.byId("btn-descargar-json");
  var inputGtPositivos = VI.byId("gt-positivos");
  var inputGtNegativos = VI.byId("gt-negativos");
  var tabMonitoreo = VI.byId("tab-monitoreo");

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

  function claveGuiaEvaluacion(usuario) {
    return "vi_guia_eval_completada_" + (usuario || "default");
  }

  function yaCompletoGuiaEvaluacion(usuario) {
    try { return window.localStorage.getItem(claveGuiaEvaluacion(usuario)) === "1"; } catch (e) { return false; }
  }

  function marcarGuiaEvaluacionLocal(usuario) {
    try { window.localStorage.setItem(claveGuiaEvaluacion(usuario), "1"); } catch (e) { /* ignorado */ }
  }

  function persistirGuiaCompletada() {
    if (usuarioActual) { marcarGuiaEvaluacionLocal(usuarioActual); }
    var current = VI.getToken();
    if (!current) { return; }
    fetch("/api/auth/guia-completada", {
      method: "POST",
      headers: { "Authorization": "Bearer " + current },
      keepalive: true
    }).catch(function () { /* Tolerancia ante desconexión */ });
  }

  function abrirDbEstado(cb) {
    if (!window.indexedDB) { return; }
    try {
      var req = window.indexedDB.open("vi_evaluacion_state", 1);
      req.onupgradeneeded = function (ev) {
        var db = ev.target.result;
        if (!db.objectStoreNames.contains("estado")) {
          db.createObjectStore("estado");
        }
      };
      req.onsuccess = function (ev) { cb(ev.target.result); };
    } catch (e) { /* almacenamiento local no disponible */ }
  }

  function guardarEstadoEvaluacion() {
    if (!archivoMp4 || !imagenBaseDataUrl) { return; }
    abrirDbEstado(function (db) {
      try {
        var tx = db.transaction("estado", "readwrite");
        tx.objectStore("estado").put({
          usuario: usuarioActual || "",
          archivoMp4: archivoMp4,
          nombreArchivo: archivoMp4.name || "video.mp4",
          imagenBaseDataUrl: imagenBaseDataUrl,
          videoWidth: canvas ? canvas.width : 640,
          videoHeight: canvas ? canvas.height : 400,
          vertices: vertices.slice(),
          modoCerco: modoCerco === "EDITANDO" ? "CERRADO" : modoCerco,
          ultimaEvaluacion: ultimaEvaluacion || null
        }, "activo");
      } catch (e) { /* ignorado */ }
      db.close();
    });
  }

  function restaurarEstadoEvaluacion(usuario) {
    if (estadoRestaurado || archivoMp4) { return; }
    estadoRestaurado = true;
    abrirDbEstado(function (db) {
      try {
        var tx = db.transaction("estado", "readonly");
        var getReq = tx.objectStore("estado").get("activo");
        getReq.onsuccess = function () {
          var saved = getReq.result;
          db.close();
          if (!saved || !saved.archivoMp4 || !saved.imagenBaseDataUrl) { return; }
          if (saved.usuario && usuario && saved.usuario !== usuario) { return; }

          var fileRestaurado = saved.archivoMp4;
          if (!fileRestaurado.name && saved.nombreArchivo) {
            try {
              fileRestaurado = new File([fileRestaurado], saved.nombreArchivo, { type: "video/mp4" });
            } catch (err) {
              fileRestaurado.name = saved.nombreArchivo;
            }
          }

          var img = new Image();
          img.onload = function () {
            archivoMp4 = fileRestaurado;
            imagenBase = img;
            imagenBaseDataUrl = saved.imagenBaseDataUrl;
            imagenResultado = null;
            vertices = Array.isArray(saved.vertices) ? saved.vertices : [];
            modoCerco = saved.modoCerco || "INACTIVO";
            arrastrandoIdx = null;

            if (canvas) {
              canvas.width = saved.videoWidth || img.naturalWidth || 640;
              canvas.height = saved.videoHeight || img.naturalHeight || 400;
            }
            if (placeholder) { placeholder.classList.add("hidden"); }
            if (campoNombre) { campoNombre.value = fileRestaurado.name || saved.nombreArchivo || ""; }
            if (btnSeleccionar) {
              btnSeleccionar.textContent = "Cambiar Video .MP4";
              btnSeleccionar.className = "btn btn-secondary";
            }
            if (pillEstado) {
              pillEstado.textContent = "Video cargado (100 %)";
              pillEstado.className = "badge-pill";
            }
            if (saved.ultimaEvaluacion) {
              poblarResultados(saved.ultimaEvaluacion, true);
            } else {
              reiniciarTablaMetricas();
              if (cercoEstaCerrado()) {
                var areaPct = calcularAreaShoelace(vertices);
                setCelda("res-area-cerco", areaPct.toFixed(1) + " %");
                if (hintCerco) {
                  hintCerco.textContent = "Cerco restaurado (" + vertices.length + " vértices, " + areaPct.toFixed(1) + " %). Listo para ejecutar comparativa dual.";
                }
              } else if (hintCerco) {
                hintCerco.textContent = modoCerco === "DIBUJANDO"
                  ? "Continúe marcando entre 4 y 6 vértices sobre el fotograma."
                  : "Video restaurado. Presione Dibujar Cerco para trazar de 4 a 6 vértices.";
              }
            }
            actualizarControles();
            renderizarEscena();
          };
          img.src = saved.imagenBaseDataUrl;
        };
      } catch (e) { db.close(); }
    });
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
        restaurarEstadoEvaluacion(data.usuario);
      }
      if (data && guiaCtrl && (data.mostrar_guia === true || !yaCompletoGuiaEvaluacion(data.usuario))) {
        guiaCtrl.habilitarAutomatica(data.usuario);
      }
    })
    .catch(function () { /* Tolerancia ante intermitencia de red */ });

  function mostrarError(msg) {
    if (!nodoError) { return; }
    nodoError.textContent = msg || "";
    nodoError.hidden = !msg;
  }

  function calcularAreaShoelace(pts) {
    if (!pts || pts.length < 4) { return 0.0; }
    var suma = 0.0;
    for (var i = 0; i < pts.length; i++) {
      var j = (i + 1) % pts.length;
      suma += (pts[i].x * pts[j].y) - (pts[j].x * pts[i].y);
    }
    return Math.abs(suma) * 50.0;
  }

  function setCelda(id, texto) {
    var el = VI.byId(id);
    if (el) { el.textContent = texto; }
  }

  function reiniciarTablaMetricas() {
    var ids = [
      "res-fps-cerco", "res-fps-completa",
      "res-ms-cerco", "res-ms-completa",
      "res-area-cerco", "res-area-completa",
      "res-cpu-cerco", "res-cpu-completa",
      "res-ram-cerco", "res-ram-completa",
      "res-gpu-cerco", "res-gpu-completa",
      "res-bw-cerco", "res-bw-completa",
      "res-conteo-cerco", "res-conteo-completa",
      "res-prec-cerco", "res-prec-completa",
      "res-rec-cerco", "res-rec-completa",
      "res-f1-cerco", "res-f1-completa",
      "res-acc-cerco", "res-acc-completa"
    ];
    ids.forEach(function (id) { setCelda(id, "--"); });
  }

  function cercoEstaCerrado() {
    return (modoCerco === "CERRADO" || modoCerco === "EDITANDO") && vertices.length >= 4;
  }

  function actualizarGuiaEvaluacion(tieneVideo) {
    if (!guiaCtrl) { return; }
    if (evaluando || ultimaEvaluacion) {
      guiaCtrl.mostrar(null);
      guiaCtrl.completar();
      return;
    }
    if (!tieneVideo) {
      guiaCtrl.mostrar({
        objetivo: btnSeleccionar,
        etiquetaPaso: "Paso 1 de 5",
        titulo: "Cargue un video de prueba",
        texto: "Presione Seleccionar Video .MP4 para extraer el fotograma base."
      });
      return;
    }
    if (modoCerco === "INACTIVO") {
      guiaCtrl.mostrar({
        objetivo: btnDibujar,
        etiquetaPaso: "Paso 2 de 5",
        titulo: "Trace el cerco virtual",
        texto: "Presione Dibujar Cerco para delimitar la zona de evaluación sobre el fotograma."
      });
      return;
    }
    if (modoCerco === "DIBUJANDO" && vertices.length < 4) {
      guiaCtrl.mostrar({
        objetivo: evalStage || canvas,
        posicion: "dentro-arriba",
        etiquetaPaso: "Paso 3 de 5",
        titulo: "Marque de 4 a 6 puntos sobre el fotograma",
        texto: "Haga clic sobre el fotograma para definir el perímetro. Lleva " + vertices.length + " de 4 vértices mínimos."
      });
      return;
    }
    if (modoCerco === "DIBUJANDO" && vertices.length >= 4) {
      guiaCtrl.mostrar({
        objetivo: btnCerrar,
        etiquetaPaso: "Paso 4 de 5",
        titulo: "Cierre el cerco virtual",
        texto: "Presione Cerrar Cerco para habilitar la edición y la comparativa."
      });
      return;
    }
    if (modoCerco === "EDITANDO") {
      guiaCtrl.mostrar({
        objetivo: evalStage || canvas,
        posicion: "dentro-arriba",
        etiquetaPaso: "Modo edición",
        titulo: "Reajuste los vértices del cerco",
        texto: "Arrastre los vértices para ajustar el cerco y presione Finalizar al terminar."
      });
      return;
    }
    guiaCtrl.mostrar({
      objetivo: btnEjecutar,
      etiquetaPaso: "Paso 5 de 5",
      titulo: "Ejecute la comparativa dual",
      texto: "Presione Ejecutar Comparativa Dual para comparar Con Cerco frente a Escena Completa."
    });
  }

  if (btnAbrirGuia && guiaCtrl) {
    btnAbrirGuia.addEventListener("click", function () {
      guiaCtrl.alternarManual({
        objetivo: btnEditar || btnDescargarJson || btnSeleccionar,
        etiquetaPaso: "Evaluación completada",
        titulo: "Resultados listos para exportar",
        texto: "Descargue el archivo .json, edite el cerco para repetir la comparativa o cargue otro video .mp4."
      });
    });
  }

  function actualizarControles() {
    var tieneVideo = Boolean(archivoMp4 && imagenBase);
    var cerrado = cercoEstaCerrado();

    if (btnSeleccionar) {
      btnSeleccionar.classList.toggle("btn-primary", !tieneVideo);
      btnSeleccionar.classList.toggle("btn-secondary", tieneVideo);
    }
    if (btnDibujar) {
      btnDibujar.disabled = !tieneVideo || evaluando || modoCerco === "DIBUJANDO" || cerrado;
      btnDibujar.classList.toggle("btn-primary", tieneVideo && modoCerco === "INACTIVO" && !evaluando);
      btnDibujar.classList.toggle("btn-secondary", !(tieneVideo && modoCerco === "INACTIVO" && !evaluando));
    }
    if (btnCerrar) {
      var puedeCerrar = tieneVideo && modoCerco === "DIBUJANDO" && vertices.length >= 4 && !evaluando;
      btnCerrar.disabled = !puedeCerrar;
      btnCerrar.classList.toggle("btn-primary", puedeCerrar);
      btnCerrar.classList.toggle("btn-secondary", !puedeCerrar);
    }
    if (btnEditar) {
      btnEditar.disabled = !tieneVideo || !cerrado || evaluando;
      btnEditar.setAttribute("aria-pressed", modoCerco === "EDITANDO" ? "true" : "false");
      var spanEditar = btnEditar.querySelector("span");
      var textoEditar = modoCerco === "EDITANDO" ? "Finalizar" : "Editar Cerco";
      if (spanEditar) { spanEditar.textContent = textoEditar; } else { btnEditar.textContent = textoEditar; }
    }
    if (btnLimpiar) {
      btnLimpiar.disabled = !tieneVideo || evaluando || (vertices.length === 0 && !ultimaEvaluacion);
    }
    if (btnEjecutar) {
      btnEjecutar.disabled = !tieneVideo || !cerrado || evaluando || modoCerco === "EDITANDO";
      var ejecutarEsSiguiente = tieneVideo && modoCerco === "CERRADO" && !ultimaEvaluacion && !evaluando;
      btnEjecutar.classList.toggle("btn-primary", ejecutarEsSiguiente);
      btnEjecutar.classList.toggle("btn-secondary", !ejecutarEsSiguiente);
      if (window.VI && window.VI.setTooltip) {
        var razonEval = evaluando
          ? "Evaluación comparativa en curso."
          : (!tieneVideo
            ? "Cargue un video .mp4 para habilitar la comparativa dual."
            : (modoCerco === "EDITANDO"
              ? "Finalice la edición del cerco para ejecutar la comparativa dual."
              : "Cierre un cerco virtual de 4 a 6 vértices sobre el fotograma para continuar."));
        window.VI.setTooltip(btnEjecutar, razonEval, true);
      }
    }
    if (btnDescargarJson) {
      btnDescargarJson.disabled = !ultimaEvaluacion || evaluando;
      var descargarEsSiguiente = Boolean(ultimaEvaluacion) && !evaluando;
      btnDescargarJson.classList.toggle("btn-primary", descargarEsSiguiente);
      btnDescargarJson.classList.toggle("btn-secondary", !descargarEsSiguiente);
    }
    if (badgeCerco) {
      badgeCerco.textContent = tieneVideo
        ? ("Vértices: " + vertices.length + " / 6 (Mín. 4)")
        : "Sin video";
    }
    if (canvas) {
      if (!tieneVideo) {
        canvas.className = "eval-canvas hidden";
      } else if (modoCerco === "EDITANDO") {
        canvas.className = arrastrandoIdx !== null
          ? "eval-canvas eval-canvas-dragging"
          : "eval-canvas eval-canvas-editing";
      } else if (modoCerco === "DIBUJANDO") {
        canvas.className = "eval-canvas";
      } else {
        canvas.className = "eval-canvas eval-canvas-closed";
      }
    }
    actualizarGuiaEvaluacion(tieneVideo);
  }

  function renderizarEscena() {
    if (!ctx || !canvas || !imagenBase) { return; }
    var w = canvas.width;
    var h = canvas.height;
    ctx.clearRect(0, 0, w, h);

    if (imagenResultado) {
      ctx.drawImage(imagenResultado, 0, 0, w, h);
      return;
    }

    ctx.drawImage(imagenBase, 0, 0, w, h);
    if (vertices.length === 0) { return; }

    ctx.beginPath();
    ctx.moveTo(vertices[0].x * w, vertices[0].y * h);
    for (var i = 1; i < vertices.length; i++) {
      ctx.lineTo(vertices[i].x * w, vertices[i].y * h);
    }
    if (cercoEstaCerrado()) {
      ctx.closePath();
      ctx.fillStyle = modoCerco === "EDITANDO"
        ? "rgba(245, 78, 0, 0.16)"
        : "rgba(31, 138, 101, 0.18)";
      ctx.fill();
    }
    ctx.strokeStyle = modoCerco === "EDITANDO"
      ? "#f54e00"
      : (cercoEstaCerrado() ? "#1f8a65" : "#26251e");
    ctx.lineWidth = 2.5;
    ctx.stroke();

    for (var k = 0; k < vertices.length; k++) {
      var vx = vertices[k].x * w;
      var vy = vertices[k].y * h;
      var esCierre = (k === 0 && modoCerco === "DIBUJANDO" && vertices.length >= 4);
      var radio = modoCerco === "EDITANDO" ? 7 : 5;
      ctx.beginPath();
      ctx.arc(vx, vy, radio, 0, Math.PI * 2);
      ctx.fillStyle = "#ffffff";
      ctx.fill();
      ctx.strokeStyle = (esCierre || modoCerco === "EDITANDO") ? "#f54e00" : "#26251e";
      ctx.lineWidth = (esCierre || modoCerco === "EDITANDO") ? 3 : 2;
      ctx.stroke();
      ctx.fillStyle = "#26251e";
      ctx.font = "bold 11px monospace";
      ctx.fillText("V" + (k + 1), vx + 8, vy - 6);
    }
  }

  function iniciarDibujoCerco() {
    if (!imagenBase || evaluando) { return; }
    modoCerco = "DIBUJANDO";
    arrastrandoIdx = null;
    vertices = [];
    imagenResultado = null;
    ultimaEvaluacion = null;
    if (hintCerco) {
      hintCerco.textContent = "Haga clic sobre el fotograma para marcar entre 4 y 6 vértices (Backspace deshace).";
    }
    actualizarControles();
    renderizarEscena();
    guardarEstadoEvaluacion();
  }

  function cerrarCercoEvaluacion() {
    if (vertices.length < 4) {
      if (hintCerco) { hintCerco.textContent = "Marque al menos 4 vértices sobre el fotograma para cerrar el cerco."; }
      return;
    }
    modoCerco = "CERRADO";
    arrastrandoIdx = null;
    var areaPct = calcularAreaShoelace(vertices);
    setCelda("res-area-cerco", areaPct.toFixed(1) + " %");
    if (hintCerco) {
      hintCerco.textContent = "Cerco cerrado (" + vertices.length + " vértices, " + areaPct.toFixed(1) + " %). Puede editar vértices o ejecutar la comparativa dual.";
    }
    actualizarControles();
    renderizarEscena();
    guardarEstadoEvaluacion();
  }

  function alternarEdicionCerco() {
    if (!imagenBase || !cercoEstaCerrado() || evaluando) { return; }
    if (modoCerco === "EDITANDO") {
      modoCerco = "CERRADO";
      arrastrandoIdx = null;
      var areaPct = calcularAreaShoelace(vertices);
      setCelda("res-area-cerco", areaPct.toFixed(1) + " %");
      if (hintCerco) {
        hintCerco.textContent = "Edición finalizada (" + vertices.length + " vértices, " + areaPct.toFixed(1) + " %). Listo para ejecutar comparativa dual.";
      }
    } else {
      modoCerco = "EDITANDO";
      imagenResultado = null;
      ultimaEvaluacion = null;
      if (hintCerco) {
        hintCerco.textContent = "Arrastre cualquier vértice para reajustar el cerco y presione Finalizar.";
      }
    }
    actualizarControles();
    renderizarEscena();
    guardarEstadoEvaluacion();
  }

  function limpiarCerco() {
    vertices = [];
    modoCerco = "INACTIVO";
    arrastrandoIdx = null;
    imagenResultado = null;
    ultimaEvaluacion = null;
    reiniciarTablaMetricas();
    if (pillEstado && archivoMp4) {
      pillEstado.textContent = "Video cargado (100 %)";
      pillEstado.className = "badge-pill";
    }
    if (hintCerco && archivoMp4) {
      hintCerco.textContent = "Cerco limpiado. Presione Dibujar Cerco para trazar uno nuevo de 4 a 6 vértices.";
    }
    actualizarControles();
    renderizarEscena();
    guardarEstadoEvaluacion();
  }

  function cargarPrimerFotogramaMp4(file) {
    mostrarError("");
    if (!file || !file.name.toLowerCase().endsWith(".mp4")) {
      mostrarError("Formato no compatible. Seleccione exclusivamente un archivo de video con extensión .mp4.");
      return;
    }

    var blobUrl = URL.createObjectURL(file);
    var videoTemp = document.createElement("video");
    videoTemp.muted = true;
    videoTemp.playsInline = true;
    videoTemp.preload = "auto";
    videoTemp.src = blobUrl;

    videoTemp.addEventListener("loadeddata", function () {
      var vw = videoTemp.videoWidth || 640;
      var vh = videoTemp.videoHeight || 400;
      var snap = document.createElement("canvas");
      snap.width = vw;
      snap.height = vh;
      snap.getContext("2d").drawImage(videoTemp, 0, 0, vw, vh);

      var frameDataUrl = snap.toDataURL("image/jpeg", 0.9);
      var img = new Image();
      img.onload = function () {
        URL.revokeObjectURL(blobUrl);
        archivoMp4 = file;
        imagenBase = img;
        imagenBaseDataUrl = frameDataUrl;
        imagenResultado = null;
        ultimaEvaluacion = null;
        vertices = [];
        modoCerco = "INACTIVO";
        arrastrandoIdx = null;

        if (canvas) {
          canvas.width = vw;
          canvas.height = vh;
        }
        if (placeholder) { placeholder.classList.add("hidden"); }
        if (campoNombre) { campoNombre.value = file.name; }
        if (btnSeleccionar) {
          btnSeleccionar.textContent = "Cambiar Video .MP4";
          btnSeleccionar.className = "btn btn-secondary";
        }
        if (pillEstado) {
          pillEstado.textContent = "Video cargado (100 %)";
          pillEstado.className = "badge-pill";
        }
        reiniciarTablaMetricas();
        if (hintCerco) {
          hintCerco.textContent = "Video cargado. Presione Dibujar Cerco para trazar de 4 a 6 vértices sobre el fotograma.";
        }
        actualizarControles();
        renderizarEscena();
        guardarEstadoEvaluacion();
      };
      img.src = frameDataUrl;
    }, { once: true });

    videoTemp.addEventListener("error", function () {
      URL.revokeObjectURL(blobUrl);
      mostrarError("No se pudo leer el primer fotograma del video .mp4. Verifique que el archivo no esté dañado y use codificación MP4 estándar.");
    }, { once: true });
  }

  function poblarResultados(data, desdeRestauracion) {
    ultimaEvaluacion = data;
    setCelda("res-fps-cerco", Number(data.fps_con_cerco).toFixed(1) + " FPS");
    setCelda("res-fps-completa", Number(data.fps_escena_completa).toFixed(1) + " FPS");
    setCelda("res-ms-cerco", Number(data.inferencia_ms_con_cerco).toFixed(1) + " ms");
    setCelda("res-ms-completa", Number(data.inferencia_ms_escena_completa).toFixed(1) + " ms");
    setCelda("res-area-cerco", Number(data.porcentaje_area_cerco).toFixed(1) + " %");
    setCelda("res-area-completa", "100.0 %");
    setCelda("res-cpu-cerco", Number(data.cpu_pct_con_cerco).toFixed(1) + " %");
    setCelda("res-cpu-completa", Number(data.cpu_pct_escena_completa).toFixed(1) + " %");
    setCelda("res-ram-cerco", Number(data.ram_mb_con_cerco).toFixed(0) + " MB");
    setCelda("res-ram-completa", Number(data.ram_mb_escena_completa).toFixed(0) + " MB");
    setCelda("res-gpu-cerco", Number(data.gpu_pct_con_cerco).toFixed(1) + " %");
    setCelda("res-gpu-completa", Number(data.gpu_pct_escena_completa).toFixed(1) + " %");
    setCelda("res-bw-cerco", Number(data.ancho_banda_kbs_con_cerco).toFixed(1) + " KB/s");
    setCelda("res-bw-completa", Number(data.ancho_banda_kbs_escena_completa).toFixed(1) + " KB/s");
    setCelda("res-conteo-cerco", data.detecciones_con_cerco + " / " + data.alertas_con_cerco);
    setCelda("res-conteo-completa", data.detecciones_escena_completa + " / " + data.alertas_escena_completa);
    setCelda("res-prec-cerco", Number(data.precision_con_cerco || 0).toFixed(4));
    setCelda("res-prec-completa", Number(data.precision_escena_completa || 0).toFixed(4));
    setCelda("res-rec-cerco", Number(data.sensibilidad_con_cerco || 0).toFixed(4));
    setCelda("res-rec-completa", Number(data.sensibilidad_escena_completa || 0).toFixed(4));
    setCelda("res-f1-cerco", Number(data.f1_score_con_cerco || 0).toFixed(4));
    setCelda("res-f1-completa", Number(data.f1_score_escena_completa || 0).toFixed(4));
    setCelda("res-acc-cerco", Number(data.exactitud_con_cerco || 0).toFixed(4));
    setCelda("res-acc-completa", Number(data.exactitud_escena_completa || 0).toFixed(4));

    if (pillEstado) {
      pillEstado.textContent = "Comparativa completada";
      pillEstado.className = "badge-pill badge-pill-done";
    }
    if (hintCerco) {
      hintCerco.textContent = "Comparativa dual guardada en MongoDB (" + data.cuadros_procesados + " cuadros procesados).";
    }

    if (data.preview_anotado_jpg) {
      var imgRes = new Image();
      imgRes.onload = function () {
        imagenResultado = imgRes;
        renderizarEscena();
      };
      imgRes.src = data.preview_anotado_jpg;
    }
    if (!desdeRestauracion) { guardarEstadoEvaluacion(); }
  }

  function ejecutarComparativaDual() {
    if (!archivoMp4 || !cercoEstaCerrado() || modoCerco === "EDITANDO" || evaluando) { return; }
    mostrarError("");
    evaluando = true;
    if (pillEstado) {
      pillEstado.textContent = "Procesando comparativa...";
      pillEstado.className = "badge-pill";
    }
    if (hintCerco) {
      hintCerco.textContent = "Analizando el video en modo comparativo (Con Cerco y Escena Completa)...";
    }
    if (btnEjecutar) { btnEjecutar.setAttribute("aria-busy", "true"); }
    actualizarControles();

    var posReales = Math.max(0, parseInt(inputGtPositivos ? inputGtPositivos.value : "0", 10) || 0);
    var negReales = Math.max(0, parseInt(inputGtNegativos ? inputGtNegativos.value : "0", 10) || 0);

    var formData = new FormData();
    formData.append("video", archivoMp4, archivoMp4.name);
    formData.append("vertices", JSON.stringify(vertices));
    formData.append("positivos_reales", String(posReales));
    formData.append("negativos_reales", String(negReales));

    fetch("/api/evaluacion/mp4", {
      method: "POST",
      headers: { "Authorization": "Bearer " + token },
      body: formData
    })
      .then(function (res) {
        return res.json().then(function (body) {
          if (!res.ok) {
            throw new Error(body.detail || "No se pudo completar la evaluación del video .mp4.");
          }
          return body;
        });
      })
      .then(function (data) {
        evaluando = false;
        if (btnEjecutar) { btnEjecutar.removeAttribute("aria-busy"); }
        poblarResultados(data);
        actualizarControles();
      })
      .catch(function (err) {
        evaluando = false;
        if (btnEjecutar) { btnEjecutar.removeAttribute("aria-busy"); }
        if (pillEstado) {
          pillEstado.textContent = "Error en evaluación";
          pillEstado.className = "badge-pill badge-pill-error";
        }
        mostrarError(err.message || "Error al ejecutar la comparativa dual.");
        actualizarControles();
      });
  }

  function descargarReporteJson() {
    if (!ultimaEvaluacion) { return; }
    var copia = Object.assign({}, ultimaEvaluacion);
    delete copia.preview_anotado_jpg;
    var jsonTexto = JSON.stringify(copia, null, 2);
    var blob = new Blob([jsonTexto], { type: "application/json;charset=utf-8" });
    var url = URL.createObjectURL(blob);
    var baseNombre = (ultimaEvaluacion.nombre_video || "evaluacion").replace(/\.mp4$/i, "");
    var fechaSlug = (ultimaEvaluacion.fecha || "").replace(/\//g, "-") || "reporte";
    var a = document.createElement("a");
    a.href = url;
    a.download = "evaluacion_" + baseNombre + "_" + fechaSlug + ".json";
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
  }

  if (btnSeleccionar && inputMp4) {
    btnSeleccionar.addEventListener("click", function () { inputMp4.click(); });
    inputMp4.addEventListener("change", function () {
      if (inputMp4.files && inputMp4.files[0]) {
        cargarPrimerFotogramaMp4(inputMp4.files[0]);
        inputMp4.value = "";
      }
    });
  }

  function obtenerCoordenadaNormalizada(ev) {
    var rect = canvas.getBoundingClientRect();
    var scale = Math.min(rect.width / canvas.width, rect.height / canvas.height);
    var drawW = canvas.width * scale;
    var drawH = canvas.height * scale;
    var offsetX = rect.left + (rect.width - drawW) / 2;
    var offsetY = rect.top + (rect.height - drawH) / 2;
    return {
      x: Math.max(0.0, Math.min(1.0, (ev.clientX - offsetX) / drawW)),
      y: Math.max(0.0, Math.min(1.0, (ev.clientY - offsetY) / drawH))
    };
  }

  function encontrarVerticeCercano(pt) {
    var mejorIdx = -1;
    var menorDist = 26;
    for (var i = 0; i < vertices.length; i++) {
      var d = Math.hypot((pt.x - vertices[i].x) * canvas.width, (pt.y - vertices[i].y) * canvas.height);
      if (d <= menorDist) {
        menorDist = d;
        mejorIdx = i;
      }
    }
    return mejorIdx;
  }

  if (canvas) {
    canvas.addEventListener("click", function (ev) {
      if (!imagenBase || modoCerco !== "DIBUJANDO" || evaluando) { return; }
      var pt = obtenerCoordenadaNormalizada(ev);

      if (vertices.length >= 4) {
        var distV1 = Math.hypot((pt.x - vertices[0].x) * canvas.width, (pt.y - vertices[0].y) * canvas.height);
        if (distV1 <= 24) {
          cerrarCercoEvaluacion();
          return;
        }
      }
      if (vertices.length >= 6) { return; }

      vertices.push(pt);
      if (vertices.length === 6) {
        cerrarCercoEvaluacion();
        return;
      }
      if (hintCerco) {
        hintCerco.textContent = vertices.length >= 4
          ? "Presione Cerrar Cerco, Enter o haga clic en V1 para cerrar (máximo 6 vértices)."
          : ("Vértice " + vertices.length + " colocado (mínimo 4).");
      }
      actualizarControles();
      renderizarEscena();
      guardarEstadoEvaluacion();
    });

    canvas.addEventListener("pointerdown", function (ev) {
      if (!imagenBase || modoCerco !== "EDITANDO" || evaluando) { return; }
      var pt = obtenerCoordenadaNormalizada(ev);
      var idx = encontrarVerticeCercano(pt);
      if (idx === -1) { return; }
      arrastrandoIdx = idx;
      if (canvas.setPointerCapture) { canvas.setPointerCapture(ev.pointerId); }
      actualizarControles();
    });

    canvas.addEventListener("pointermove", function (ev) {
      if (arrastrandoIdx === null || modoCerco !== "EDITANDO") { return; }
      var pt = obtenerCoordenadaNormalizada(ev);
      vertices[arrastrandoIdx] = pt;
      setCelda("res-area-cerco", calcularAreaShoelace(vertices).toFixed(1) + " %");
      renderizarEscena();
    });

    function finalizarArrastreVertice(ev) {
      if (arrastrandoIdx === null) { return; }
      if (canvas.releasePointerCapture && ev && ev.pointerId !== undefined) {
        try { canvas.releasePointerCapture(ev.pointerId); } catch (e) { /* ignorado */ }
      }
      arrastrandoIdx = null;
      actualizarControles();
      renderizarEscena();
      guardarEstadoEvaluacion();
    }

    canvas.addEventListener("pointerup", finalizarArrastreVertice);
    canvas.addEventListener("pointercancel", finalizarArrastreVertice);

    canvas.addEventListener("keydown", function (ev) {
      if (!imagenBase || modoCerco !== "DIBUJANDO" || evaluando) { return; }
      if ((ev.key === "Backspace" || ev.key === "Delete") && vertices.length > 0) {
        ev.preventDefault();
        vertices.pop();
        if (hintCerco) {
          hintCerco.textContent = vertices.length > 0
            ? ("Último vértice deshecho. Quedan " + vertices.length + " de 6 vértices.")
            : "Haga clic sobre el fotograma para trazar de 4 a 6 vértices.";
        }
        actualizarControles();
        renderizarEscena();
        guardarEstadoEvaluacion();
      } else if (ev.key === "Enter" && vertices.length >= 4) {
        ev.preventDefault();
        cerrarCercoEvaluacion();
      }
    });
  }

  if (btnDibujar) { btnDibujar.addEventListener("click", iniciarDibujoCerco); }
  if (btnCerrar) { btnCerrar.addEventListener("click", cerrarCercoEvaluacion); }
  if (btnEditar) { btnEditar.addEventListener("click", alternarEdicionCerco); }
  if (btnLimpiar) { btnLimpiar.addEventListener("click", limpiarCerco); }
  if (btnEjecutar) { btnEjecutar.addEventListener("click", ejecutarComparativaDual); }
  if (btnDescargarJson) { btnDescargarJson.addEventListener("click", descargarReporteJson); }

  if (tabMonitoreo) {
    tabMonitoreo.addEventListener("click", function () {
      navegandoInternamente = true;
      window.location.href = "/monitoreo";
    });
  }

  var tabHistorial = VI.byId("tab-historial");
  if (tabHistorial) {
    tabHistorial.addEventListener("click", function () {
      navegandoInternamente = true;
      window.location.href = "/historial";
    });
  }

  window.addEventListener("pagehide", function () {
    if (navegandoInternamente) { return; }
    var current = VI.getToken();
    if (current) {
      releaseSession(current);
      VI.clearToken();
    }
  });

  VI.byId("logout-button").addEventListener("click", function () {
    navegandoInternamente = true;
    var current = VI.getToken();
    VI.clearToken();
    if (!current) { window.location.replace("/login"); return; }
    releaseSession(current)
      .catch(function () { /* Expiración en servidor */ })
      .then(function () { window.location.replace("/login"); });
  });

  actualizarControles();
})();
