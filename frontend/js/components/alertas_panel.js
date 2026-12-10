/* Controlador modular de Alertas en Tiempo Real (Figura 9) y Visor Fotográfico (Figura 10).
 * Cumple US-08 / RF-13 / RF-14 / CP-06: agrega tarjetas al confirmarse alertas en MongoDB,
 * consulta el detalle completo por GET /api/alertas/{id}, despliega el modal ampliado
 * y habilita la descarga directa de la imagen .JPG sin interrumpir el video en vivo.
 */
(function () {
  "use strict";

  var MAX_TARJETAS_SESION = 30;

  // --- Utilidades de formato para track_id, fecha/hora local y tiempo de estancia ---
  function dosDigitos(valor) {
    var txt = String(Math.floor(Math.max(0, Number(valor) || 0)));
    return txt.length < 2 ? ("0" + txt) : txt;
  }

  function formatearCodigoId(trackId) {
    var num = Number(trackId);
    if (!Number.isFinite(num) || num < 0) { return "id00"; }
    return "id" + dosDigitos(Math.round(num));
  }

  function formatearTrackId(trackId) {
    var num = Number(trackId);
    if (!Number.isFinite(num) || num < 0) { return "Peatón ID #00"; }
    return "Peatón ID #" + dosDigitos(Math.round(num));
  }

  function obtenerFechaHoraLocal(alerta) {
    if (alerta && alerta.fecha_evento) {
      var d = new Date(alerta.fecha_evento);
      if (!Number.isNaN(d.getTime())) {
        var dd = dosDigitos(d.getDate());
        var mm = dosDigitos(d.getMonth() + 1);
        var yyyy = String(d.getFullYear());
        var hh = dosDigitos(d.getHours());
        var min = dosDigitos(d.getMinutes());
        var ss = dosDigitos(d.getSeconds());
        return {
          fecha: dd + "/" + mm + "/" + yyyy,
          hora: hh + ":" + min + ":" + ss,
          archivo: "alerta_" + formatearCodigoId(alerta.track_id) + "_" + dd + "-" + mm + "-" + yyyy + ".jpg"
        };
      }
    }
    var fechaFallback = (alerta && alerta.fecha) ? alerta.fecha : "--/--/----";
    var fechaGuion = fechaFallback.replace(/\//g, "-");
    return {
      fecha: fechaFallback,
      hora: (alerta && alerta.hora) ? alerta.hora : "--:--:--",
      archivo: (alerta && alerta.nombre_archivo)
        ? alerta.nombre_archivo
        : ("alerta_" + formatearCodigoId(alerta ? alerta.track_id : 0) + "_" + fechaGuion + ".jpg")
    };
  }

  function formatearEstanciaCorta(seg) {
    var num = Number(seg);
    return "Estancia: " + (Number.isFinite(num) ? num.toFixed(1) : "0.0") + " s";
  }

  function formatearEstanciaLarga(seg) {
    var num = Number(seg);
    return (Number.isFinite(num) ? num.toFixed(1) : "0.0") + " segundos";
  }

  // --- Controlador del panel lateral de alertas y modal visor de capturas .jpg ---
  function crearControladorAlertas(opciones) {
    var contenedorLista = opciones.contenedorLista;
    var estadoVacio = opciones.estadoVacio;
    var modalOverlay = opciones.modalOverlay;
    var modalImagen = opciones.modalImagen;
    var nodoTrackId = opciones.nodoTrackId;
    var nodoMotivo = opciones.nodoMotivo;
    var nodoTiempo = opciones.nodoTiempo;
    var nodoFecha = opciones.nodoFecha;
    var nodoHora = opciones.nodoHora;
    var nodoArchivo = opciones.nodoArchivo;
    var nodoEstadoCarga = opciones.nodoEstadoCarga;
    var btnDescargar = opciones.btnDescargar;
    var btnCerrar = opciones.btnCerrar;
    var btnCerrarX = opciones.btnCerrarX;
    var obtenerToken = opciones.obtenerToken;

    var alertasPorId = {};
    var alertaAbierta = null;
    var focusTrap = (window.VI && window.VI.createFocusTrap && modalOverlay)
      ? window.VI.createFocusTrap(modalOverlay, cerrarVisor)
      : null;

    // Gestión del modal ampliado (consulta a /api/alertas/{id}, cierre y descarga .jpg)
    function poblarModal(alerta) {
      var tiempoLocal = obtenerFechaHoraLocal(alerta);
      alertaAbierta = Object.assign({}, alerta, { nombre_archivo: tiempoLocal.archivo });
      if (modalImagen) {
        modalImagen.src = alerta.captura_jpg || "";
      }
      if (nodoTrackId) { nodoTrackId.textContent = formatearTrackId(alerta.track_id); }
      if (nodoMotivo) { nodoMotivo.textContent = alerta.motivo_alerta || "Merodeo confirmado"; }
      if (nodoTiempo) { nodoTiempo.textContent = formatearEstanciaLarga(alerta.tiempo_estancia_seg); }
      if (nodoFecha) { nodoFecha.textContent = tiempoLocal.fecha; }
      if (nodoHora) { nodoHora.textContent = tiempoLocal.hora; }
      if (nodoArchivo) { nodoArchivo.textContent = tiempoLocal.archivo; }
      if (btnDescargar) { btnDescargar.disabled = !alerta.captura_jpg; }
    }

    function abrirVisor(alertaBase) {
      if (!modalOverlay || !alertaBase) { return; }
      poblarModal(alertaBase);
      if (nodoEstadoCarga) { nodoEstadoCarga.textContent = ""; }
      modalOverlay.classList.remove("hidden");
      if (focusTrap) { focusTrap.activate(); }

      // Consultar desde MongoDB local para asegurar evidencia íntegra y propiedad (RF-14 / CP-06)
      var token = obtenerToken ? obtenerToken() : "";
      if (!alertaBase.id || !token) { return; }

      if (nodoEstadoCarga) { nodoEstadoCarga.textContent = "Verificando registro en base de datos..."; }
      fetch("/api/alertas/" + encodeURIComponent(alertaBase.id), {
        headers: { "Authorization": "Bearer " + token }
      })
        .then(function (res) {
          if (!res.ok) { throw new Error("No se pudo recuperar el registro."); }
          return res.json();
        })
        .then(function (detalle) {
          alertasPorId[detalle.id] = detalle;
          if (alertaAbierta && alertaAbierta.id === detalle.id) {
            poblarModal(detalle);
          }
          if (nodoEstadoCarga) { nodoEstadoCarga.textContent = ""; }
        })
        .catch(function () {
          if (nodoEstadoCarga) {
            nodoEstadoCarga.textContent = "Mostrando captura en memoria de sesión.";
          }
        });
    }

    function cerrarVisor() {
      if (!modalOverlay) { return; }
      modalOverlay.classList.add("hidden");
      alertaAbierta = null;
      if (focusTrap) { focusTrap.deactivate(); }
    }

    function descargarCapturaActual() {
      if (!alertaAbierta || !alertaAbierta.captura_jpg) { return; }
      var enlace = document.createElement("a");
      enlace.href = alertaAbierta.captura_jpg;
      enlace.download = alertaAbierta.nombre_archivo || "alerta_evidencia.jpg";
      document.body.appendChild(enlace);
      enlace.click();
      document.body.removeChild(enlace);
    }

    // Construcción segura de tarjetas DOM (sin innerHTML) e inserción en la lista de alertas
    function crearTarjetaAlerta(alerta) {
      var card = document.createElement("article");
      card.className = "alerta-card";
      if (alerta.id) { card.setAttribute("data-alerta-id", alerta.id); }

      var top = document.createElement("div");
      top.className = "alerta-card-top";

      var thumb = document.createElement("img");
      thumb.className = "alerta-thumb";
      thumb.alt = "Captura de alerta de " + formatearTrackId(alerta.track_id) + " (" + (alerta.motivo_alerta || "Merodeo confirmado") + ")";
      if (alerta.captura_jpg) { thumb.src = alerta.captura_jpg; }

      var meta = document.createElement("div");
      meta.className = "alerta-meta";

      var tiempoLocal = obtenerFechaHoraLocal(alerta);
      var head = document.createElement("div");
      head.className = "alerta-meta-head";
      head.textContent = formatearTrackId(alerta.track_id) + " | " + tiempoLocal.hora;

      var motivo = document.createElement("div");
      motivo.className = "alerta-meta-motivo";
      motivo.textContent = alerta.motivo_alerta || "Merodeo confirmado";

      var estancia = document.createElement("div");
      estancia.className = "alerta-meta-estancia";
      estancia.textContent = formatearEstanciaCorta(alerta.tiempo_estancia_seg);

      meta.appendChild(head);
      meta.appendChild(motivo);
      meta.appendChild(estancia);

      top.appendChild(thumb);
      top.appendChild(meta);

      var btnVer = document.createElement("button");
      btnVer.type = "button";
      btnVer.className = "btn btn-secondary btn-block alerta-btn-ver";
      btnVer.textContent = "Ver Captura";
      btnVer.setAttribute("aria-label", "Ver captura de " + formatearTrackId(alerta.track_id) + " de las " + tiempoLocal.hora);
      btnVer.addEventListener("click", function () {
        var registro = (alerta.id && alertasPorId[alerta.id]) ? alertasPorId[alerta.id] : alerta;
        abrirVisor(registro);
      });

      card.appendChild(top);
      card.appendChild(btnVer);
      return card;
    }

    function agregarAlerta(alerta) {
      if (!alerta || !contenedorLista) { return; }
      if (alerta.id) {
        if (alertasPorId[alerta.id]) { return; }
        alertasPorId[alerta.id] = alerta;
      }

      if (estadoVacio) { estadoVacio.classList.add("hidden"); }
      contenedorLista.classList.remove("hidden");

      var tarjeta = crearTarjetaAlerta(alerta);
      if (contenedorLista.firstChild) {
        contenedorLista.insertBefore(tarjeta, contenedorLista.firstChild);
      } else {
        contenedorLista.appendChild(tarjeta);
      }

      while (contenedorLista.children.length > MAX_TARJETAS_SESION) {
        contenedorLista.removeChild(contenedorLista.lastChild);
      }
    }

    if (btnCerrar) { btnCerrar.addEventListener("click", cerrarVisor); }
    if (btnCerrarX) { btnCerrarX.addEventListener("click", cerrarVisor); }
    if (btnDescargar) { btnDescargar.addEventListener("click", descargarCapturaActual); }

    if (modalOverlay) {
      modalOverlay.addEventListener("click", function (ev) {
        if (ev.target === modalOverlay) { cerrarVisor(); }
      });
    }

    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape" && modalOverlay && !modalOverlay.classList.contains("hidden")) {
        cerrarVisor();
      }
    });

    return {
      agregarAlerta: agregarAlerta,
      abrirVisor: abrirVisor,
      cerrarVisor: cerrarVisor
    };
  }

  window.VIAlertas = { crearControladorAlertas: crearControladorAlertas };
})();
