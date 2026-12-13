/* Pantalla 7 — Historial de Alertas y Reportes (US-10 / RF-16 / CP-08 / Figuras 14 y 15).
 * Consulta el historial autenticado en MongoDB local, filtra por motivo, despliega la
 * vista previa lateral .jpg, abre el Visor Modal Ampliado y exporta reportes en .JSON.
 */
(function () {
  "use strict";

  var REGISTROS_POR_PAGINA = 10;

  var token = VI.getToken();
  var navegandoInternamente = false;
  var todasLasAlertas = [];
  var alertasCargadas = [];
  var alertaSeleccionada = null;
  var paginaActual = 1;

  var selectMotivo = VI.byId("filtro-motivo");
  var inputFecha = VI.byId("filtro-fecha");
  var btnLimpiarFiltros = VI.byId("btn-limpiar-filtros");
  var calendarioCtrl = (window.VICalendario && VI.byId("filtro-fecha-picker"))
    ? window.VICalendario.crearSelectorFecha({
      contenedor: VI.byId("filtro-fecha-picker"),
      btnTrigger: VI.byId("btn-filtro-fecha"),
      labelTrigger: VI.byId("filtro-fecha-texto"),
      inputOculto: inputFecha,
      popover: VI.byId("calendario-popover"),
      onChange: function () { aplicarFiltros(); }
    })
    : null;
  var dropdownExportar = VI.byId("exportar-dropdown");
  var btnExportarMenu = VI.byId("btn-exportar-menu");
  var menuExportar = VI.byId("menu-exportar");
  var btnExportarCsv = VI.byId("btn-exportar-csv");
  var btnExportarJson = VI.byId("btn-exportar-json");
  var nodoError = VI.byId("hist-error");
  var badgeTotal = VI.byId("hist-total-badge");
  var estadoVacioTabla = VI.byId("historial-vacio");
  var tablaWrap = VI.byId("historial-tabla-wrap");
  var tbody = VI.byId("historial-tbody");
  var navPaginacion = VI.byId("historial-paginacion");
  var nodoPageInfo = VI.byId("hist-page-info");
  var contenedorPaginas = VI.byId("hist-page-numbers");
  var btnPagAnterior = VI.byId("btn-pag-anterior");
  var btnPagSiguiente = VI.byId("btn-pag-siguiente");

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
  var btnFiltroFecha = VI.byId("btn-filtro-fecha");
  var btnAbrirGuia = VI.byId("btn-abrir-guia");
  var usuarioActual = "";
  var pasoGuiaHistorial = 0;

  function claveGuiaHistorial(usuario) {
    return "vi_guia_hist_completada_" + (usuario || "default");
  }

  function yaCompletoGuiaHistorial(usuario) {
    try { return window.localStorage.getItem(claveGuiaHistorial(usuario)) === "1"; } catch (e) { return false; }
  }

  function marcarGuiaHistorialLocal(usuario) {
    try { window.localStorage.setItem(claveGuiaHistorial(usuario), "1"); } catch (e) { /* ignorado */ }
  }

  function persistirGuiaCompletada() {
    if (usuarioActual) { marcarGuiaHistorialLocal(usuarioActual); }
    var current = VI.getToken();
    if (!current) { return; }
    fetch("/api/auth/guia-completada", {
      method: "POST",
      headers: { "Authorization": "Bearer " + current },
      keepalive: true
    }).catch(function () { /* Tolerancia ante desconexión */ });
  }

  var guiaCtrl = window.VIGuia
    ? window.VIGuia.crearGuiaContextual("historial", {
      btnToggle: btnAbrirGuia,
      onPersistirCompletada: persistirGuiaCompletada
    })
    : null;

  function construirPasoGuiaHistorial(indice) {
    if (indice === 0 && selectMotivo) {
      return {
        objetivo: selectMotivo,
        etiquetaPaso: "Paso 1 de 4",
        titulo: "Filtre las alertas por motivo",
        texto: "Seleccione si desea ver todos los eventos, solo alertas por tiempo en zona excedido o por recorrido repetitivo.",
        accionTexto: "Siguiente",
        onAccion: function () { mostrarPasoGuiaHistorial(1); }
      };
    }
    if (indice === 1 && btnFiltroFecha) {
      return {
        objetivo: btnFiltroFecha,
        etiquetaPaso: "Paso 2 de 4",
        titulo: "Filtre por fecha",
        texto: "Use el calendario para consultar únicamente las alertas registradas en un día específico.",
        accionTexto: "Siguiente",
        onAccion: function () { mostrarPasoGuiaHistorial(2); }
      };
    }
    if (indice === 2) {
      var objetivoTabla = (tablaWrap && !tablaWrap.classList.contains("hidden"))
        ? tablaWrap
        : (estadoVacioTabla || tbody);
      return {
        objetivo: objetivoTabla,
        posicion: "dentro-arriba",
        etiquetaPaso: "Paso 3 de 4",
        titulo: "Revise y descargue sus capturas",
        texto: "Haga clic en cualquier fila para ver la fotografía y el detalle a la derecha, o presione Descargar para guardar la imagen.",
        accionTexto: "Siguiente",
        onAccion: function () { mostrarPasoGuiaHistorial(3); }
      };
    }
    if (indice === 3 && btnExportarMenu) {
      return {
        objetivo: btnExportarMenu,
        etiquetaPaso: "Paso 4 de 4",
        titulo: "Exporte su informe de alertas",
        texto: "Presione Exportar para descargar el historial filtrado en formato CSV o en formato JSON.",
        accionTexto: "Finalizar",
        onAccion: function () { mostrarPasoGuiaHistorial(4); }
      };
    }
    return null;
  }

  function mostrarPasoGuiaHistorial(indice) {
    if (!guiaCtrl) { return; }
    pasoGuiaHistorial = indice;
    var paso = construirPasoGuiaHistorial(indice);
    if (paso) {
      guiaCtrl.mostrar(paso);
      return;
    }
    guiaCtrl.mostrar(null);
    guiaCtrl.completar();
  }

  if (btnAbrirGuia && guiaCtrl) {
    btnAbrirGuia.addEventListener("click", function () {
      if (!guiaCtrl.estaActiva()) {
        pasoGuiaHistorial = 0;
        guiaCtrl.alternarManual(construirPasoGuiaHistorial(0));
        return;
      }
      guiaCtrl.alternarManual(construirPasoGuiaHistorial(pasoGuiaHistorial));
    });
  }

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
      }
      if (data && guiaCtrl && (data.mostrar_guia === true || !yaCompletoGuiaHistorial(data.usuario))) {
        mostrarPasoGuiaHistorial(0);
        guiaCtrl.habilitarAutomatica(data.usuario);
      }
    })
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
        var dd = dosDigitos(d.getDate());
        var mm = dosDigitos(d.getMonth() + 1);
        var yyyy = String(d.getFullYear());
        var fecha = dd + "/" + mm + "/" + yyyy;
        var hh = dosDigitos(d.getHours());
        var min = dosDigitos(d.getMinutes());
        var ss = dosDigitos(d.getSeconds());
        return {
          isoDate: yyyy + "-" + mm + "-" + dd,
          tabla: fecha + " " + hh + ":" + min,
          completa: fecha + " - " + hh + ":" + min + ":" + ss
        };
      }
    }
    var isoFallback = "";
    if (alerta && alerta.fecha) {
      var partes = alerta.fecha.split("/");
      if (partes.length === 3) { isoFallback = partes[2] + "-" + partes[1] + "-" + partes[0]; }
    }
    return {
      isoDate: isoFallback,
      tabla: (alerta.fecha || "--/--/----") + " " + (alerta.hora ? alerta.hora.slice(0, 5) : "--:--"),
      completa: (alerta.fecha || "--/--/----") + " - " + (alerta.hora || "--:--:--")
    };
  }

  function crearIconoDescarga() {
    var ns = "http://www.w3.org/2000/svg";
    var svg = document.createElementNS(ns, "svg");
    svg.setAttribute("class", "ui-icon-sm");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "2");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("aria-hidden", "true");
    var p1 = document.createElementNS(ns, "path");
    p1.setAttribute("d", "M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4");
    var poly = document.createElementNS(ns, "polyline");
    poly.setAttribute("points", "7 10 12 15 17 10");
    var line = document.createElementNS(ns, "line");
    line.setAttribute("x1", "12"); line.setAttribute("y1", "15");
    line.setAttribute("x2", "12"); line.setAttribute("y2", "3");
    svg.appendChild(p1);
    svg.appendChild(poly);
    svg.appendChild(line);
    return svg;
  }

  function dispararDescargaJpg(dataUri, nombreArchivo) {
    var enlace = document.createElement("a");
    enlace.href = dataUri;
    enlace.download = nombreArchivo || "alerta_evidencia.jpg";
    document.body.appendChild(enlace);
    enlace.click();
    document.body.removeChild(enlace);
    if (window.VI && window.VI.showToast) {
      window.VI.showToast("Captura descargada correctamente.");
    }
  }

  function descargarCapturaAlerta(alerta, btnEl) {
    if (!alerta) { return; }
    var fh = formatearFechaHoraLocal(alerta);
    var fechaGuion = (alerta.fecha || fh.tabla.split(" ")[0] || "evento").replace(/\//g, "-");
    var nombre = alerta.nombre_archivo || ("alerta_id" + dosDigitos(alerta.track_id) + "_" + fechaGuion + ".jpg");

    if (alerta.captura_jpg) {
      dispararDescargaJpg(alerta.captura_jpg, nombre);
      return;
    }
    if (!alerta.id) {
      mostrarError("No se encontró la imagen de captura para esta alerta.");
      return;
    }

    if (btnEl) { btnEl.disabled = true; }
    fetch("/api/alertas/" + encodeURIComponent(alerta.id), {
      headers: { "Authorization": "Bearer " + token }
    })
      .then(function (res) {
        if (!res.ok) { throw new Error("No se pudo obtener la captura."); }
        return res.json();
      })
      .then(function (detalle) {
        if (!detalle || !detalle.captura_jpg) {
          throw new Error("La alerta no contiene imagen disponible.");
        }
        alerta.captura_jpg = detalle.captura_jpg;
        dispararDescargaJpg(detalle.captura_jpg, detalle.nombre_archivo || nombre);
      })
      .catch(function (err) {
        mostrarError(err.message || "Error al descargar la captura.");
      })
      .then(function () {
        if (btnEl) { btnEl.disabled = false; }
      });
  }

  function formatearIdTabla(trackId) {
    return dosDigitos(trackId);
  }

  function formatearIdDetalle(trackId) {
    return "ID " + dosDigitos(trackId);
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
        filas[i].setAttribute("aria-selected", "false");
      }
    }
    if (filaTr) {
      filaTr.classList.add("hist-row-selected");
      filaTr.setAttribute("aria-selected", "true");
    }

    var fh = formatearFechaHoraLocal(alerta);
    if (previewImg) { previewImg.src = alerta.captura_jpg || ""; }
    if (previewTrackId) { previewTrackId.textContent = "Peatón " + formatearIdDetalle(alerta.track_id); }
    if (previewMotivo) {
      previewMotivo.textContent = (window.VI && window.VI.etiquetaMotivoAlerta)
        ? window.VI.etiquetaMotivoAlerta(alerta.motivo_alerta)
        : (alerta.motivo_alerta || "Alerta detectada");
    }
    if (previewTiempo) {
      previewTiempo.textContent = Number(alerta.tiempo_estancia_seg || 0).toFixed(1) + " segundos";
    }
    if (previewFechaHora) { previewFechaHora.textContent = fh.completa; }

    if (previewVacio) { previewVacio.classList.add("hidden"); }
    if (previewContenido) { previewContenido.classList.remove("hidden"); }
  }

  function calcularPaginasVisibles(actual, total) {
    if (total <= 7) {
      var todas = [];
      for (var p = 1; p <= total; p++) { todas.push(p); }
      return todas;
    }
    var lista = [1];
    if (actual > 3) { lista.push("..."); }
    var desde = Math.max(2, actual - 1);
    var hasta = Math.min(total - 1, actual + 1);
    for (var i = desde; i <= hasta; i++) { lista.push(i); }
    if (actual < total - 2) { lista.push("..."); }
    lista.push(total);
    return lista;
  }

  function renderizarControlesPaginacion(totalRegistros, inicioIdx, finIdx) {
    if (!navPaginacion) { return; }
    var totalPaginas = Math.ceil(totalRegistros / REGISTROS_POR_PAGINA);
    if (totalPaginas <= 1) {
      navPaginacion.classList.add("hidden");
      return;
    }

    navPaginacion.classList.remove("hidden");
    if (nodoPageInfo) {
      nodoPageInfo.textContent =
        "Mostrando " + (inicioIdx + 1) + "\u2013" + finIdx + " de " + totalRegistros + " eventos";
    }
    if (btnPagAnterior) { btnPagAnterior.disabled = paginaActual <= 1; }
    if (btnPagSiguiente) { btnPagSiguiente.disabled = paginaActual >= totalPaginas; }

    if (!contenedorPaginas) { return; }
    contenedorPaginas.textContent = "";
    calcularPaginasVisibles(paginaActual, totalPaginas).forEach(function (item) {
      if (item === "...") {
        var puntos = document.createElement("span");
        puntos.className = "hist-page-ellipsis";
        puntos.setAttribute("aria-hidden", "true");
        puntos.textContent = "\u2026";
        contenedorPaginas.appendChild(puntos);
        return;
      }
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn btn-secondary hist-page-num" + (item === paginaActual ? " hist-page-num-active" : "");
      btn.textContent = String(item);
      btn.setAttribute("aria-label", "Ir a página " + item);
      if (item === paginaActual) { btn.setAttribute("aria-current", "page"); }
      btn.addEventListener("click", function () {
        if (paginaActual !== item) {
          paginaActual = item;
          renderizarPaginaActual();
        }
      });
      contenedorPaginas.appendChild(btn);
    });
  }

  function crearFilaAlerta(alerta) {
    var tr = document.createElement("tr");
    var esSeleccionada = Boolean(alertaSeleccionada && alertaSeleccionada.id && alertaSeleccionada.id === alerta.id);
    tr.className = "hist-row-interactive" + (esSeleccionada ? " hist-row-selected" : "");
    tr.tabIndex = 0;
    tr.setAttribute("aria-selected", esSeleccionada ? "true" : "false");
    var fh = formatearFechaHoraLocal(alerta);

    var tdFecha = document.createElement("td");
    tdFecha.className = "hist-cell-mono";
    tdFecha.textContent = fh.tabla;

    var tdId = document.createElement("td");
    tdId.className = "hist-cell-mono";
    tdId.textContent = formatearIdTabla(alerta.track_id);

    var tdMotivo = document.createElement("td");
    tdMotivo.textContent = (window.VI && window.VI.etiquetaMotivoAlerta)
      ? window.VI.etiquetaMotivoAlerta(alerta.motivo_alerta)
      : (alerta.motivo_alerta || "Alerta detectada");

    var tdEstancia = document.createElement("td");
    tdEstancia.className = "hist-cell-mono";
    tdEstancia.textContent = Number(alerta.tiempo_estancia_seg || 0).toFixed(1) + " s";

    var tdEvidencia = document.createElement("td");
    var btnDescargar = document.createElement("button");
    btnDescargar.type = "button";
    btnDescargar.className = "btn btn-secondary hist-btn-ver";
    btnDescargar.appendChild(crearIconoDescarga());
    var spanDescargar = document.createElement("span");
    spanDescargar.textContent = "Descargar";
    btnDescargar.appendChild(spanDescargar);
    btnDescargar.setAttribute(
      "aria-label",
      "Descargar captura de Peatón " + formatearIdDetalle(alerta.track_id) + " del " + fh.tabla
    );
    btnDescargar.addEventListener("click", function (ev) {
      ev.stopPropagation();
      descargarCapturaAlerta(alerta, btnDescargar);
    });
    tdEvidencia.appendChild(btnDescargar);

    tr.addEventListener("click", function () { seleccionarAlerta(alerta, tr); });
    tr.addEventListener("keydown", function (ev) {
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        seleccionarAlerta(alerta, tr);
      }
    });

    tr.appendChild(tdFecha);
    tr.appendChild(tdId);
    tr.appendChild(tdMotivo);
    tr.appendChild(tdEstancia);
    tr.appendChild(tdEvidencia);
    return tr;
  }

  function renderizarPaginaActual() {
    if (!tbody) { return; }
    tbody.textContent = "";

    var total = alertasCargadas.length;
    var totalPaginas = Math.max(1, Math.ceil(total / REGISTROS_POR_PAGINA));
    if (paginaActual > totalPaginas) { paginaActual = totalPaginas; }
    if (paginaActual < 1) { paginaActual = 1; }

    var inicio = (paginaActual - 1) * REGISTROS_POR_PAGINA;
    var fin = Math.min(inicio + REGISTROS_POR_PAGINA, total);
    var visibles = alertasCargadas.slice(inicio, fin);

    visibles.forEach(function (alerta) {
      tbody.appendChild(crearFilaAlerta(alerta));
    });
    renderizarControlesPaginacion(total, inicio, fin);
  }

  function cerrarMenuExportar(devolverFoco) {
    if (!menuExportar || !btnExportarMenu) { return; }
    menuExportar.classList.add("hidden");
    btnExportarMenu.setAttribute("aria-expanded", "false");
    if (devolverFoco) { btnExportarMenu.focus(); }
  }

  function alternarMenuExportar() {
    if (!menuExportar || !btnExportarMenu || btnExportarMenu.disabled) { return; }
    var abierto = !menuExportar.classList.contains("hidden");
    if (abierto) {
      cerrarMenuExportar(false);
    } else {
      menuExportar.classList.remove("hidden");
      btnExportarMenu.setAttribute("aria-expanded", "true");
    }
  }

  function renderizarTabla(alertas) {
    alertasCargadas = Array.isArray(alertas) ? alertas : [];
    paginaActual = 1;
    if (badgeTotal) {
      badgeTotal.textContent = alertasCargadas.length + (alertasCargadas.length === 1 ? " evento" : " eventos");
    }
    limpiarPreview();

    if (!tbody) { return; }
    tbody.textContent = "";

    if (alertasCargadas.length === 0) {
      if (estadoVacioTabla) { estadoVacioTabla.classList.remove("hidden"); }
      if (tablaWrap) { tablaWrap.classList.add("hidden"); }
      if (navPaginacion) { navPaginacion.classList.add("hidden"); }
      cerrarMenuExportar(false);
      if (btnExportarMenu) {
        btnExportarMenu.disabled = true;
      }
      if (btnExportarCsv) { btnExportarCsv.disabled = true; }
      if (btnExportarJson) { btnExportarJson.disabled = true; }
      return;
    }

    if (btnExportarMenu) { btnExportarMenu.disabled = false; }
    if (btnExportarCsv) { btnExportarCsv.disabled = false; }
    if (btnExportarJson) { btnExportarJson.disabled = false; }

    if (estadoVacioTabla) { estadoVacioTabla.classList.add("hidden"); }
    if (tablaWrap) { tablaWrap.classList.remove("hidden"); }

    renderizarPaginaActual();
  }

  function actualizarVisibilidadLimpiar() {
    if (!btnLimpiarFiltros) { return; }
    var hayMotivo = Boolean(selectMotivo && selectMotivo.value);
    var hayFecha = Boolean(inputFecha && inputFecha.value);
    btnLimpiarFiltros.classList.toggle("hidden", !(hayMotivo || hayFecha));
  }

  function aplicarFiltros() {
    actualizarVisibilidadLimpiar();
    var motivoSel = selectMotivo ? selectMotivo.value : "";
    var fechaSel = inputFecha ? inputFecha.value : "";

    var filtradas = todasLasAlertas.filter(function (alerta) {
      if (motivoSel && (alerta.motivo_alerta || "") !== motivoSel) {
        return false;
      }
      if (fechaSel) {
        var fh = formatearFechaHoraLocal(alerta);
        if (fh.isoDate !== fechaSel) { return false; }
      }
      return true;
    });
    renderizarTabla(filtradas);
  }

  function cargarHistorial() {
    mostrarError("");
    fetch("/api/alertas?limite=200", { headers: { "Authorization": "Bearer " + token } })
      .then(function (res) {
        if (res.status === 401) { goToLogin(); throw new Error("Sesión expirada."); }
        if (!res.ok) { throw new Error("No se pudo cargar el historial de alertas."); }
        return res.json();
      })
      .then(function (data) {
        todasLasAlertas = Array.isArray(data.alertas) ? data.alertas : [];
        if (calendarioCtrl) {
          calendarioCtrl.marcarFechasConEventos(todasLasAlertas.map(function (a) {
            return formatearFechaHoraLocal(a).isoDate;
          }));
        }
        aplicarFiltros();
      })
      .catch(function (err) {
        mostrarError(err.message || "Error al consultar el historial.");
      });
  }

  function exportarReporte(formato) {
    mostrarError("");
    cerrarMenuExportar(false);
    var fmt = formato === "csv" ? "csv" : "json";
    if (btnExportarMenu) {
      btnExportarMenu.setAttribute("aria-busy", "true");
      btnExportarMenu.disabled = true;
    }
    var motivo = selectMotivo ? selectMotivo.value : "";
    var url = "/api/reportes/exportar?formato=" + fmt + (motivo ? ("&motivo=" + encodeURIComponent(motivo)) : "");

    fetch(url, { headers: { "Authorization": "Bearer " + token } })
      .then(function (res) {
        if (res.status === 401) { goToLogin(); throw new Error("Sesión expirada."); }
        if (!res.ok) {
          throw new Error("No se pudo exportar el reporte ." + fmt + ". Verifique su conexión e intente nuevamente.");
        }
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
        mostrarError(err.message || ("Error al descargar el reporte ." + fmt + ". Intente nuevamente."));
      })
      .then(function () {
        if (btnExportarMenu) {
          btnExportarMenu.removeAttribute("aria-busy");
          btnExportarMenu.disabled = alertasCargadas.length === 0;
        }
      });
  }

  if (selectMotivo) { selectMotivo.addEventListener("change", aplicarFiltros); }
  if (btnLimpiarFiltros) {
    btnLimpiarFiltros.addEventListener("click", function () {
      if (selectMotivo) { selectMotivo.value = ""; }
      if (calendarioCtrl) {
        calendarioCtrl.limpiar(false);
      } else if (inputFecha) {
        inputFecha.value = "";
      }
      aplicarFiltros();
    });
  }
  if (btnPagAnterior) {
    btnPagAnterior.addEventListener("click", function () {
      if (paginaActual > 1) {
        paginaActual -= 1;
        renderizarPaginaActual();
      }
    });
  }
  if (btnPagSiguiente) {
    btnPagSiguiente.addEventListener("click", function () {
      var totalPaginas = Math.ceil(alertasCargadas.length / REGISTROS_POR_PAGINA);
      if (paginaActual < totalPaginas) {
        paginaActual += 1;
        renderizarPaginaActual();
      }
    });
  }
  if (btnExportarMenu) {
    btnExportarMenu.addEventListener("click", function (ev) {
      ev.stopPropagation();
      alternarMenuExportar();
    });
    btnExportarMenu.addEventListener("keydown", function (ev) {
      if (ev.key === "ArrowDown" && menuExportar && menuExportar.classList.contains("hidden")) {
        ev.preventDefault();
        alternarMenuExportar();
        if (btnExportarCsv) { btnExportarCsv.focus(); }
      }
    });
  }
  if (menuExportar) {
    menuExportar.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape") {
        ev.preventDefault();
        cerrarMenuExportar(true);
      } else if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
        ev.preventDefault();
        var siguiente = document.activeElement === btnExportarCsv ? btnExportarJson : btnExportarCsv;
        if (siguiente) { siguiente.focus(); }
      }
    });
  }
  document.addEventListener("click", function (ev) {
    if (dropdownExportar && !dropdownExportar.contains(ev.target)) {
      cerrarMenuExportar(false);
    }
  });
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
