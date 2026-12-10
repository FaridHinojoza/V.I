/* Pantalla 3 — Registro directo de usuario (Figuras 12 y 13, US-11 / RF-17).
 * Aplica bloqueo de teclado alfanumérico (solo letras y números) en Usuario,
 * validación en tiempo real de formato/fortaleza y consulta automática en vivo
 * de disponibilidad de usuario y correo mediante GET /api/auth/disponibilidad.
 */
(function () {
  "use strict";

  var SOLO_ALFANUM_RE = /^[A-Za-z0-9]+$/;
  var NO_ALFANUM_GLOBAL_RE = /[^A-Za-z0-9]/g;
  var USUARIO_VALIDO_RE = /^[A-Za-z0-9]{2,50}$/;
  var TIENE_MAYUSCULA_RE = /[A-ZÁÉÍÓÚÑ]/;
  var TIENE_ESPECIAL_RE = /[^A-Za-z0-9ÁÉÍÓÚáéíóúÑñ\s]/;
  var DEBOUNCE_MS = 300;

  var form = VI.byId("registro-form");
  var submit = VI.byId("registro-submit");
  var inputUsuario = VI.byId("usuario");
  var inputCorreo = VI.byId("correo");
  var inputClave = VI.byId("clave");
  var inputConfirmar = VI.byId("confirmar-clave");

  var estadoDisp = {
    usuarioVal: "",
    usuarioOk: true,
    correoVal: "",
    correoOk: true
  };
  var timerUsuario = null;
  var timerCorreo = null;
  var seqUsuario = 0;
  var seqCorreo = 0;

  // --- Estado visual: visto verde en el input si es válido; aviso solo si hay error ---
  function setFieldFeedback(inputId, isValid, errorMessage, neutral) {
    var input = VI.byId(inputId);
    var holder = VI.byId(inputId + "-error");
    var check = VI.byId(inputId + "-check");
    if (input) {
      input.setAttribute("aria-invalid", (!neutral && !isValid) ? "true" : "false");
      input.setAttribute("data-valid", (!neutral && isValid) ? "true" : "false");
    }
    if (check) {
      check.classList.toggle("hidden", neutral || !isValid);
    }
    if (holder) {
      holder.className = "field-error";
      holder.textContent = (!neutral && !isValid) ? (errorMessage || "") : "";
      holder.hidden = neutral || isValid || !errorMessage;
    }
  }

  // --- Consulta en vivo al servidor (/api/auth/disponibilidad) ---
  function consultarDisponibilidadUsuario(valor) {
    var reqId = ++seqUsuario;
    fetch("/api/auth/disponibilidad?usuario=" + encodeURIComponent(valor), {
      headers: { "Accept": "application/json" },
      credentials: "same-origin"
    })
      .then(function (res) { return res.ok ? res.json() : null; })
      .then(function (data) {
        if (reqId !== seqUsuario || !data || inputUsuario.value !== valor) { return; }
        estadoDisp.usuarioVal = valor;
        estadoDisp.usuarioOk = data.usuario_disponible !== false;
        if (!estadoDisp.usuarioOk) {
          setFieldFeedback(
            "usuario",
            false,
            "Este usuario ya está registrado. Elija otro nombre de usuario."
          );
        } else {
          setFieldFeedback("usuario", true, "");
        }
      })
      .catch(function () { /* El servidor revalidará al enviar */ });
  }

  function consultarDisponibilidadCorreo(valor) {
    var reqId = ++seqCorreo;
    fetch("/api/auth/disponibilidad?correo=" + encodeURIComponent(valor), {
      headers: { "Accept": "application/json" },
      credentials: "same-origin"
    })
      .then(function (res) { return res.ok ? res.json() : null; })
      .then(function (data) {
        if (reqId !== seqCorreo || !data || inputCorreo.value.trim() !== valor) { return; }
        estadoDisp.correoVal = valor;
        estadoDisp.correoOk = data.correo_disponible !== false;
        if (!estadoDisp.correoOk) {
          setFieldFeedback(
            "correo",
            false,
            "Este correo electrónico ya está registrado. Use otro correo."
          );
        } else {
          setFieldFeedback("correo", true, "");
        }
      })
      .catch(function () { /* El servidor revalidará al enviar */ });
  }

  function programarChequeoUsuario(valor, inmediato) {
    if (timerUsuario) { clearTimeout(timerUsuario); timerUsuario = null; }
    if (inmediato) {
      consultarDisponibilidadUsuario(valor);
      return;
    }
    timerUsuario = setTimeout(function () {
      consultarDisponibilidadUsuario(valor);
    }, DEBOUNCE_MS);
  }

  function programarChequeoCorreo(valor, inmediato) {
    if (timerCorreo) { clearTimeout(timerCorreo); timerCorreo = null; }
    if (inmediato) {
      consultarDisponibilidadCorreo(valor);
      return;
    }
    timerCorreo = setTimeout(function () {
      consultarDisponibilidadCorreo(valor);
    }, DEBOUNCE_MS);
  }

  // --- Validadores en tiempo real para Usuario, Correo, Contraseña y Confirmación ---
  function validarCampoUsuario(bloqueado, inmediato) {
    var val = inputUsuario.value;
    if (bloqueado) {
      setFieldFeedback("usuario", false, "No válido, solo se aceptan letras y números.");
      return false;
    }
    if (!val) {
      setFieldFeedback("usuario", false, "Usuario no válido: ingrese letras y números.");
      return false;
    }
    if (!USUARIO_VALIDO_RE.test(val)) {
      setFieldFeedback(
        "usuario",
        false,
        "Usuario no válido: solo se aceptan letras y números (mínimo 2 caracteres)."
      );
      return false;
    }
    if (estadoDisp.usuarioVal === val && !estadoDisp.usuarioOk) {
      setFieldFeedback("usuario", false, "Este usuario ya está registrado. Elija otro nombre de usuario.");
      return false;
    }
    if (estadoDisp.usuarioVal === val && estadoDisp.usuarioOk) {
      setFieldFeedback("usuario", true, "");
      return true;
    }
    setFieldFeedback("usuario", false, "", true);
    programarChequeoUsuario(val, Boolean(inmediato));
    return true;
  }

  function validarCampoCorreo(inmediato) {
    var val = inputCorreo.value.trim();
    var err = VI.validateEmail(val);
    if (err) {
      var msg = val
        ? "Correo electrónico no válido. Ejemplo: nombre@dominio.com"
        : "Correo electrónico no válido: este campo es obligatorio.";
      setFieldFeedback("correo", false, msg);
      return false;
    }
    if (estadoDisp.correoVal === val && !estadoDisp.correoOk) {
      setFieldFeedback("correo", false, "Este correo electrónico ya está registrado. Use otro correo.");
      return false;
    }
    if (estadoDisp.correoVal === val && estadoDisp.correoOk) {
      setFieldFeedback("correo", true, "");
      return true;
    }
    setFieldFeedback("correo", false, "", true);
    programarChequeoCorreo(val, Boolean(inmediato));
    return true;
  }

  function obtenerErrorClaveRegistro(val) {
    var errBase = VI.validatePassword(val, 8);
    if (errBase && val.length >= 8) { return errBase; }
    var faltantes = [];
    if (val.length < 8) { faltantes.push("mínimo 8 caracteres (" + val.length + "/8)"); }
    if (!TIENE_MAYUSCULA_RE.test(val)) { faltantes.push("una letra mayúscula"); }
    if (!TIENE_ESPECIAL_RE.test(val)) { faltantes.push("un carácter especial (ej. ! @ # $ % *)"); }
    return faltantes.length > 0 ? ("falta " + faltantes.join(", ") + ".") : "";
  }

  function validarCampoClave() {
    var err = obtenerErrorClaveRegistro(inputClave.value);
    if (err) {
      setFieldFeedback("clave", false, "Contraseña no válida: " + err);
      return false;
    }
    setFieldFeedback("clave", true, "");
    return true;
  }

  function validarCampoConfirmar() {
    var clave = inputClave.value;
    var confirmar = inputConfirmar.value;
    if (!confirmar) {
      setFieldFeedback("confirmar-clave", false, "Confirmación no válida: repita su contraseña.");
      return false;
    }
    if (obtenerErrorClaveRegistro(clave) || clave !== confirmar) {
      setFieldFeedback("confirmar-clave", false, "Confirmación no válida: las contraseñas no coinciden.");
      return false;
    }
    setFieldFeedback("confirmar-clave", true, "");
    return true;
  }

  // --- Eventos en tiempo real y bloqueo alfanumérico ---
  if (inputUsuario) {
    inputUsuario.addEventListener("keydown", function (ev) {
      if (ev.ctrlKey || ev.metaKey || ev.altKey) { return; }
      if (ev.key.length === 1 && !SOLO_ALFANUM_RE.test(ev.key)) {
        ev.preventDefault();
        validarCampoUsuario(true, false);
      }
    });

    inputUsuario.addEventListener("beforeinput", function (ev) {
      if (ev.data && !SOLO_ALFANUM_RE.test(ev.data)) {
        ev.preventDefault();
        validarCampoUsuario(true, false);
      }
    });

    inputUsuario.addEventListener("input", function () {
      var original = inputUsuario.value;
      var limpio = original.replace(NO_ALFANUM_GLOBAL_RE, "");
      if (limpio !== original) {
        inputUsuario.value = limpio;
        validarCampoUsuario(true, false);
        return;
      }
      validarCampoUsuario(false, false);
    });

    inputUsuario.addEventListener("blur", function () {
      if (inputUsuario.value) { validarCampoUsuario(false, true); }
    });
  }

  if (inputCorreo) {
    inputCorreo.addEventListener("input", function () { validarCampoCorreo(false); });
    inputCorreo.addEventListener("blur", function () {
      if (inputCorreo.value.trim()) { validarCampoCorreo(true); }
    });
  }

  if (inputClave) {
    inputClave.addEventListener("input", function () {
      validarCampoClave();
      if (inputConfirmar && inputConfirmar.value.length > 0) {
        validarCampoConfirmar();
      }
    });
  }

  if (inputConfirmar) {
    inputConfirmar.addEventListener("input", validarCampoConfirmar);
  }

  // --- Mapeo de errores del servidor (duplicados 409, validación 400/422) ---
  function serverErrorDetail(res) {
    if (res.status === 409) {
      return typeof res.data.detail === "string"
        ? res.data.detail
        : "El usuario o correo electrónico ya se encuentra registrado.";
    }
    if (res.status === 400 && typeof res.data.detail === "string") {
      return res.data.detail;
    }
    if (res.status === 422) {
      return "Verifique el formato de los datos ingresados e intente nuevamente.";
    }
    return "No fue posible completar el registro de la cuenta en este momento. Intente en unos minutos.";
  }

  // --- Validación final del formulario y alta en /api/auth/registro ---
  form.addEventListener("submit", function (event) {
    event.preventDefault();
    VI.hideAlert("registro");

    var okUsuario = validarCampoUsuario(false, true);
    var okCorreo = validarCampoCorreo(true);
    var okClave = validarCampoClave();
    var okConfirmar = validarCampoConfirmar();
    if (!okUsuario || !okCorreo || !okClave || !okConfirmar) {
      return;
    }

    submit.disabled = true;
    VI.postJson("/api/auth/registro", {
      usuario: inputUsuario.value,
      correo: inputCorreo.value.trim(),
      clave: inputClave.value,
      confirmar_clave: inputConfirmar.value
    })
      .then(function (res) {
        if (res.ok && res.status === 201) {
          window.location.assign("/login?registrado=1");
          return;
        }
        VI.showAlert(
          "registro",
          "No se pudo completar el registro de usuario.",
          serverErrorDetail(res)
        );
      })
      .catch(function () {
        VI.showAlert(
          "registro",
          "Sin conexión con el servidor.",
          "Verifique su red e intente nuevamente."
        );
      })
      .then(function () {
        submit.disabled = false;
      });
  });
})();
