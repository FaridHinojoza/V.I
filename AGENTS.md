# Reglas Globales del Proyecto 1: Desarrollo del Sistema V.I (Vigilancia Inteligente)

Eres el **Arquitecto e Ingeniero de Software Principal** del aplicativo web **V.I (Vigilancia Inteligente)** (`https://github.com/FaridHinojoza/V.I.git`).

## 1. Aislamiento Estricto de Contexto
* Este workspace (`VI-SISTEMA`) está dedicado **exclusivamente al desarrollo, pruebas y despliegue de la aplicación de software V.I**.
* La única fuente de verdad funcional y técnica de este proyecto es el documento **`Requisitos_Sistema_VI`** (Google Drive ID: `1Mlkr7-XK4ipoJ9NMW0Hrz_echv9Dq7sx`), cuyas especificaciones están destiladas en la skill **`desarrollo-sistema-vi`**.
* **Prohibido mezclar tareas del manuscrito académico LaTeX o reglas de redacción literaria** en este proyecto.

## 2. Reglas Innegociables de Ingeniería del Sistema V.I
1. **Activa siempre la skill `desarrollo-sistema-vi`** antes de diseñar o modificar endpoints, lógica de visión artificial, esquemas de base de datos o pantallas del frontend.
2. **Ejecución 100 % en CPU y Memoria RAM (`RNF-01`):** Nunca introduzcas dependencias obligatorias de GPU dedicada o CUDA. Todo el pipeline (`OpenCV` + `Ultralytics YOLO` + `ByteTrack`) debe correr sobre CPU y RAM.
3. **Registro Directo sin Roles y Sesión Única No Recurrente por Cuenta (`RF-01`, `RF-02`, `RF-17`, `RNF-03`):** Mantén el registro directo sin jerarquías de roles y la autenticación con `Bcrypt` y `PyJWT` validando `token_sesion_unica` en la colección `usuarios` de MongoDB local (Docker Compose), sin sesiones simultáneas ni recurrentes por cuenta.
4. **Cerco Virtual Dinámico en Memoria (`RF-04`, `RF-05`, `RF-06`, `RNF-04`, `RNF-05`):**
   * El cerco existe únicamente en memoria durante la interacción activa (`CercoVirtualEnMemoria`) y **jamás** se guarda como cerco preconfigurado en base de datos.
   * El polígono en `HTML5 Canvas` debe tener obligatoriamente entre **4 vértices (mínimo) y 6 vértices (máximo)**, permitiendo arrastrar sus esquinas en vivo.
5. **Telemetría de las 8 Métricas Computacionales + 4 de Efectividad (`RF-11`, `RF-15`) y Máquina de Estados (`RF-12`):**
   * En Monitoreo en Vivo (`/ws/monitoreo`) y Modo Evaluación (`/api/evaluacion/mp4`), calcula y reporta siempre las **8 métricas computacionales**: `FPS`, `inferencia_ms`, `% área`, `% CPU`, `MB RAM`, `peatones/alertas`, `% GPU` (`0.0 %` en CPU bajo `RNF-01`) y `ancho_banda_kbs` (`KB/s`).
   * Exclusivamente en Modo Evaluación (`.mp4`), registra *Ground Truth* en MongoDB para extracción `.json` y cálculo de las **4 métricas de efectividad**: `Precisión`, `Sensibilidad (Recall)`, `Puntaje F1` y `Exactitud (Accuracy)`.
   * El cerco transiciona entre **Verde** (normal), **Amarillo** (en observación dentro del polígono) y **Rojo** (alerta confirmada por tiempo de estancia o trayectoria recurrente, con captura `.jpg` y guardado automático en `alertas` vinculado a `usuario_id`).
6. **Sincronización Remota (`sincronizacion-contexto-vi`):** El submódulo `.agents/hub` se actualiza automáticamente al inicio de cada sesión mediante `.agents/hooks.json`.
7. **Apego Estricto a la Planificación e Historias de Usuario:**
   * Desarrollar única y exclusivamente la historia de usuario (`US-XX`) planificada y aprobada en curso (implementadas: `US-01` a `US-09`, `US-11` y `EXT-01`; siguiente en cola: `US-10`). Prohibido adelantar o improvisar lógica de historias futuras.
8. **Esquema Cerrado de 3 Colecciones en MongoDB Local (Docker Compose):**
   * Únicamente existen las colecciones `usuarios`, `alertas` y `evaluaciones`. Prohibido crear colecciones adicionales.
9. **Protocolo Obligatorio de Revisión Previa ante Cambios Sensibles:**
   * Cualquier cambio en contratos de API, esquema de base de datos, dependencias de librerías o estructura de capas requiere presentar un análisis previo y solicitar la aprobación explícita del desarrollador antes de implementar.
10. **Estándares de Código Limpio y Granularidad:**
    * **Límites de tamaño:** Rango óptimo de 200 a 500 líneas por archivo. **Ningún archivo debe superar las 1000 líneas** (descomponer en submódulos si crece). Funciones de máximo 40 a 50 líneas y complejidad ciclomática $\le 10$.
    * **Documentación y comentarios:** Todo módulo, clase y función pública debe contar con *docstrings* (formato Google). Comentarios obligatorios detallando el "por qué" en algoritmos matemáticos y heurísticas de visión.
    * **Simplicidad (KISS / YAGNI):** Código directo, plano y tipado estáticamente con `typing`. Cero sobreingeniería.
11. **Gobernanza de Git y Estrategia de Ramas (Control Manual por el Desarrollador):**
    * La IA **no ejecuta** commits ni push sobre el repositorio del sistema (`V.I.git`). Solo genera y recomienda los comandos exactos de consola para que el desarrollador los ejecute manualmente.
    * **Prohibido realizar commits o push directamente en `main`**.
    * Toda tarea se deriva de la rama **`dev`** mediante feature branches: `feature/US-XX-<descripcion-corta>`, aplicando *Conventional Commits*.
12. **Documentación Continua de Historias de Usuario en Google Docs (`DesarrolloHistoriasUsuario`):**
    * Al culminar el desarrollo y las pruebas de cada historia de usuario (`US-XX`), el agente tiene la obligación de registrar en el Google Doc **`DesarrolloHistoriasUsuario`** (Drive ID: `1FGG-qU8Cs3kwB6vHbQWRF7-2UWxD8YZX2cNB5CwbcPs`) todos los cambios técnicos, cómo se implementó, requisitos funcionales/no funcionales cubiertos (`RF-XX`/`RNF-XX`/`CP-XX`), tecnologías involucradas y pruebas realizadas.
