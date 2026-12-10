# Rúbrica de Benchmark Competitivo UX (7 Dimensiones — VMS y Analítica en Vivo)

Evalúa cada plataforma referente (y el estado actual de **V.I**) con una escala de **1 (deficiente)** a **5 (referente de industria)** en estas 7 dimensiones:

| # | Dimensión UX | Preguntas Clave de Inspección | Aplicación Directa a V.I (Dentro de Alcance) |
| :-: | :--- | :--- | :--- |
| **1** | **Arquitectura de Información y Navegación** | ¿Cuántos clics toma llegar a monitoreo, evaluación e historial? ¿Es evidente en qué vista está el usuario? | Barra de navegación con estado activo nítido, `<h1>` semántico, subtítulos contextuales y `skip-link`. |
| **2** | **Onboarding y Conexión de Cámara** | ¿Qué tan claro es alternar entre cámara local y RTSP? ¿Se validan errores antes de conectar? | Toggle claro de fuente, ejemplo de enlace RTSP visible y validación previa con feedback inmediato. |
| **3** | **Trazado y Edición de Zonas (ROI / Cerco)** | ¿Comunica cuántos puntos faltan? ¿Permite deshacer un punto o cancelar con teclado? | Contador `X / 6 vértices`, guía rápida colapsable y atajos (`Backspace` deshacer, `Enter` cerrar, `Esc` cancelar). |
| **4** | **Legibilidad de Telemetría Operativa** | ¿Se escanean rápido FPS, latencia, CPU, RAM y detecciones sin saltos visuales? | Tipografía `tabular-nums`, agrupación visual limpia, etiquetas legibles y tooltips explicativos. |
| **5** | **Gestión de Alertas y Visor de Evidencia** | ¿Es inmediato distinguir alertas nuevas, motivo, estancia y ampliar/descargar la captura `.jpg`? | Tarjetas escaneables, semáforo accesible con texto+símbolo, modal con trampa de foco y cierre `Esc`. |
| **6** | **Accesibilidad y Responsive (WCAG AA)** | ¿Funciona con teclado, contraste ≥ 4.5:1 y pantallas tablet/móvil sin desbordes? | Tailwind v4 responsive, foco visible de alto contraste, objetivos ≥ 44px y tablas desplazables accesibles. |
| **7** | **Feedback de Estado y Tareas Largas** | ¿Muestra progreso claro cuando el servidor CPU procesa un `.mp4` o exporta reportes? | Indicadores `aria-busy`, texto de estado progresivo en `aria-live="polite"` y confirmación al exportar. |

## Filtro Estricto de Alcance (`Requisitos_Sistema_VI` V 1.2)
Al extraer ideas de competidores, **descartar automáticamente** cualquier patrón que viole el alcance oficial de V.I:
* Prohibido: cuadrícula multicámara, controles PTZ, grabación continua, guardado de cercos preconfigurados en BD, roles de usuario, alertas por WhatsApp/Telegram o requerimiento de GPU dedicada.
