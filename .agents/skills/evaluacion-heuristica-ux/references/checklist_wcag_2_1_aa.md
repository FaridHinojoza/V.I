# Checklist Verificable WCAG 2.1 Nivel AA (POUR) para V.I

## 1. Perceptible (Perceivable)
* **[1.1.1] Contenido no textual:** Toda imagen (`<img>`) y lienzo (`<canvas>`) tiene texto alternativo o `aria-label` descriptivo; los iconos decorativos llevan `aria-hidden="true"`.
* **[1.3.1] Información y relaciones:**
  * Cada página contiene exactamente un `<main>`, `<header>`, `<nav>` (en vistas autenticadas) y un `<h1>` semántico antes de cualquier `<h2>`.
  * Todo `<input>` / `<select>` posee `<label for="...">` asociado y `aria-describedby` apuntando a su ayuda/error.
  * Todas las tablas de Evaluación e Historial incluyen `<caption>` (puede ser `.sr-only`) y encabezados con `scope="col"` / `scope="row"`.
* **[1.4.1] Uso del color:** Los estados del cerco (Verde/Amarillo/Rojo) y badges de estado nunca transmiten información *únicamente* por color; incluyen etiqueta textual inequívoca y marcador visual/símbolo.
* **[1.4.3] Contraste mínimo:**
  * Texto normal (`< 18.6px` o `< 14px` bold): ratio mínimo **4.5:1**.
  * Texto grande y bordes de controles interactivos (**[1.4.11]**): ratio mínimo **3.0:1**.
* **[1.4.4 / 1.4.10] Redimensionamiento y Reflow:** Legible al 200 % de zoom y en `390px` de ancho sin scroll horizontal global.

## 2. Operable (Operable)
* **[2.1.1] Teclado:** Todas las acciones son operables sin ratón (formularios, pestañas, selector de fuente, atajos de cerco `Esc`/`Backspace`/`Enter`, filas seleccionables de historial, botones del modal).
* **[2.1.2] Sin trampa de teclado:** El foco entra al modal Visor Fotográfico al abrirse, circula dentro de él con `Tab`/`Shift+Tab`, sale con `Escape` y regresa automáticamente al elemento disparador.
* **[2.3.3] Animaciones:** Respeta `@media (prefers-reduced-motion: reduce)`.
* **[2.4.1] Evitar bloques:** Enlace visible al foco *"Saltar al contenido principal"* (`skip-link`) al inicio de `<body>` apuntando a `#main-content`.
* **[2.4.7] Foco visible:** Anillo `:focus-visible` nítido y de alto contraste (`>= 3:1`) en todos los controles interactivos.
* **[2.5.8] Tamaño de objetivo:** Controles críticos y botones táctiles con mínimo `40–44px` de altura/área efectiva.

## 3. Comprensible (Understandable)
* **[3.1.1] Idioma de la página:** `<html lang="es">` presente en las 6 vistas.
* **[3.3.1 / 3.3.2 / 3.3.3] Errores y etiquetas:** Mensajes claros indicando campo, causa y corrección; campos requeridos señalados explícitamente y con pistas previas.

## 4. Robusto (Robust)
* **[4.1.2] Nombre, función y valor:** Botones de alternancia (`Mostrar/Ocultar`, `Cámara Local/RTSP`, herramientas de cerco) actualizan `aria-pressed` y `aria-label` dinámicamente.
* **[4.1.3] Mensajes de estado:** Cambios en vivo (estado de cámara, estado del cerco, umbrales aplicados, carga de evaluación, exportación, errores) anunciados mediante `role="status"` / `role="alert"` y `aria-live="polite"|"assertive"`.
