/* Selector de fecha editorial personalizado en español (DESIGN.md: crema, tinta, naranja, 0 sombras).
 * Soporta marcado sutil de fechas que contienen alertas, atajo Hoy/Limpiar y cierre con Escape.
 */
(function () {
  "use strict";

  var MESES = [
    "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
    "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"
  ];
  var DIAS_SEM = ["Lu", "Ma", "Mi", "Ju", "Vi", "Sá", "Do"];

  function pad2(n) { return n < 10 ? ("0" + n) : String(n); }

  function aIso(year, month, day) {
    return year + "-" + pad2(month + 1) + "-" + pad2(day);
  }

  function formatearVisible(iso) {
    if (!iso) { return "Todas las fechas"; }
    var p = iso.split("-");
    return p.length === 3 ? (p[2] + "/" + p[1] + "/" + p[0]) : iso;
  }

  function crearSelectorFecha(opciones) {
    var contenedor = opciones.contenedor;
    var btnTrigger = opciones.btnTrigger;
    var labelTrigger = opciones.labelTrigger;
    var inputOculto = opciones.inputOculto;
    var popover = opciones.popover;
    var onChange = opciones.onChange;

    var hoy = new Date();
    var hoyIso = aIso(hoy.getFullYear(), hoy.getMonth(), hoy.getDate());
    var vistaAnio = hoy.getFullYear();
    var vistaMes = hoy.getMonth();
    var valorIso = "";
    var fechasConEventos = {};

    function cerrar(devolverFoco) {
      if (!popover || !btnTrigger) { return; }
      popover.classList.add("hidden");
      btnTrigger.setAttribute("aria-expanded", "false");
      if (devolverFoco) { btnTrigger.focus(); }
    }

    function establecerValor(nuevoIso, dispararEvento) {
      valorIso = nuevoIso || "";
      if (inputOculto) { inputOculto.value = valorIso; }
      if (labelTrigger) {
        labelTrigger.textContent = formatearVisible(valorIso);
        labelTrigger.classList.toggle("hist-date-placeholder", !valorIso);
      }
      if (valorIso) {
        var p = valorIso.split("-");
        if (p.length === 3) {
          vistaAnio = parseInt(p[0], 10) || hoy.getFullYear();
          vistaMes = Math.max(0, Math.min(11, (parseInt(p[1], 10) || 1) - 1));
        }
      }
      if (dispararEvento && onChange) { onChange(valorIso); }
    }

    function construirCeldaDia(year, month, day, otroMes) {
      var iso = aIso(year, month, day);
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "cal-day";
      if (otroMes) { btn.classList.add("cal-day-outside"); }
      if (iso === hoyIso) { btn.classList.add("cal-day-today"); }
      if (iso === valorIso) {
        btn.classList.add("cal-day-selected");
        btn.setAttribute("aria-pressed", "true");
      }
      if (fechasConEventos[iso]) { btn.classList.add("cal-day-has-events"); }
      btn.setAttribute("aria-label", day + " de " + MESES[month] + " de " + year);

      var num = document.createElement("span");
      num.textContent = String(day);
      btn.appendChild(num);

      if (fechasConEventos[iso]) {
        var dot = document.createElement("span");
        dot.className = "cal-day-dot";
        dot.setAttribute("aria-hidden", "true");
        btn.appendChild(dot);
      }

      btn.addEventListener("click", function () {
        establecerValor(iso, true);
        cerrar(true);
      });
      return btn;
    }

    function renderizar() {
      if (!popover) { return; }
      popover.textContent = "";

      var head = document.createElement("div");
      head.className = "cal-head";

      var btnPrev = document.createElement("button");
      btnPrev.type = "button";
      btnPrev.className = "cal-nav-btn";
      btnPrev.setAttribute("aria-label", "Mes anterior");
      btnPrev.textContent = "\u2039";
      btnPrev.addEventListener("click", function () {
        vistaMes -= 1;
        if (vistaMes < 0) { vistaMes = 11; vistaAnio -= 1; }
        renderizar();
      });

      var titulo = document.createElement("span");
      titulo.className = "cal-month-title";
      titulo.textContent = MESES[vistaMes] + " " + vistaAnio;

      var btnNext = document.createElement("button");
      btnNext.type = "button";
      btnNext.className = "cal-nav-btn";
      btnNext.setAttribute("aria-label", "Mes siguiente");
      btnNext.textContent = "\u203A";
      btnNext.addEventListener("click", function () {
        vistaMes += 1;
        if (vistaMes > 11) { vistaMes = 0; vistaAnio += 1; }
        renderizar();
      });

      head.appendChild(btnPrev);
      head.appendChild(titulo);
      head.appendChild(btnNext);
      popover.appendChild(head);

      var body = document.createElement("div");
      body.className = "cal-body";

      var weekdays = document.createElement("div");
      weekdays.className = "cal-grid cal-weekdays";
      DIAS_SEM.forEach(function (d) {
        var s = document.createElement("span");
        s.className = "cal-weekday";
        s.textContent = d;
        weekdays.appendChild(s);
      });
      body.appendChild(weekdays);

      var grid = document.createElement("div");
      grid.className = "cal-grid";
      var primerDia = new Date(vistaAnio, vistaMes, 1);
      var offset = (primerDia.getDay() + 6) % 7; // Lunes = 0
      var diasMes = new Date(vistaAnio, vistaMes + 1, 0).getDate();
      var diasMesAnt = new Date(vistaAnio, vistaMes, 0).getDate();

      var prevAnio = vistaMes === 0 ? (vistaAnio - 1) : vistaAnio;
      var prevMes = vistaMes === 0 ? 11 : (vistaMes - 1);
      for (var i = offset - 1; i >= 0; i--) {
        grid.appendChild(construirCeldaDia(prevAnio, prevMes, diasMesAnt - i, true));
      }
      for (var d = 1; d <= diasMes; d++) {
        grid.appendChild(construirCeldaDia(vistaAnio, vistaMes, d, false));
      }
      var nextAnio = vistaMes === 11 ? (vistaAnio + 1) : vistaAnio;
      var nextMes = vistaMes === 11 ? 0 : (vistaMes + 1);
      var totalCeldas = offset + diasMes;
      var restantes = (7 - (totalCeldas % 7)) % 7;
      for (var r = 1; r <= restantes; r++) {
        grid.appendChild(construirCeldaDia(nextAnio, nextMes, r, true));
      }

      body.appendChild(grid);
      popover.appendChild(body);

      var foot = document.createElement("div");
      foot.className = "cal-foot";

      var btnLimpiar = document.createElement("button");
      btnLimpiar.type = "button";
      btnLimpiar.className = "cal-foot-btn";
      btnLimpiar.textContent = "Limpiar";
      btnLimpiar.addEventListener("click", function () {
        establecerValor("", true);
        cerrar(true);
      });

      var btnHoy = document.createElement("button");
      btnHoy.type = "button";
      btnHoy.className = "cal-foot-btn cal-foot-btn-primary";
      btnHoy.textContent = "Hoy";
      btnHoy.addEventListener("click", function () {
        establecerValor(hoyIso, true);
        cerrar(true);
      });

      foot.appendChild(btnLimpiar);
      foot.appendChild(btnHoy);
      popover.appendChild(foot);
    }

    function abrir() {
      if (!popover || !btnTrigger) { return; }
      renderizar();
      popover.classList.remove("hidden");
      btnTrigger.setAttribute("aria-expanded", "true");
    }

    if (btnTrigger) {
      btnTrigger.addEventListener("click", function (ev) {
        ev.stopPropagation();
        if (popover && popover.classList.contains("hidden")) {
          abrir();
        } else {
          cerrar(false);
        }
      });
    }

    document.addEventListener("click", function (ev) {
      if (contenedor && !contenedor.contains(ev.target)) { cerrar(false); }
    });

    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape" && popover && !popover.classList.contains("hidden")) {
        ev.preventDefault();
        cerrar(true);
      }
    });

    establecerValor("", false);

    return {
      obtenerValor: function () { return valorIso; },
      limpiar: function (disparar) { establecerValor("", Boolean(disparar)); },
      marcarFechasConEventos: function (listaIso) {
        fechasConEventos = {};
        (listaIso || []).forEach(function (iso) { if (iso) { fechasConEventos[iso] = true; } });
        if (popover && !popover.classList.contains("hidden")) { renderizar(); }
      }
    };
  }

  window.VICalendario = { crearSelectorFecha: crearSelectorFecha };
})();
