# Mapa de Copy Protegido por Pruebas E2E (`tests/e2e/test_tier1_features.py`)

Las cadenas listadas abajo son verificadas explícitamente por la suite automatizada. **No deben eliminarse ni alterarse de forma que rompan las aserciones.** Para mejorar su claridad o accesibilidad, añade subtítulos contiguos, pistas `aria-describedby`, tooltips o texto complementario.

## 1. `/login` (`frontend/login.html`)
* Marca: `V.I`, `Sistema de Vigilancia Inteligente`
* Botón submit: `INICIAR SESIÓN` (case-insensitive)
* Enlaces/acciones: `¿Olvidó su contraseña?`, `Registrarse`
* Alternador contraseña: `Mostrar` / `Ocultar`
* Placeholders: `Ingrese su usuario`, `Ingrese su contraseña`
* Alerta auth: `Credenciales inválidas o sesión única ya activa.`, `Verifique su usuario y contraseña e intente nuevamente.`

## 2. `/recuperar` (`frontend/recuperar.html`)
* Placeholders: `Ingrese su correo electrónico`, `Ingrese el código de 6 dígitos`, `Ingrese la nueva contraseña`, `Repita la nueva contraseña`
* Botones: `Mostrar` (≥ 2), `ENVIAR CÓDIGO DE VERIFICACIÓN`, `ACTUALIZAR CONTRASEÑA`, `Reenviar código`, `Volver al Inicio de Sesión`
* Mensajes: `Código enviado al correo`, `Ingrese el código temporal y defina su nueva contraseña.`, `2. Nueva contraseña`, `Ambas contraseñas deben coincidir`

## 3. `/monitoreo` (`frontend/monitoreo.html`)
* Navegación: `Monitoreo en Vivo`, `Modo Evaluación`, `Historial y Reportes`, `Cerrar Sesión`
* Encabezados/paneles: `CÁMARA EN TIEMPO REAL`, `AJUSTE DE UMBRALES`, `ALERTAS EN TIEMPO REAL`
* Estado inicial: `Cámara desconectada`, `Cámara en espera`, `Presione Iniciar Cámara para conectar la transmisión en vivo.`
* Controles: `Iniciar Cámara`, `Dibujar Cerco` (disabled inicial), `Limpiar Cerco` (disabled inicial), `APLICAR UMBRALES` (disabled inicial)
* Métricas iniciales: `Velocidad`, `-- FPS`, `Inferencia`, `-- ms`, `Área Cerco`, `-- %`, `CPU`, `RAM`, `-- MB`, `Peatones / Alertas`, `0 / 0`
* Umbrales: `Tiempo de permanencia`, `15 s`, `5 s`, `60 s`, `Trayectoria recurrente`, `Baja`, `Media`, `Alta`
* Estado vacío: `Sin alertas registradas`, `en la sesión actual.`
