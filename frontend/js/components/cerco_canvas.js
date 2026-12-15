/* Controlador modular del Cerco Virtual Dinámico, Cajas YOLO y Semáforo de Estados (US-03 a US-07).
 * Opera en memoria de la sesión actual (4 a 6 vértices) tanto sobre cámara local como sobre flujo RTSP,
 * reflejando en vivo los estados Verde (Normal), Amarillo (En observación) y Rojo (Alerta confirmada).
 */
(function () {
  "use strict";

  // --- Cálculo de área (Shoelace) y renderizado de cajas YOLO + trayectorias ByteTrack ---
  function calcularAreaShoelace(pts) {
    if (!pts || pts.length < 4) { return 0.0; }
    var n = pts.length;
    var suma = 0.0;
    for (var i = 0; i < n; i++) {
      var j = (i + 1) % n;
      suma += (pts[i].x * pts[j].y) - (pts[j].x * pts[i].y);
    }
    return Math.abs(suma) * 50.0;
  }

  function orientacion2D(p, q, r) {
    return (q.x - p.x) * (r.y - p.y) - (q.y - p.y) * (r.x - p.x);
  }

  function puntoEnSegmento(p, q, r) {
    var eps = 1e-9;
    return q.x >= Math.min(p.x, r.x) - eps && q.x <= Math.max(p.x, r.x) + eps
      && q.y >= Math.min(p.y, r.y) - eps && q.y <= Math.max(p.y, r.y) + eps;
  }

  function segmentosSeCruzan(p1, p2, p3, p4) {
    var eps = 1e-9;
    var o1 = orientacion2D(p1, p2, p3);
    var o2 = orientacion2D(p1, p2, p4);
    var o3 = orientacion2D(p3, p4, p1);
    var o4 = orientacion2D(p3, p4, p2);
    if (((o1 > eps && o2 < -eps) || (o1 < -eps && o2 > eps)) &&
        ((o3 > eps && o4 < -eps) || (o3 < -eps && o4 > eps))) {
      return true;
    }
    if (Math.abs(o1) <= eps && puntoEnSegmento(p1, p3, p2)) { return true; }
    if (Math.abs(o2) <= eps && puntoEnSegmento(p1, p4, p2)) { return true; }
    if (Math.abs(o3) <= eps && puntoEnSegmento(p3, p1, p4)) { return true; }
    if (Math.abs(o4) <= eps && puntoEnSegmento(p3, p2, p4)) { return true; }
    return false;
  }

  function validarGeometriaPoligono(pts) {
    if (!pts || pts.length < 4) {
      return "Se requieren al menos 4 vértices para cerrar el cerco.";
    }
    var n = pts.length;
    for (var i = 0; i < n; i++) {
      var p1 = pts[i];
      var p2 = pts[(i + 1) % n];
      if (Math.abs(p1.x - p2.x) < 1e-5 && Math.abs(p1.y - p2.y) < 1e-5) {
        return "El cerco contiene vértices duplicados. Separe los puntos.";
      }
      for (var j = i + 2; j < n; j++) {
        if (i === 0 && j === n - 1) { continue; }
        if (segmentosSeCruzan(p1, p2, pts[j], pts[(j + 1) % n])) {
          return "El cerco no puede tener líneas cruzadas. Reacomode los vértices para formar un polígono válido.";
        }
      }
    }
    if (calcularAreaShoelace(pts) < 0.5) {
      return "El cerco trazado tiene un área demasiado pequeña o puntos alineados. Amplíe la zona vigilada.";
    }
    return "";
  }

  function dibujarCajasDeteccion(ctx, w, h, cajas) {
    for (var k = 0; k < cajas.length; k++) {
      var det = cajas[k];
      var bx = det.x1 * w;
      var by = det.y1 * h;
      var bw = Math.max(4, (det.x2 - det.x1) * w);
      var bh = Math.max(4, (det.y2 - det.y1) * h);

      // 1. Trazar polilínea histórica de trayectoria ByteTrack (US-05 / RF-08)
      if (Array.isArray(det.trayectoria) && det.trayectoria.length >= 2) {
        ctx.beginPath();
        ctx.moveTo(det.trayectoria[0].x * w, det.trayectoria[0].y * h);
        for (var t = 1; t < det.trayectoria.length; t++) {
          ctx.lineTo(det.trayectoria[t].x * w, det.trayectoria[t].y * h);
        }
        ctx.strokeStyle = "rgba(245, 78, 0, 0.80)";
        ctx.lineWidth = 2.2;
        ctx.lineJoin = "round";
        ctx.lineCap = "round";
        ctx.stroke();
      }

      // 2. Nodo de apoyo de pies sobre el plano del suelo
      var piesX = det.punto_pies ? (det.punto_pies.x * w) : (bx + bw * 0.5);
      var piesY = det.punto_pies ? (det.punto_pies.y * h) : (by + bh);
      ctx.beginPath();
      ctx.arc(piesX, piesY, 3.5, 0, Math.PI * 2);
      ctx.fillStyle = "#f54e00";
      ctx.fill();
      ctx.strokeStyle = "#ffffff";
      ctx.lineWidth = 1.2;
      ctx.stroke();

      // 3. Caja delimitadora y etiqueta con ID continuo ByteTrack y telemetría US-06
      var esMerodeo = Boolean(det.merodeo_confirmado);
      var esRecurrente = Boolean(det.trayectoria_recurrente);
      var tieneTiempo = typeof det.tiempo_estancia_seg === "number" && det.tiempo_estancia_seg > 0;
      var colorCaja = esMerodeo ? "#cf2d56" : (tieneTiempo ? "#c08532" : "#f54e00");

      ctx.strokeStyle = colorCaja;
      ctx.lineWidth = esMerodeo ? 2.6 : 2;
      ctx.strokeRect(bx, by, bw, bh);

      var confPct = Math.round((Number(det.confianza) || 0) * 100);
      var tieneId = det.track_id !== undefined && det.track_id !== null;
      var etiqueta = tieneId
        ? ("ID #" + det.track_id + " · " + confPct + "%")
        : ("Persona " + confPct + "%");
      if (typeof det.tiempo_estancia_seg === "number") {
        etiqueta += " · " + det.tiempo_estancia_seg.toFixed(1) + "s";
      }
      if (typeof det.puntaje_angular === "number" && det.puntaje_angular > 0) {
        etiqueta += " · ∠" + det.puntaje_angular;
      }
      if (esMerodeo) {
        etiqueta += esRecurrente ? " · REC/ALERTA" : " · MERODEO";
      } else if (esRecurrente) {
        etiqueta += " · REC";
      }
      ctx.font = "600 11px monospace";
      var anchoTexto = ctx.measureText(etiqueta).width + 10;
      var altoEtiqueta = 18;
      var etiqY = by >= altoEtiqueta ? by - altoEtiqueta : by;

      ctx.fillStyle = esMerodeo ? "#cf2d56" : "#26251e";
      ctx.fillRect(bx, etiqY, anchoTexto, altoEtiqueta);
      ctx.fillStyle = "#fafaf7";
      ctx.fillText(etiqueta, bx + 5, etiqY + 13);
    }
  }

  // --- Controlador interactivo del cerco virtual (4 a 6 vértices) y semáforo de estados ---
  function crearControladorCerco(opciones) {
    var canvasElement = opciones.canvasElement;
    var btnDibujarCerco = opciones.btnDibujarCerco;
    var btnCerrarCerco = opciones.btnCerrarCerco;
    var btnEditarCerco = opciones.btnEditarCerco;
    var btnLimpiarCerco = opciones.btnLimpiarCerco;
    var cercoVerticesBadge = opciones.cercoVerticesBadge;
    var cercoEstadoBadge = opciones.cercoEstadoBadge;
    var cercoStatusHint = opciones.cercoStatusHint;
    var estaCamaraActiva = opciones.estaCamaraActiva;
    var enviarMensajeWS = opciones.enviarMensajeWS;
    var alActualizarArea = opciones.alActualizarArea;
    var alLimpiarDetecciones = opciones.alLimpiarDetecciones;
    var alCambiarEstadoFlujo = opciones.alCambiarEstadoFlujo;

    function setEditarLabel(texto) {
      if (!btnEditarCerco) { return; }
      var span = btnEditarCerco.querySelector("span");
      if (span) { span.textContent = texto; } else { btnEditarCerco.textContent = texto; }
    }

    var ctx = canvasElement ? canvasElement.getContext("2d") : null;
    var modoCerco = "INACTIVO"; // "INACTIVO" | "DIBUJANDO" | "CERRADO" | "EDITANDO"
    var vertices = [];
    var cajasActivas = [];
    var arrastrandoIdx = null;
    var verticePrevioArrastre = null;
    var verticeTecladoIdx = 0;
    var cursorTeclado = { x: 0.5, y: 0.5 };
    var cursorTecladoActivo = false;
    var estadoVisualCerco = "verde";

    // Paleta semántica (verde/amarillo/rojo) y renderizado completo del lienzo HTML5 Canvas
    function normalizarEstadoCerco(valor) {
      if (typeof valor !== "string") { return null; }
      var limpio = valor.trim().toLowerCase();
      if (limpio === "verde" || limpio === "amarillo" || limpio === "rojo") {
        return limpio;
      }
      return null;
    }

    function obtenerColoresEstado() {
      if (estadoVisualCerco === "amarillo") {
        return {
          trazo: "#c08532",
          relleno: "rgba(192, 133, 50, 0.24)",
          grosor: 3.0,
          etiqueta: "Cerco: En observación",
          claseBadge: "estado-cerco-amarillo"
        };
      }
      if (estadoVisualCerco === "rojo") {
        return {
          trazo: "#cf2d56",
          relleno: "rgba(207, 45, 86, 0.30)",
          grosor: 3.5,
          etiqueta: "Cerco: Alerta de merodeo",
          claseBadge: "estado-cerco-rojo"
        };
      }
      return {
        trazo: "#1f8a65",
        relleno: "rgba(31, 138, 101, 0.16)",
        grosor: 2.5,
        etiqueta: "Cerco: Normal",
        claseBadge: "estado-cerco-verde"
      };
    }

    function sincronizarBadgeEstadoCerco() {
      if (!cercoEstadoBadge) { return; }
      var activo = (modoCerco === "CERRADO" || modoCerco === "EDITANDO") && vertices.length >= 4;
      if (!activo) {
        cercoEstadoBadge.className = "badge-estado-cerco estado-cerco-verde hidden";
        cercoEstadoBadge.textContent = "Cerco: Normal";
        return;
      }
      var paleta = obtenerColoresEstado();
      cercoEstadoBadge.className = "badge-estado-cerco " + paleta.claseBadge;
      cercoEstadoBadge.textContent = paleta.etiqueta;
    }

    function dibujarMiraTeclado(w, h) {
      if (modoCerco !== "DIBUJANDO" || !cursorTecladoActivo) { return; }
      var cx = cursorTeclado.x * w;
      var cy = cursorTeclado.y * h;
      ctx.save();
      if (vertices.length > 0) {
        var ult = vertices[vertices.length - 1];
        ctx.beginPath();
        ctx.setLineDash([5, 5]);
        ctx.moveTo(ult.x * w, ult.y * h);
        ctx.lineTo(cx, cy);
        ctx.strokeStyle = "rgba(245, 78, 0, 0.85)";
        ctx.lineWidth = 2;
        ctx.stroke();
        ctx.setLineDash([]);
      }
      ctx.beginPath();
      ctx.moveTo(cx - 12, cy);
      ctx.lineTo(cx + 12, cy);
      ctx.moveTo(cx, cy - 12);
      ctx.lineTo(cx, cy + 12);
      ctx.strokeStyle = "rgba(0, 0, 0, 0.7)";
      ctx.lineWidth = 4;
      ctx.stroke();
      ctx.strokeStyle = "#f54e00";
      ctx.lineWidth = 2;
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(cx, cy, 4, 0, Math.PI * 2);
      ctx.fillStyle = "#ffffff";
      ctx.fill();
      ctx.strokeStyle = "#f54e00";
      ctx.lineWidth = 2;
      ctx.stroke();
      ctx.restore();
    }

    function renderizarLienzo() {
      if (!ctx || !canvasElement) { return; }
      ctx.clearRect(0, 0, canvasElement.width, canvasElement.height);
      var w = canvasElement.width;
      var h = canvasElement.height;
      if (vertices.length === 0) {
        dibujarMiraTeclado(w, h);
        return;
      }

      var paleta = obtenerColoresEstado();

      ctx.beginPath();
      ctx.moveTo(vertices[0].x * w, vertices[0].y * h);
      for (var i = 1; i < vertices.length; i++) {
        ctx.lineTo(vertices[i].x * w, vertices[i].y * h);
      }

      if (modoCerco === "CERRADO" || modoCerco === "EDITANDO") {
        ctx.closePath();
        ctx.fillStyle = paleta.relleno;
        ctx.fill();
      }

      // Halo oscuro de contraste WCAG sobre escenas muy claras + patrón de línea por estado
      ctx.save();
      ctx.lineJoin = "round";
      ctx.lineCap = "round";
      ctx.setLineDash(estadoVisualCerco === "amarillo" ? [8, 5] : []);
      ctx.strokeStyle = "rgba(0, 0, 0, 0.45)";
      ctx.lineWidth = paleta.grosor + 2;
      ctx.stroke();
      ctx.strokeStyle = paleta.trazo;
      ctx.lineWidth = paleta.grosor;
      ctx.stroke();
      ctx.restore();

      for (var j = 0; j < vertices.length; j++) {
        var vx = vertices[j].x * w;
        var vy = vertices[j].y * h;
        var esCierre = (j === 0 && modoCerco === "DIBUJANDO" && vertices.length >= 4);
        var esFocoTeclado = (modoCerco === "EDITANDO" && j === verticeTecladoIdx);

        ctx.beginPath();
        ctx.arc(vx, vy, (modoCerco === "EDITANDO") ? (esFocoTeclado ? 8.5 : 7) : 5, 0, Math.PI * 2);
        ctx.fillStyle = "#ffffff";
        ctx.fill();
        ctx.strokeStyle = (esCierre || esFocoTeclado)
          ? "#f54e00"
          : (modoCerco === "CERRADO" ? paleta.trazo : "#26251e");
        ctx.lineWidth = (esCierre || esFocoTeclado) ? 3 : 2;
        ctx.stroke();

        if (modoCerco === "DIBUJANDO" || modoCerco === "EDITANDO") {
          ctx.fillStyle = "#26251e";
          ctx.font = "bold 10px monospace";
          ctx.fillText(String(j + 1), vx + 8, vy - 6);
        }
      }

      if ((modoCerco === "CERRADO" || modoCerco === "EDITANDO") && cajasActivas.length > 0) {
        dibujarCajasDeteccion(ctx, w, h, cajasActivas);
      }
      dibujarMiraTeclado(w, h);
    }

    // Conversión de coordenadas del mouse, cierre del polígono [4..6] y limpieza en memoria
    function sincronizarDimensiones() {
      if (!canvasElement) { return; }
      var rect = canvasElement.getBoundingClientRect();
      if (rect.width > 0 && rect.height > 0) {
        canvasElement.width = Math.round(rect.width);
        canvasElement.height = Math.round(rect.height);
        renderizarLienzo();
      }
    }

    function obtenerPuntoCanvas(event) {
      var rect = canvasElement.getBoundingClientRect();
      var px = (event.clientX - rect.left) / rect.width;
      var py = (event.clientY - rect.top) / rect.height;
      return {
        x: Math.max(0.0, Math.min(1.0, px)),
        y: Math.max(0.0, Math.min(1.0, py))
      };
    }

    function encontrarVerticeCercano(puntoNorm, radioPixeles) {
      var w = canvasElement.width;
      var h = canvasElement.height;
      var px = puntoNorm.x * w;
      var py = puntoNorm.y * h;

      for (var i = 0; i < vertices.length; i++) {
        var dist = Math.hypot(px - (vertices[i].x * w), py - (vertices[i].y * h));
        if (dist <= radioPixeles) { return i; }
      }
      return -1;
    }

    function sincronizarFlujoYBotones() {
      var camActiva = estaCamaraActiva();
      var dibujarEsSiguiente = camActiva && modoCerco === "INACTIVO";
      var cerrarEsSiguiente = camActiva && modoCerco === "DIBUJANDO" && vertices.length >= 4;

      if (btnDibujarCerco) {
        btnDibujarCerco.classList.toggle("btn-primary", dibujarEsSiguiente);
        btnDibujarCerco.classList.toggle("btn-secondary", !dibujarEsSiguiente);
      }
      if (btnCerrarCerco) {
        btnCerrarCerco.classList.toggle("btn-primary", cerrarEsSiguiente);
        btnCerrarCerco.classList.toggle("btn-secondary", !cerrarEsSiguiente);
      }
      if (alCambiarEstadoFlujo) {
        alCambiarEstadoFlujo({
          camaraActiva: camActiva,
          modoCerco: modoCerco,
          vertices: vertices.length
        });
      }
    }

    function actualizarAriaCanvas() {
      if (!canvasElement) { return; }
      var estadoTxt = modoCerco === "DIBUJANDO"
        ? "Modo dibujo activo, " + vertices.length + " de 6 vértices marcados"
        : (modoCerco === "EDITANDO"
          ? "Modo edición activo, " + vertices.length + " vértices ajustables"
          : (modoCerco === "CERRADO"
            ? "Cerco cerrado con " + vertices.length + " vértices, estado " + estadoVisualCerco
            : "Sin cerco trazado"));
      canvasElement.setAttribute("aria-label", "Lienzo del cerco virtual: " + estadoTxt);
      sincronizarFlujoYBotones();
    }

    function cerrarPoligonoCerco() {
      var errGeo = validarGeometriaPoligono(vertices);
      if (errGeo) {
        if (cercoStatusHint) { cercoStatusHint.textContent = errGeo; }
        if (window.VI && window.VI.showToast) { window.VI.showToast(errGeo, "error", 4500); }
        return;
      }

      modoCerco = "CERRADO";
      canvasElement.className = "stage-canvas";
      if (btnDibujarCerco) {
        btnDibujarCerco.classList.remove("btn-active-tool");
        btnDibujarCerco.setAttribute("aria-pressed", "false");
      }
      if (btnCerrarCerco) { btnCerrarCerco.disabled = true; }
      if (btnEditarCerco) {
        btnEditarCerco.disabled = false;
        btnEditarCerco.classList.remove("btn-active-tool");
        btnEditarCerco.setAttribute("aria-pressed", "false");
        setEditarLabel("Editar Cerco");
      }
      if (btnLimpiarCerco) { btnLimpiarCerco.disabled = false; }

      alActualizarArea(calcularAreaShoelace(vertices));
      if (cercoStatusHint) {
        cercoStatusHint.textContent = "Cerco activo (" + vertices.length + " vértices). Vigilancia lista.";
      }
      enviarMensajeWS({ tipo: "cerco_actualizado", vertices: vertices });
      sincronizarBadgeEstadoCerco();
      actualizarAriaCanvas();
      renderizarLienzo();
    }

    function limpiar(notificarWS) {
      vertices = [];
      cajasActivas = [];
      modoCerco = "INACTIVO";
      arrastrandoIdx = null;
      estadoVisualCerco = "verde";
      sincronizarBadgeEstadoCerco();

      if (alLimpiarDetecciones) { alLimpiarDetecciones(); }

      if (canvasElement) {
        var oculto = !estaCamaraActiva();
        canvasElement.className = oculto ? "stage-canvas hidden" : "stage-canvas";
        if (ctx) { ctx.clearRect(0, 0, canvasElement.width, canvasElement.height); }
      }

      if (btnDibujarCerco) {
        btnDibujarCerco.classList.remove("btn-active-tool");
        btnDibujarCerco.disabled = !estaCamaraActiva();
      }
      if (btnCerrarCerco) { btnCerrarCerco.disabled = true; }
      if (btnEditarCerco) {
        btnEditarCerco.disabled = true;
        btnEditarCerco.classList.remove("btn-active-tool");
        setEditarLabel("Editar Cerco");
      }
      if (btnLimpiarCerco) { btnLimpiarCerco.disabled = true; }

      if (cercoVerticesBadge) { cercoVerticesBadge.classList.add("hidden"); }
      if (cercoStatusHint) { cercoStatusHint.textContent = notificarWS ? "Cerco limpiado." : ""; }

      alActualizarArea(0.0);
      if (notificarWS) {
        enviarMensajeWS({ tipo: "limpiar_cerco" });
      }
      sincronizarFlujoYBotones();
    }

    // Eventos de botones de herramientas y arrastre de vértices en vivo sobre el canvas
    if (btnDibujarCerco) {
      btnDibujarCerco.addEventListener("click", function () {
        sincronizarDimensiones();
        modoCerco = "DIBUJANDO";
        vertices = [];
        cajasActivas = [];
        estadoVisualCerco = "verde";
        sincronizarBadgeEstadoCerco();
        if (alLimpiarDetecciones) { alLimpiarDetecciones(); }

        btnDibujarCerco.classList.add("btn-active-tool");
        if (btnEditarCerco) {
          btnEditarCerco.classList.remove("btn-active-tool");
          setEditarLabel("Editar Cerco");
          btnEditarCerco.disabled = true;
        }
        if (btnCerrarCerco) { btnCerrarCerco.disabled = true; }
        if (btnLimpiarCerco) { btnLimpiarCerco.disabled = false; }

        canvasElement.className = "stage-canvas cursor-draw";
        cursorTeclado = { x: 0.5, y: 0.5 };
        cursorTecladoActivo = false;
        if (cercoVerticesBadge) {
          cercoVerticesBadge.classList.remove("hidden");
          cercoVerticesBadge.textContent = "0 / 6 vértices";
        }
        if (cercoStatusHint) {
          cercoStatusHint.textContent = "Haga clic o use las flechas y Espacio para colocar de 4 a 6 vértices.";
        }
        actualizarAriaCanvas();
        renderizarLienzo();
        if (canvasElement && canvasElement.focus) { canvasElement.focus(); }
      });
    }

    if (btnCerrarCerco) {
      btnCerrarCerco.addEventListener("click", cerrarPoligonoCerco);
    }

      if (btnEditarCerco) {
        btnEditarCerco.addEventListener("click", function () {
          if (modoCerco === "CERRADO") {
            modoCerco = "EDITANDO";
            btnEditarCerco.classList.add("btn-active-tool");
            btnEditarCerco.setAttribute("aria-pressed", "true");
            setEditarLabel("Finalizar");
            canvasElement.className = "stage-canvas cursor-edit";
            if (cercoStatusHint) {
              cercoStatusHint.textContent = "Arrastre cualquier vértice o use Tab y flechas para ajustar la zona y presione Finalizar.";
            }
            if (canvasElement && canvasElement.focus) { canvasElement.focus(); }
          } else if (modoCerco === "EDITANDO") {
            modoCerco = "CERRADO";
            btnEditarCerco.classList.remove("btn-active-tool");
            btnEditarCerco.setAttribute("aria-pressed", "false");
            setEditarLabel("Editar Cerco");
            canvasElement.className = "stage-canvas";
            if (cercoStatusHint) {
              cercoStatusHint.textContent = "Cerco reajustado y sincronizado.";
            }
            enviarMensajeWS({ tipo: "cerco_actualizado", vertices: vertices });
          }
          actualizarAriaCanvas();
          renderizarLienzo();
        });
      }

    if (btnLimpiarCerco) {
      btnLimpiarCerco.addEventListener("click", function () { limpiar(true); });
    }

    if (canvasElement) {
      function agregarVerticeDibujo(pt, permitirCierrePorCercania) {
        if (permitirCierrePorCercania && vertices.length >= 4 && encontrarVerticeCercano(pt, 22) === 0) {
          cerrarPoligonoCerco();
          return;
        }
        if (vertices.length >= 6) {
          if (cercoStatusHint) {
            cercoStatusHint.textContent = "Alcanzó el máximo de 6 vértices. Presione Cerrar Cerco o Enter.";
          }
          return;
        }

        vertices.push(pt);
        if (cercoVerticesBadge) { cercoVerticesBadge.textContent = vertices.length + " / 6 vértices"; }

        if (vertices.length >= 4) {
          if (btnCerrarCerco) { btnCerrarCerco.disabled = false; }
          if (cercoStatusHint) {
            cercoStatusHint.textContent = "Vértice " + vertices.length + " colocado. Presione Cerrar Cerco o Enter, o agregue hasta 6 puntos.";
          }
        } else if (cercoStatusHint) {
          cercoStatusHint.textContent = "Vértice " + vertices.length + " colocado. Mínimo 4; Backspace deshace.";
        }

        if (vertices.length === 6) {
          cerrarPoligonoCerco();
          return;
        }
        actualizarAriaCanvas();
        renderizarLienzo();
      }

      canvasElement.addEventListener("click", function (event) {
        if (modoCerco !== "DIBUJANDO") { return; }
        cursorTecladoActivo = false;
        agregarVerticeDibujo(obtenerPuntoCanvas(event), true);
      });

      // Atajos de teclado accesibles sobre el lienzo del cerco (WCAG 2.1.1 / Nielsen #3 y #7)
      canvasElement.addEventListener("keydown", function (ev) {
        if (modoCerco === "DIBUJANDO") {
          if (ev.key === "ArrowUp" || ev.key === "ArrowDown" || ev.key === "ArrowLeft" || ev.key === "ArrowRight") {
            ev.preventDefault();
            cursorTecladoActivo = true;
            var pasoDib = ev.shiftKey ? 0.05 : 0.02;
            cursorTeclado = {
              x: Math.max(0.02, Math.min(0.98, cursorTeclado.x + (ev.key === "ArrowRight" ? pasoDib : (ev.key === "ArrowLeft" ? -pasoDib : 0)))),
              y: Math.max(0.02, Math.min(0.98, cursorTeclado.y + (ev.key === "ArrowDown" ? pasoDib : (ev.key === "ArrowUp" ? -pasoDib : 0))))
            };
            if (cercoStatusHint) {
              cercoStatusHint.textContent = "Mira en " + Math.round(cursorTeclado.x * 100) + "% horizontal, " + Math.round(cursorTeclado.y * 100) + "% vertical. Presione Espacio para colocar vértice.";
            }
            renderizarLienzo();
          } else if (ev.key === " " || ev.code === "Space") {
            ev.preventDefault();
            cursorTecladoActivo = true;
            agregarVerticeDibujo({ x: cursorTeclado.x, y: cursorTeclado.y }, false);
          } else if ((ev.key === "Backspace" || ev.key === "Delete") && vertices.length > 0) {
            ev.preventDefault();
            vertices.pop();
            if (cercoVerticesBadge) { cercoVerticesBadge.textContent = vertices.length + " / 6 vértices"; }
            if (btnCerrarCerco) { btnCerrarCerco.disabled = vertices.length < 4; }
            if (cercoStatusHint) {
              cercoStatusHint.textContent = vertices.length > 0
                ? ("Último vértice deshecho. Quedan " + vertices.length + " de 6 vértices.")
                : "Sin vértices marcados. Haga clic o use las flechas y Espacio para trazar de 4 a 6 puntos.";
            }
            actualizarAriaCanvas();
            renderizarLienzo();
          } else if (ev.key === "Enter" && vertices.length >= 4) {
            ev.preventDefault();
            cursorTecladoActivo = false;
            cerrarPoligonoCerco();
          } else if (ev.key === "Escape") {
            ev.preventDefault();
            cursorTecladoActivo = false;
            limpiar(false);
          }
        } else if (modoCerco === "EDITANDO") {
          if (ev.key === "Escape") {
            ev.preventDefault();
            if (btnEditarCerco) { btnEditarCerco.click(); }
          } else if (ev.key === "Tab" && vertices.length >= 4) {
            if (!ev.shiftKey && verticeTecladoIdx < vertices.length - 1) {
              ev.preventDefault();
              verticeTecladoIdx += 1;
              renderizarLienzo();
            } else if (ev.shiftKey && verticeTecladoIdx > 0) {
              ev.preventDefault();
              verticeTecladoIdx -= 1;
              renderizarLienzo();
            }
          } else if (
            vertices.length >= 4 &&
            (ev.key === "ArrowUp" || ev.key === "ArrowDown" || ev.key === "ArrowLeft" || ev.key === "ArrowRight")
          ) {
            ev.preventDefault();
            var idxK = Math.max(0, Math.min(vertices.length - 1, verticeTecladoIdx));
            var paso = ev.shiftKey ? 0.04 : 0.015;
            var dx = ev.key === "ArrowRight" ? paso : (ev.key === "ArrowLeft" ? -paso : 0);
            var dy = ev.key === "ArrowDown" ? paso : (ev.key === "ArrowUp" ? -paso : 0);
            var previo = { x: vertices[idxK].x, y: vertices[idxK].y };
            vertices[idxK] = {
              x: Math.max(0.0, Math.min(1.0, previo.x + dx)),
              y: Math.max(0.0, Math.min(1.0, previo.y + dy))
            };
            var errTecla = validarGeometriaPoligono(vertices);
            if (errTecla) {
              vertices[idxK] = previo;
              if (window.VI && window.VI.showToast) { window.VI.showToast(errTecla, "error", 3500); }
            } else {
              alActualizarArea(calcularAreaShoelace(vertices));
              enviarMensajeWS({ tipo: "cerco_actualizado", vertices: vertices });
            }
            renderizarLienzo();
          }
        }
      });

      canvasElement.addEventListener("pointerdown", function (event) {
        if (modoCerco !== "EDITANDO") { return; }
        var idx = encontrarVerticeCercano(obtenerPuntoCanvas(event), 18);
        if (idx !== -1) {
          arrastrandoIdx = idx;
          verticeTecladoIdx = idx;
          verticePrevioArrastre = { x: vertices[idx].x, y: vertices[idx].y };
          if (canvasElement.setPointerCapture) {
            try { canvasElement.setPointerCapture(event.pointerId); } catch (e) { /* ignorado */ }
          }
          canvasElement.className = "stage-canvas cursor-dragging";
        }
      });

      canvasElement.addEventListener("pointermove", function (event) {
        if (modoCerco === "DIBUJANDO" && cursorTecladoActivo) {
          cursorTecladoActivo = false;
          renderizarLienzo();
          return;
        }
        if (modoCerco === "EDITANDO" && arrastrandoIdx !== null) {
          vertices[arrastrandoIdx] = obtenerPuntoCanvas(event);
          alActualizarArea(calcularAreaShoelace(vertices));
          renderizarLienzo();
        }
      });

      function finalizarArrastre(event) {
        if (modoCerco === "EDITANDO" && arrastrandoIdx !== null) {
          var idxSoltado = arrastrandoIdx;
          if (canvasElement.releasePointerCapture && event && event.pointerId !== undefined) {
            try { canvasElement.releasePointerCapture(event.pointerId); } catch (e) { /* ignorado */ }
          }
          var errDrag = validarGeometriaPoligono(vertices);
          if (errDrag && verticePrevioArrastre) {
            vertices[idxSoltado] = verticePrevioArrastre;
            alActualizarArea(calcularAreaShoelace(vertices));
            if (window.VI && window.VI.showToast) { window.VI.showToast(errDrag, "error", 4000); }
            renderizarLienzo();
          } else {
            enviarMensajeWS({ tipo: "cerco_actualizado", vertices: vertices });
          }
          arrastrandoIdx = null;
          verticePrevioArrastre = null;
          canvasElement.className = "stage-canvas cursor-edit";
        }
      }

      canvasElement.addEventListener("pointerup", finalizarArrastre);
      canvasElement.addEventListener("pointercancel", finalizarArrastre);
    }

    window.addEventListener("resize", sincronizarDimensiones);

    // Interfaz pública del controlador expuesta hacia monitoreo.js
    return {
      sincronizarDimensiones: sincronizarDimensiones,
      limpiar: limpiar,
      estaCerradoOEditando: function () {
        return (modoCerco === "CERRADO" || modoCerco === "EDITANDO") && vertices.length >= 4;
      },
      habilitarAlConectar: function () {
        if (canvasElement) { canvasElement.classList.remove("hidden"); }
        if (btnDibujarCerco) { btnDibujarCerco.disabled = false; }
        sincronizarDimensiones();
        sincronizarFlujoYBotones();
      },
      sincronizarConServidorSiCerrado: function () {
        if (vertices.length >= 4 && modoCerco === "CERRADO") {
          enviarMensajeWS({ tipo: "cerco_actualizado", vertices: vertices });
        }
      },
      actualizarEstadoServidor: function (nuevoEstado) {
        var normalizado = normalizarEstadoCerco(nuevoEstado);
        if (normalizado) {
          estadoVisualCerco = normalizado;
          sincronizarBadgeEstadoCerco();
          renderizarLienzo();
        }
      },
      obtenerEstadoActual: function () {
        return estadoVisualCerco;
      },
      obtenerSnapshot: function () {
        return {
          modoCerco: modoCerco === "EDITANDO" ? "CERRADO" : modoCerco,
          vertices: vertices.map(function (pt) { return { x: pt.x, y: pt.y }; })
        };
      },
      restaurarSnapshot: function (snap) {
        if (!snap || !Array.isArray(snap.vertices) || snap.vertices.length === 0) { return; }
        vertices = snap.vertices.slice(0, 6).map(function (pt) {
          return { x: Number(pt.x) || 0, y: Number(pt.y) || 0 };
        });
        if (cercoVerticesBadge) {
          cercoVerticesBadge.textContent = vertices.length + " / 6 vértices";
          cercoVerticesBadge.classList.remove("hidden");
        }
        if (snap.modoCerco === "CERRADO" && vertices.length >= 4) {
          cerrarPoligonoCerco();
          return;
        }
        modoCerco = "DIBUJANDO";
        if (canvasElement) { canvasElement.className = "stage-canvas cursor-draw"; }
        if (btnDibujarCerco) {
          btnDibujarCerco.classList.add("btn-active-tool");
          btnDibujarCerco.setAttribute("aria-pressed", "true");
        }
        if (btnCerrarCerco) { btnCerrarCerco.disabled = vertices.length < 4; }
        if (btnLimpiarCerco) { btnLimpiarCerco.disabled = false; }
        actualizarAriaCanvas();
        renderizarLienzo();
      },
      actualizarDetecciones: function (nuevasCajas, nuevoEstado) {
        cajasActivas = Array.isArray(nuevasCajas) ? nuevasCajas : [];
        var normalizado = normalizarEstadoCerco(nuevoEstado);
        if (normalizado) {
          estadoVisualCerco = normalizado;
          sincronizarBadgeEstadoCerco();
        }
        renderizarLienzo();
      }
    };
  }

  window.VICerco = { crearControladorCerco: crearControladorCerco };
})();
