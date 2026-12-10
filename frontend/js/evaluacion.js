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
  var imagenResultado = null;
  var vertices = [];
  var cercoCerrado = false;
  var evaluando = false;
  var ultimaEvaluacion = null;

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

  function persistirGuiaCompletada() {
    var current = VI.getToken();
    if (!current) { return; }
    fetch("/api/auth/guia-completada", {
      method: "POST",
      headers: { "Authorization": "Bearer " + current },
      keepalive: true
    }).catch(function () { /* Tolerancia ante desconexión */ });
  }

  fetch("/api/auth/verificar", { headers: { "Authorization": "Bearer " + token } })
    .then(function (res) {
      if (!res.ok) { goToLogin(); return null; }
      return res.json().catch(function () { return null; });
    })
    .then(function (data) {
      if (data && data.mostrar_guia === true && guiaCtrl) {
        guiaCtrl.habilitarAutomatica();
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
        etiquetaPaso: "Paso 1 de 3",
        titulo: "Cargue un video de prueba",
        texto: "Seleccione un archivo .mp4 para extraer el fotograma base."
      });
      return;
    }
    if (!cercoCerrado) {
      var textoTrazo = vertices.length < 4
        ? ("Haga clic sobre el fotograma para marcar los vértices (" + vertices.length + " de 4 mínimos).")
        : "Haga clic cerca del punto 1 o presione Enter para cerrar el cerco.";
      guiaCtrl.mostrar({
        objetivo: evalStage || canvas,
        posicion: "dentro-arriba",
        etiquetaPaso: "Paso 2 de 3",
        titulo: vertices.length < 4 ? "Trace el cerco de evaluación" : "Cierre el cerco virtual",
        texto: textoTrazo
      });
      return;
    }
    guiaCtrl.mostrar({
      objetivo: btnEjecutar,
      etiquetaPaso: "Paso 3 de 3",
      titulo: "Ejecute la comparativa dual",
      texto: "Presione aquí para comparar el rendimiento Con Cerco frente a Escena Completa."
    });
  }

  if (btnAbrirGuia && guiaCtrl) {
    btnAbrirGuia.addEventListener("click", function () {
      guiaCtrl.alternarManual({
        objetivo: btnDescargarJson || btnSeleccionar,
        etiquetaPaso: "Evaluación completada",
        titulo: "Resultados listos para exportar",
        texto: "Puede descargar el archivo .json con las métricas o cargar un nuevo video .mp4."
      });
    });
  }

  function actualizarControles() {
    var tieneVideo = Boolean(archivoMp4 && imagenBase);
    if (btnSeleccionar) {
      btnSeleccionar.classList.toggle("btn-primary", !tieneVideo);
      btnSeleccionar.classList.toggle("btn-secondary", tieneVideo);
    }
    if (btnLimpiar) { btnLimpiar.disabled = !tieneVideo || evaluando || vertices.length === 0; }
    if (btnEjecutar) {
      btnEjecutar.disabled = !tieneVideo || !cercoCerrado || evaluando;
      var ejecutarEsSiguiente = tieneVideo && cercoCerrado && !ultimaEvaluacion && !evaluando;
      btnEjecutar.classList.toggle("btn-primary", ejecutarEsSiguiente);
      btnEjecutar.classList.toggle("btn-secondary", !ejecutarEsSiguiente);
      if (window.VI && window.VI.setTooltip) {
        var razonEval = evaluando
          ? "Evaluación comparativa en curso."
          : (!tieneVideo
            ? "Cargue un video .mp4 para habilitar la comparativa dual."
            : "Cierre un cerco virtual de 4 a 6 vértices sobre el fotograma para continuar.");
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
      canvas.className = tieneVideo
        ? (cercoCerrado ? "eval-canvas eval-canvas-closed" : "eval-canvas")
        : "eval-canvas hidden";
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
    if (cercoCerrado) {
      ctx.closePath();
      ctx.fillStyle = "rgba(31, 138, 101, 0.18)";
      ctx.fill();
    }
    ctx.strokeStyle = cercoCerrado ? "#1f8a65" : "#26251e";
    ctx.lineWidth = 2.5;
    ctx.stroke();

    for (var k = 0; k < vertices.length; k++) {
      var vx = vertices[k].x * w;
      var vy = vertices[k].y * h;
      var esCierre = (k === 0 && !cercoCerrado && vertices.length >= 4);
      ctx.beginPath();
      ctx.arc(vx, vy, 5, 0, Math.PI * 2);
      ctx.fillStyle = "#ffffff";
      ctx.fill();
      ctx.strokeStyle = esCierre ? "#f54e00" : "#26251e";
      ctx.lineWidth = esCierre ? 3 : 2;
      ctx.stroke();
      ctx.fillStyle = "#26251e";
      ctx.font = "bold 11px monospace";
      ctx.fillText("V" + (k + 1), vx + 8, vy - 6);
    }
  }

  function cerrarCercoEvaluacion() {
    if (vertices.length < 4) {
      if (hintCerco) { hintCerco.textContent = "Marque al menos 4 vértices sobre el fotograma para cerrar el cerco."; }
      return;
    }
    cercoCerrado = true;
    var areaPct = calcularAreaShoelace(vertices);
    setCelda("res-area-cerco", areaPct.toFixed(1) + " %");
    if (hintCerco) {
      hintCerco.textContent = "Cerco cerrado (" + vertices.length + " vértices, " + areaPct.toFixed(1) + " %). Listo para ejecutar comparativa dual.";
    }
    actualizarControles();
    renderizarEscena();
  }

  function limpiarCerco() {
    vertices = [];
    cercoCerrado = false;
    imagenResultado = null;
    ultimaEvaluacion = null;
    reiniciarTablaMetricas();
    if (pillEstado && archivoMp4) {
      pillEstado.textContent = "Video cargado (100 %)";
      pillEstado.className = "badge-pill";
    }
    if (hintCerco && archivoMp4) {
      hintCerco.textContent = "Haga clic sobre el primer fotograma para marcar entre 4 y 6 vértices.";
    }
    actualizarControles();
    renderizarEscena();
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

      var img = new Image();
      img.onload = function () {
        URL.revokeObjectURL(blobUrl);
        archivoMp4 = file;
        imagenBase = img;
        imagenResultado = null;
        ultimaEvaluacion = null;
        vertices = [];
        cercoCerrado = false;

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
          hintCerco.textContent = "Haga clic sobre el fotograma para trazar de 4 a 6 vértices (clic en V1 para cerrar con 4 o 5).";
        }
        actualizarControles();
        renderizarEscena();
      };
      img.src = snap.toDataURL("image/jpeg", 0.9);
    }, { once: true });

    videoTemp.addEventListener("error", function () {
      URL.revokeObjectURL(blobUrl);
      mostrarError("No se pudo leer el primer fotograma del video .mp4. Verifique que el archivo no esté dañado y use codificación MP4 estándar.");
    }, { once: true });
  }

  function poblarResultados(data) {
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
  }

  function ejecutarComparativaDual() {
    if (!archivoMp4 || !cercoCerrado || evaluando) { return; }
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

  if (canvas) {
    canvas.addEventListener("click", function (ev) {
      if (!imagenBase || cercoCerrado || evaluando) { return; }
      var rect = canvas.getBoundingClientRect();
      var pt = {
        x: Math.max(0.0, Math.min(1.0, (ev.clientX - rect.left) / rect.width)),
        y: Math.max(0.0, Math.min(1.0, (ev.clientY - rect.top) / rect.height))
      };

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
          ? "Haga clic en V1 para cerrar el cerco o marque hasta 6 vértices."
          : ("Vértice " + vertices.length + " colocado (mínimo 4).");
      }
      actualizarControles();
      renderizarEscena();
    });

    canvas.addEventListener("keydown", function (ev) {
      if (!imagenBase || cercoCerrado || evaluando) { return; }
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
      } else if (ev.key === "Enter" && vertices.length >= 4) {
        ev.preventDefault();
        cerrarCercoEvaluacion();
      }
    });
  }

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
