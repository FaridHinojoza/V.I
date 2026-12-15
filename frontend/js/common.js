/* Utilidades compartidas del frontend V.I (sin innerHTML: solo textContent). */
(function () {
  "use strict";

  var TOKEN_KEY = "vi_jwt_token";

  /* ---- Validación del lado cliente (defensa en profundidad; el servidor revalida) ---- */

  // Operadores NoSQL ($ne, $gt, $where, ...) y objetos JSON con prefijo $.
  var NOSQL_RE = /\$(?:ne|eq|gt|gte|lt|lte|in|nin|not|nor|or|and|where|regex|exists|expr|function)\b|\{\s*["']\$/i;
  // Patrones típicos de inyección SQL.
  var SQLI_RE = /['"]\s*(?:or|and)\s*['"\d]|['"]\s*=\s*['"]|\b1\s*=\s*1\b|;\s*--|\/\*|\*\/|;\s*(?:drop|select|insert|update|delete)\b|\bunion\s+(?:all\s+)?select\b|\bdrop\s+(?:table|database)\b/i;
  // XSS: etiquetas, manejadores de eventos (onerror, onload, ...) y URIs javascript:.
  var XSS_RE = /[<>]|<script|onerror\s*=|onload\s*=|\bon[a-z]{2,20}\s*=|(?:javascript|vbscript)\s*:|data\s*:\s*text\/html/i;
  var CONTROL_RE = /[\x00-\x1f\x7f]/;

  var USUARIO_RE = /^[A-Za-z0-9_.-]{2,50}$/;
  var EMAIL_RE = /^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,54}\.[A-Za-z]{2,24}$/;
  var CODIGO_RE = /^[0-9]{6}$/;

  function hasUnsafeContent(value, allowLeadingDollar) {
    if (CONTROL_RE.test(value)) { return true; }
    if (!allowLeadingDollar && value.replace(/^\s+/, "").charAt(0) === "$") { return true; }
    return NOSQL_RE.test(value) || SQLI_RE.test(value) || XSS_RE.test(value);
  }

  function validateUsuario(value) {
    if (value === "") { return "El usuario es obligatorio."; }
    if (hasUnsafeContent(value, false)) { return "El usuario contiene caracteres no permitidos."; }
    if (!USUARIO_RE.test(value)) { return "Use de 2 a 50 caracteres: letras, números, punto, guion o guion bajo."; }
    return "";
  }

  function validatePassword(value, minChars) {
    if (value === "" || value.trim() === "") { return "La contraseña es obligatoria."; }
    if (hasUnsafeContent(value, true)) { return "La contraseña contiene caracteres o patrones no permitidos."; }
    if (value.length < minChars) { return "La contraseña debe tener al menos " + minChars + " caracteres."; }
    if (new TextEncoder().encode(value).length > 72) {
      return "La contraseña es demasiado larga (máximo 72 caracteres estándar; menos con tildes o símbolos). Acórtela e intente nuevamente.";
    }
    return "";
  }

  function validateEmail(value) {
    if (value === "") { return "El correo electrónico es obligatorio."; }
    if (hasUnsafeContent(value, false)) { return "El correo contiene caracteres no permitidos."; }
    if (value.length > 120 || value.indexOf("..") !== -1 || !EMAIL_RE.test(value)) {
      return "Ingrese un correo electrónico válido.";
    }
    return "";
  }

  function validateCodigo(value) {
    if (!CODIGO_RE.test(value)) { return "El código debe contener exactamente 6 dígitos."; }
    return "";
  }

  /* ---- Sesión: solo sessionStorage ---- */

  var GUIA_SESSION_PREFIX = "vi_guia_finalizada_";
  var MONITOREO_STATE_KEY = "vi_monitoreo_estado";
  var MONITOREO_MODO_PREFIX = "vi_monitoreo_modo_";

  function saveMonitoreoState(state) {
    try {
      window.sessionStorage.setItem(MONITOREO_STATE_KEY, JSON.stringify(state || {}));
    } catch (e) { /* ignorado */ }
  }

  function loadMonitoreoState(usuario) {
    try {
      var raw = window.sessionStorage.getItem(MONITOREO_STATE_KEY);
      if (!raw) { return null; }
      var parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object") { return null; }
      if (parsed.usuario && usuario && parsed.usuario !== usuario) { return null; }
      return parsed;
    } catch (e) {
      return null;
    }
  }

  function saveMonitoreoModeState(modo, state) {
    if (!modo) { return; }
    try {
      window.sessionStorage.setItem(MONITOREO_MODO_PREFIX + modo, JSON.stringify(state || {}));
    } catch (e) { /* ignorado */ }
  }

  function loadMonitoreoModeState(modo, usuario) {
    if (!modo) { return null; }
    try {
      var raw = window.sessionStorage.getItem(MONITOREO_MODO_PREFIX + modo);
      if (!raw) { return null; }
      var parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object") { return null; }
      if (parsed.usuario && usuario && parsed.usuario !== usuario) { return null; }
      return parsed;
    } catch (e) {
      return null;
    }
  }

  function clearMonitoreoModeState(modo) {
    if (!modo) { return; }
    try { window.sessionStorage.removeItem(MONITOREO_MODO_PREFIX + modo); } catch (e) { /* ignorado */ }
  }

  function clearMonitoreoState() {
    try {
      window.sessionStorage.removeItem(MONITOREO_STATE_KEY);
      window.sessionStorage.removeItem(MONITOREO_MODO_PREFIX + "local");
      window.sessionStorage.removeItem(MONITOREO_MODO_PREFIX + "rtsp");
      window.sessionStorage.removeItem("vi_alertas_sesion");
    } catch (e) { /* ignorado */ }
  }

  function clearGuideSessionFlags() {
    try {
      var keys = [];
      for (var i = 0; i < window.sessionStorage.length; i++) {
        var k = window.sessionStorage.key(i);
        if (k && k.indexOf(GUIA_SESSION_PREFIX) === 0) {
          keys.push(k);
        }
      }
      for (var j = 0; j < keys.length; j++) {
        window.sessionStorage.removeItem(keys[j]);
      }
    } catch (e) { /* ignorado */ }
  }

  function clearEvaluacionDraft() {
    try {
      if (!window.indexedDB) { return; }
      var req = window.indexedDB.open("vi_evaluacion_state", 1);
      req.onupgradeneeded = function (ev) {
        var db = ev.target.result;
        if (!db.objectStoreNames.contains("estado")) {
          db.createObjectStore("estado");
        }
      };
      req.onsuccess = function (ev) {
        var db = ev.target.result;
        try {
          if (db.objectStoreNames.contains("estado")) {
            var tx = db.transaction("estado", "readwrite");
            tx.objectStore("estado").delete("activo");
          }
        } catch (err) { /* ignorado */ }
        db.close();
      };
    } catch (e) { /* ignorado */ }
  }

  function getToken() {
    try { return window.sessionStorage.getItem(TOKEN_KEY); } catch (e) { return null; }
  }
  function setToken(token) {
    clearGuideSessionFlags();
    clearEvaluacionDraft();
    clearMonitoreoState();
    try { window.sessionStorage.setItem(TOKEN_KEY, token); } catch (e) { /* ignorado */ }
  }
  function clearToken() {
    clearGuideSessionFlags();
    clearEvaluacionDraft();
    clearMonitoreoState();
    try { window.sessionStorage.removeItem(TOKEN_KEY); } catch (e) { /* ignorado */ }
  }

  function decodeTokenUsername(token) {
    if (!token || typeof token !== "string") { return ""; }
    var parts = token.split(".");
    if (parts.length < 2) { return ""; }
    try {
      var b64 = parts[1].replace(/-/g, "+").replace(/_/g, "/");
      while (b64.length % 4 !== 0) { b64 += "="; }
      var raw = window.atob(b64);
      var bytes = new Uint8Array(raw.length);
      for (var i = 0; i < raw.length; i++) { bytes[i] = raw.charCodeAt(i); }
      var jsonStr = new TextDecoder("utf-8").decode(bytes);
      var payload = JSON.parse(jsonStr);
      return (payload && typeof payload.sub === "string") ? payload.sub.trim() : "";
    } catch (e) {
      return "";
    }
  }

  function setHeaderUser(usuario) {
    var clean = (typeof usuario === "string") ? usuario.trim() : "";
    if (!clean) { return; }
    var shortName = byId("header-user-name");
    var fullName = byId("user-menu-full-name");
    var trigger = byId("user-menu-trigger");
    if (shortName) { shortName.textContent = clean; }
    if (fullName) { fullName.textContent = clean; }
    if (trigger) {
      trigger.setAttribute("aria-label", "Cuenta activa: " + clean + ". Abrir menú de usuario");
    }
  }

  function setupUserMenu() {
    var container = byId("user-menu");
    var trigger = byId("user-menu-trigger");
    var dropdown = byId("user-menu-dropdown");
    if (!container || !trigger || !dropdown) { return; }

    var initialUser = decodeTokenUsername(getToken());
    if (initialUser) { setHeaderUser(initialUser); }

    function isOpen() {
      return trigger.getAttribute("aria-expanded") === "true";
    }

    function closeMenu(restoreFocus) {
      if (!isOpen()) { return; }
      trigger.setAttribute("aria-expanded", "false");
      dropdown.hidden = true;
      if (restoreFocus && typeof trigger.focus === "function") { trigger.focus(); }
    }

    function openMenu() {
      hideTooltip();
      trigger.setAttribute("aria-expanded", "true");
      dropdown.hidden = false;
    }

    trigger.addEventListener("click", function (ev) {
      ev.stopPropagation();
      if (isOpen()) { closeMenu(false); } else { openMenu(); }
    });

    trigger.addEventListener("keydown", function (ev) {
      if (ev.key === "ArrowDown" && !isOpen()) {
        ev.preventDefault();
        openMenu();
        var logoutBtn = byId("logout-button");
        if (logoutBtn) { logoutBtn.focus(); }
      }
    });

    document.addEventListener("pointerdown", function (ev) {
      if (isOpen() && !container.contains(ev.target)) {
        closeMenu(false);
      }
    });

    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape" && isOpen()) {
        ev.preventDefault();
        closeMenu(true);
      }
    });
  }

  /* ---- Red ---- */

  function postJson(url, payload) {
    return fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "Accept": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify(payload)
    }).then(function (response) {
      return response.json().catch(function () { return {}; }).then(function (data) {
        return { ok: response.ok, status: response.status, data: data };
      });
    });
  }

  /* ---- DOM seguro ---- */

  function byId(id) { return document.getElementById(id); }

  function showFieldError(inputId, message) {
    var input = byId(inputId);
    var holder = byId(inputId + "-error");
    if (input) { input.setAttribute("aria-invalid", message ? "true" : "false"); }
    if (holder) {
      holder.textContent = message || "";
      holder.hidden = !message;
    }
  }

  function showAlert(prefix, title, text) {
    var box = byId(prefix + "-alert");
    if (!box) { return; }
    if (title !== null && title !== undefined) { byId(prefix + "-alert-title").textContent = title; }
    if (text !== null && text !== undefined) { byId(prefix + "-alert-text").textContent = text; }
    box.hidden = false;
  }

  function hideAlert(prefix) {
    var box = byId(prefix + "-alert");
    if (box) { box.hidden = true; }
  }

  function setupPasswordToggles() {
    var buttons = document.querySelectorAll("[data-toggle-password]");
    Array.prototype.forEach.call(buttons, function (button) {
      var baseLabel = button.getAttribute("aria-label") || "Mostrar contraseña";
      var labelEl = button.querySelector("[data-toggle-label]");
      var eyeShow = button.querySelector(".icon-eye-show");
      var eyeHide = button.querySelector(".icon-eye-hide");
      button.addEventListener("click", function () {
        var input = byId(button.getAttribute("data-toggle-password"));
        if (!input) { return; }
        var showing = input.getAttribute("type") === "text";
        var nextLabel = showing ? baseLabel : baseLabel.replace(/^Mostrar/i, "Ocultar");
        input.setAttribute("type", showing ? "password" : "text");
        if (labelEl) {
          labelEl.textContent = showing ? "Mostrar" : "Ocultar";
        } else {
          button.textContent = showing ? "Mostrar" : "Ocultar";
        }
        if (eyeShow && eyeHide) {
          eyeShow.classList.toggle("hidden", !showing);
          eyeHide.classList.toggle("hidden", showing);
        }
        button.setAttribute("aria-pressed", showing ? "false" : "true");
        button.setAttribute("aria-label", nextLabel);
        setTooltip(button, nextLabel, false);
      });
    });
  }

  /* ---- Tooltips editoriales globales (reemplazan popups nativos del navegador) ---- */

  var tooltipNode = null;
  var tooltipTarget = null;

  function ensureTooltipNode() {
    if (tooltipNode) { return tooltipNode; }
    tooltipNode = document.createElement("div");
    tooltipNode.id = "vi-global-tooltip";
    tooltipNode.className = "vi-tooltip";
    tooltipNode.setAttribute("role", "tooltip");
    tooltipNode.setAttribute("aria-hidden", "true");
    document.body.appendChild(tooltipNode);
    return tooltipNode;
  }

  function isElementDisabled(el) {
    return Boolean(el && (el.disabled === true || el.getAttribute("aria-disabled") === "true"));
  }

  function upgradeElementTitle(el) {
    if (!el || !el.hasAttribute || !el.hasAttribute("title")) { return; }
    var raw = (el.getAttribute("title") || "").trim();
    el.removeAttribute("title");
    if (!raw) { return; }
    if (!el.hasAttribute("data-vi-tooltip") && !el.hasAttribute("data-vi-tooltip-disabled")) {
      el.setAttribute("data-vi-tooltip", raw);
    }
  }

  function resolveTooltipData(el) {
    if (!el || el.nodeType !== 1) { return null; }
    upgradeElementTitle(el);
    var disabledText = el.getAttribute("data-vi-tooltip-disabled");
    if (disabledText && isElementDisabled(el)) {
      return { el: el, text: disabledText, isDisabled: true };
    }
    var infoText = el.getAttribute("data-vi-tooltip");
    if (infoText) {
      return { el: el, text: infoText, isDisabled: false };
    }
    return null;
  }

  function findTooltipFromPoint(x, y) {
    if (typeof document.elementsFromPoint !== "function") { return null; }
    var stack = document.elementsFromPoint(x, y);
    for (var i = 0; i < stack.length; i++) {
      var el = stack[i];
      if (
        el && el.classList &&
        (el.classList.contains("guia-coach") || el.classList.contains("user-menu-dropdown"))
      ) {
        return null;
      }
      var found = resolveTooltipData(el);
      if (found) { return found; }
    }
    return null;
  }

  function unlinkTooltipDescribedBy(el) {
    if (!el || !el.getAttribute) { return; }
    var actual = (el.getAttribute("aria-describedby") || "").trim();
    if (!actual) { return; }
    var tokens = actual.split(/\s+/).filter(function (id) { return id && id !== "vi-global-tooltip"; });
    if (tokens.length > 0) {
      el.setAttribute("aria-describedby", tokens.join(" "));
    } else {
      el.removeAttribute("aria-describedby");
    }
  }

  function linkTooltipDescribedBy(el) {
    if (!el || !el.getAttribute) { return; }
    var actual = (el.getAttribute("aria-describedby") || "").trim();
    var tokens = actual ? actual.split(/\s+/) : [];
    if (tokens.indexOf("vi-global-tooltip") === -1) {
      tokens.push("vi-global-tooltip");
      el.setAttribute("aria-describedby", tokens.join(" "));
    }
  }

  function hideTooltip() {
    if (tooltipTarget) { unlinkTooltipDescribedBy(tooltipTarget); }
    tooltipTarget = null;
    if (!tooltipNode) { return; }
    tooltipNode.className = "vi-tooltip";
    tooltipNode.setAttribute("aria-hidden", "true");
  }

  function showTooltip(info) {
    if (!info || !info.el || !info.text) { hideTooltip(); return; }
    var tip = ensureTooltipNode();
    if (tooltipTarget && tooltipTarget !== info.el) {
      unlinkTooltipDescribedBy(tooltipTarget);
    }
    tooltipTarget = info.el;
    linkTooltipDescribedBy(tooltipTarget);
    tip.textContent = info.text;
    tip.className = "vi-tooltip vi-tooltip-visible" + (info.isDisabled ? " vi-tooltip-disabled" : "");
    tip.setAttribute("aria-hidden", "false");

    var rect = info.el.getBoundingClientRect();
    var tipRect = tip.getBoundingClientRect();
    var margin = 10;
    var left = rect.left + (rect.width - tipRect.width) / 2;
    left = Math.max(margin, Math.min(window.innerWidth - tipRect.width - margin, left));
    var top = rect.top - tipRect.height - 8;
    if (top < margin) { top = rect.bottom + 8; }
    if (top + tipRect.height > window.innerHeight - margin) {
      top = Math.max(margin, window.innerHeight - tipRect.height - margin);
    }
    tip.style.left = Math.round(left) + "px";
    tip.style.top = Math.round(top) + "px";
  }

  function setTooltip(el, text, onlyWhenDisabled) {
    if (!el) { return; }
    el.removeAttribute("title");
    var attr = onlyWhenDisabled ? "data-vi-tooltip-disabled" : "data-vi-tooltip";
    if (text) {
      el.setAttribute(attr, text);
    } else {
      el.removeAttribute(attr);
    }
    if (tooltipTarget === el) {
      var updated = resolveTooltipData(el);
      if (updated) { showTooltip(updated); } else { hideTooltip(); }
    }
  }

  function setupEditorialTooltips() {
    var titled = document.querySelectorAll("[title]");
    Array.prototype.forEach.call(titled, upgradeElementTitle);

    document.addEventListener("pointermove", function (ev) {
      if (ev.pointerType === "touch") { return; }
      var info = findTooltipFromPoint(ev.clientX, ev.clientY);
      if (!info) {
        if (tooltipTarget) { hideTooltip(); }
        return;
      }
      if (tooltipTarget !== info.el || (tooltipNode && tooltipNode.textContent !== info.text)) {
        showTooltip(info);
      }
    }, { passive: true });

    document.addEventListener("focusin", function (ev) {
      var info = resolveTooltipData(ev.target);
      if (info) { showTooltip(info); } else { hideTooltip(); }
    });
    document.addEventListener("focusout", hideTooltip);
    document.addEventListener("pointerdown", hideTooltip);
    document.addEventListener("mouseleave", hideTooltip);
    window.addEventListener("scroll", hideTooltip, true);
    window.addEventListener("blur", hideTooltip);
    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape") { hideTooltip(); }
    });
  }

  /* ---- Accesibilidad: trampa de foco para modales y estado ocupado ---- */

  var FOCUSABLE_SEL = "a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex=\"-1\"])";

  function createFocusTrap(modalEl, onEscape) {
    var previousFocus = null;
    var active = false;

    function onKeyDown(ev) {
      if (!active || !modalEl) { return; }
      if (ev.key === "Escape") {
        ev.preventDefault();
        if (onEscape) { onEscape(); }
        return;
      }
      if (ev.key !== "Tab") { return; }
      var focusables = modalEl.querySelectorAll(FOCUSABLE_SEL);
      if (!focusables.length) { return; }
      var first = focusables[0];
      var last = focusables[focusables.length - 1];
      if (ev.shiftKey && document.activeElement === first) {
        ev.preventDefault();
        last.focus();
      } else if (!ev.shiftKey && document.activeElement === last) {
        ev.preventDefault();
        first.focus();
      }
    }

    return {
      activate: function () {
        if (!modalEl || active) { return; }
        previousFocus = document.activeElement;
        active = true;
        document.addEventListener("keydown", onKeyDown);
        var focusables = modalEl.querySelectorAll(FOCUSABLE_SEL);
        if (focusables.length) { focusables[0].focus(); }
      },
      deactivate: function () {
        if (!active) { return; }
        active = false;
        document.removeEventListener("keydown", onKeyDown);
        if (previousFocus && typeof previousFocus.focus === "function") {
          previousFocus.focus();
        }
        previousFocus = null;
      }
    };
  }

  function setBusy(buttonEl, isBusy, busyLabel) {
    if (!buttonEl) { return; }
    if (isBusy) {
      if (!buttonEl.dataset.viOriginalText) {
        buttonEl.dataset.viOriginalText = buttonEl.textContent;
      }
      buttonEl.setAttribute("aria-busy", "true");
      buttonEl.disabled = true;
      if (busyLabel) { buttonEl.textContent = busyLabel; }
    } else {
      buttonEl.removeAttribute("aria-busy");
      buttonEl.disabled = false;
      if (buttonEl.dataset.viOriginalText) {
        buttonEl.textContent = buttonEl.dataset.viOriginalText;
        delete buttonEl.dataset.viOriginalText;
      }
    }
  }

  /* ---- Notificación flotante editorial (Toast, sin innerHTML) ---- */

  var toastNode = null;
  var toastTimer = null;

  function ensureToastNode() {
    if (toastNode) { return toastNode; }
    toastNode = document.createElement("div");
    toastNode.id = "vi-global-toast";
    toastNode.className = "vi-toast";
    toastNode.setAttribute("role", "status");
    toastNode.setAttribute("aria-live", "polite");
    document.body.appendChild(toastNode);
    return toastNode;
  }

  function createToastIcon(variant) {
    var ns = "http://www.w3.org/2000/svg";
    var svg = document.createElementNS(ns, "svg");
    svg.setAttribute("class", "ui-icon-sm");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "2.4");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("aria-hidden", "true");
    if (variant === "error") {
      var c = document.createElementNS(ns, "circle");
      c.setAttribute("cx", "12"); c.setAttribute("cy", "12"); c.setAttribute("r", "9");
      var l1 = document.createElementNS(ns, "line");
      l1.setAttribute("x1", "12"); l1.setAttribute("y1", "8"); l1.setAttribute("x2", "12"); l1.setAttribute("y2", "12");
      var l2 = document.createElementNS(ns, "line");
      l2.setAttribute("x1", "12"); l2.setAttribute("y1", "16"); l2.setAttribute("x2", "12.01"); l2.setAttribute("y2", "16");
      svg.appendChild(c); svg.appendChild(l1); svg.appendChild(l2);
    } else {
      var p = document.createElementNS(ns, "polyline");
      p.setAttribute("points", "20 6 9 17 4 12");
      svg.appendChild(p);
    }
    return svg;
  }

  function showToast(message, variant, durationMs) {
    if (!message) { return; }
    var node = ensureToastNode();
    if (toastTimer) { window.clearTimeout(toastTimer); toastTimer = null; }
    node.textContent = "";
    node.appendChild(createToastIcon(variant));
    var span = document.createElement("span");
    span.textContent = message;
    node.appendChild(span);
    var mod = variant === "error" ? " vi-toast-error" : " vi-toast-success";
    node.className = "vi-toast vi-toast-visible" + mod;
    toastTimer = window.setTimeout(function () {
      node.className = "vi-toast" + mod;
      toastTimer = null;
    }, durationMs || 3500);
  }

  function etiquetaMotivoAlerta(motivo) {
    var texto = (typeof motivo === "string") ? motivo.trim() : "";
    if (!texto) { return "Alerta detectada"; }
    var clave = texto.toLowerCase();
    if (clave === "exceso de tiempo de permanencia") { return "Tiempo en zona excedido"; }
    if (clave === "trayectoria recurrente") { return "Recorrido repetitivo"; }
    return texto;
  }

  window.VI = {
    TOKEN_KEY: TOKEN_KEY,
    validateUsuario: validateUsuario,
    validatePassword: validatePassword,
    validateEmail: validateEmail,
    validateCodigo: validateCodigo,
    getToken: getToken,
    setToken: setToken,
    clearToken: clearToken,
    setHeaderUser: setHeaderUser,
    etiquetaMotivoAlerta: etiquetaMotivoAlerta,
    saveMonitoreoState: saveMonitoreoState,
    loadMonitoreoState: loadMonitoreoState,
    saveMonitoreoModeState: saveMonitoreoModeState,
    loadMonitoreoModeState: loadMonitoreoModeState,
    clearMonitoreoModeState: clearMonitoreoModeState,
    clearMonitoreoState: clearMonitoreoState,
    postJson: postJson,
    byId: byId,
    showFieldError: showFieldError,
    showAlert: showAlert,
    hideAlert: hideAlert,
    createFocusTrap: createFocusTrap,
    setBusy: setBusy,
    setTooltip: setTooltip,
    showToast: showToast
  };

  document.addEventListener("DOMContentLoaded", function () {
    setupPasswordToggles();
    setupEditorialTooltips();
    setupUserMenu();
  });
})();
