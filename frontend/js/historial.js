/* Pantalla 7 — Historial de Alertas y Reportes (US-10 / RF-16 / CP-08 / Figuras 14 y 15).
 * Consulta el historial autenticado en MongoDB local, filtra por motivo, despliega la
 * vista previa lateral .jpg, abre el Visor Modal Ampliado y exporta reportes en .JSON.
 */
(function () {
  "use strict";

  var token = VI.getToken();
  var navegandoInternamente = false;
  var alertasCargadas = [];
  var alertaSeleccionada = null;

  var selectMotivo = VI.byId("filtro-motivo");
  var btnAplicarFiltro = VI.byId("btn-aplicar-filtro");
  var btnExportarCsv = VI.byId("btn-exportar-csv");
  var btnExportarJson = VI.byId("btn-exportar-json");
  var nodoError = VI.byId("hist-error");
  var badgeTotal = VI.byId("hist-total-badge");
  var estadoVacioTabla = VI.byId("historial-vacio");
  var tablaWrap = VI.byId("historial-tabla-wrap");
  var tbody = VI.byId("historial-tbody");

  var previewVacio = VI.byId("preview-vacio");
  var previewContenido = VI.byId("preview-contenido");
  var previewImg = VI.byId("preview-imagen-jpg");
  var previewTrackId = VI.byId("preview-track-id");
  var previewMotivo = VI.byId("preview-motivo");
  var previewTiempo = VI.byId("preview-tiempo");
  var previewFechaHora = VI.byId("preview-fecha-hora");
  var btnAmpliar = VI.byId("btn-ampliar-captura");

  var tabMonitoreo = VI.byId("tab-monitoreo");
  var tabEvaluacion = VI.byId("tab-evaluacion");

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

  fetch("/api/auth/verificar", { headers: { "Authorization": "Bearer " + token } })
    .then(function (res) { if (!res.ok) { goToLogin(); } })
    .catch(function () { /* Intermitencia tolerada */ });

  var visorCtrl = window.VIAlertas.crearControladorAlertas({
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
    btnCerrar: VI.byId("visor-cerrar-btn"),
    btnCerrarX: VI.byId("visor-cerrar-x"),
    obtenerToken: function () { return token; }
  });

  function dosDigitos(v) {
    var txt = String(Math.floor(Math.max(0, Number(v) || 0)));
    return txt.length < 2 ? ("0" + txt) : txt;
  }

  function formatearFechaHoraLocal(alerta) {
    if (alerta && alerta.fecha_evento) {
      var d = new Date(alerta.fecha_evento);
      if (!Number.isNaN(d.getTime())) {
        var fecha = dosDigitos(d.getDate()) + "/" + dosDigitos(d.getMonth() + 1) + "/" + d.getFullYear();
        var hh = dosDigitos(d.getHours());
        var mm = dosDigitos(d.getMinutes());
        var ss = dosDigitos(d.getSeconds());
        return {
          tabla: fecha + " " + hh + ":" + mm,
          completa: fecha + " - " + hh + ":" + mm + ":" + ss
        };
      }
    }
    return {
      tabla: (alerta.fecha || "--/--/----") + " " + (alerta.hora ? alerta.hora.slice(0, 5) : "--:--"),
      completa: (alerta.fecha || "--/--/----") + " - " + (alerta.hora || "--:--:--")
    };
  }

  function formatearIdCorto(trackId) {
    return "ID #" + dosDigitos(trackId);
  }

  function mostrarError(msg) {
    if (!nodoError) { return; }
    nodoError.textContent = msg || "";
    nodoError.hidden = !msg;
  }

  function limpiarPreview() {
    alertaSeleccionada = null;
    if (previewVacio) { previewVacio.classList.remove("hidden"); }
    if (previewContenido) { previewContenido.classList.add("hidden"); }
  }

  function seleccionarAlerta(alerta, filaTr) {
    alertaSeleccionada = alerta;
    if (tbody) {
      var filas = tbody.querySelectorAll("tr");
      for (var i = 0; i < filas.length; i++) {
        filas[i].classList.remove("hist-row-selected");
      }
    }
    if (filaTr) { filaTr.classList.add("hist-row-selected"); }

    var fh = formatearFechaHoraLocal(alerta);
    if (previewImg) { previewImg.src = alerta.captura_jpg || ""; }
    if (previewTrackId) { previewTrackId.textContent = "Peatón " + formatearIdCorto(alerta.track_id); }
    if (previewMotivo) { previewMotivo.textContent = alerta.motivo_alerta || "Merodeo confirmado"; }
    if (previewTiempo) {
      previewTiempo.textContent = Number(alerta.tiempo_estancia_seg || 0).toFixed(1) + " segundos";
    }
    if (previewFechaHora) { previewFechaHora.textContent = fh.completa; }

    if (previewVacio) { previewVacio.classList.add("hidden"); }
    if (previewContenido) { previewContenido.classList.remove("hidden"); }
  }

  function renderizarTabla(alertas) {
    alertasCargadas = Array.isArray(alertas) ? alertas : [];
    if (badgeTotal) {
      badgeTotal.textContent = alertasCargadas.length + (alertasCargadas.length === 1 ? " evento" : " eventos");
    }
    limpiarPreview();

    if (!tbody) { return; }
    tbody.textContent = "";

    if (alertasCargadas.length === 0) {
      if (estadoVacioTabla) { estadoVacioTabla.classList.remove("hidden"); }
      if (tablaWrap) { tablaWrap.classList.add("hidden"); }
      return;
    }

    if (estadoVacioTabla) { estadoVacioTabla.classList.add("hidden"); }
    if (tablaWrap) { tablaWrap.classList.remove("hidden"); }

    alertasCargadas.forEach(function (alerta) {
      var tr = document.createElement("tr");
      var fh = formatearFechaHoraLocal(alerta);

      var tdFecha = document.createElement("td");
      tdFecha.className = "hist-cell-mono";
      tdFecha.textContent = fh.tabla;

      var tdId = document.createElement("td");
      tdId.className = "hist-cell-mono";
      tdId.textContent = formatearIdCorto(alerta.track_id);

      var tdMotivo = document.createElement("td");
      tdMotivo.textContent = alerta.motivo_alerta || "Merodeo confirmado";

      var tdEstancia = document.createElement("td");
      tdEstancia.className = "hist-cell-mono";
      tdEstancia.textContent = Number(alerta.tiempo_estancia_seg || 0).toFixed(1) + " s";

      var tdEvidencia = document.createElement("td");
      var btnVer = document.createElement("button");
      btnVer.type = "button";
      btnVer.className = "btn btn-secondary hist-btn-ver";
      btnVer.textContent = "Ver Captura";
      btnVer.addEventListener("click", function () {
        seleccionarAlerta(alerta, tr);
      });
      tdEvidencia.appendChild(btnVer);

      tr.appendChild(tdFecha);
      tr.appendChild(tdId);
      tr.appendChild(tdMotivo);
      tr.appendChild(tdEstancia);
      tr.appendChild(tdEvidencia);
      tbody.appendChild(tr);
    });
  }

  function cargarHistorial() {
    mostrarError("");
    var motivo = selectMotivo ? selectMotivo.value : "";
    var url = "/api/alertas" + (motivo ? ("?motivo=" + encodeURIComponent(motivo)) : "");

    fetch(url, { headers: { "Authorization": "Bearer " + token } })
      .then(function (res) {
        if (res.status === 401) { goToLogin(); throw new Error("Sesión expirada."); }
        if (!res.ok) { throw new Error("No se pudo cargar el historial de alertas."); }
        return res.json();
      })
      .then(function (data) {
        renderizarTabla(data.alertas || []);
      })
      .catch(function (err) {
        mostrarError(err.message || "Error al consultar el historial.");
      });
  }

  function exportarReporte(formato) {
    mostrarError("");
    var fmt = formato === "csv" ? "csv" : "json";
    var motivo = selectMotivo ? selectMotivo.value : "";
    var url = "/api/reportes/exportar?formato=" + fmt + (motivo ? ("&motivo=" + encodeURIComponent(motivo)) : "");

    fetch(url, { headers: { "Authorization": "Bearer " + token } })
      .then(function (res) {
        if (res.status === 401) { goToLogin(); throw new Error("Sesión expirada."); }
        if (!res.ok) { throw new Error("No se pudo exportar el reporte ." + fmt + "."); }
        var disp = res.headers.get("Content-Disposition") || "";
        var match = /filename="([^"]+)"/i.exec(disp);
        var filename = match ? match[1] : ("reporte_vi." + fmt);
        return res.blob().then(function (blob) { return { blob: blob, filename: filename }; });
      })
      .then(function (archivo) {
        var objUrl = URL.createObjectURL(archivo.blob);
        var enlace = document.createElement("a");
        enlace.href = objUrl;
        enlace.download = archivo.filename;
        document.body.appendChild(enlace);
        enlace.click();
        document.body.removeChild(enlace);
        setTimeout(function () { URL.revokeObjectURL(objUrl); }, 1000);
      })
      .catch(function (err) {
        mostrarError(err.message || ("Error al descargar el reporte ." + fmt + "."));
      });
  }

  if (btnAplicarFiltro) { btnAplicarFiltro.addEventListener("click", cargarHistorial); }
  if (btnExportarCsv) { btnExportarCsv.addEventListener("click", function () { exportarReporte("csv"); }); }
  if (btnExportarJson) { btnExportarJson.addEventListener("click", function () { exportarReporte("json"); }); }
  if (btnAmpliar) {
    btnAmpliar.addEventListener("click", function () {
      if (alertaSeleccionada) { visorCtrl.abrirVisor(alertaSeleccionada); }
    });
  }

  if (tabMonitoreo) {
    tabMonitoreo.addEventListener("click", function () {
      navegandoInternamente = true;
      window.location.href = "/monitoreo";
    });
  }
  if (tabEvaluacion) {
    tabEvaluacion.addEventListener("click", function () {
      navegandoInternamente = true;
      window.location.href = "/evaluacion";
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

  cargarHistorial();
})();
