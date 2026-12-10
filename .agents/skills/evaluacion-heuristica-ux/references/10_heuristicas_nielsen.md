# Las 10 Heurísticas de Usabilidad de Jakob Nielsen (Adaptadas al Sistema V.I)

## Escala de Severidad de Nielsen
| Nivel | Etiqueta | Criterio de Priorización |
| :---: | :--- | :--- |
| **0** | Sin problema | No afecta usabilidad ni accesibilidad. |
| **1** | Cosmético | Corregir solo si hay tiempo disponible; no entorpece tareas. |
| **2** | Menor | Fricción baja; prioridad media. |
| **3** | Mayor | Obstaculiza tareas críticas o confunde al operador; prioridad alta. |
| **4** | Catastrófico | Impide completar una tarea esencial o bloquea acceso/teclado; corrección obligatoria inmediata. |

---

## Catálogo de Heurísticas (`H1` – `H10`)

### H1. Visibilidad del Estado del Sistema
* **Qué auditar en V.I:** ¿El operador sabe en todo momento si la cámara (local o RTSP) está conectada, en espera o con error? ¿Se indica claramente el conteo actual de vértices (`0/6` a `6/6`), el estado del semáforo del cerco (Verde/Amarillo/Rojo) sin depender solo del color, y si una evaluación `.mp4` o exportación está en curso (`aria-busy`, spinner/estado textual)?
* **Señal de fallo:** Botones deshabilitados sin explicación; procesos largos en CPU sin feedback visual.

### H2. Correspondencia entre el Sistema y el Mundo Real
* **Qué auditar en V.I:** ¿Los términos (`Cerco virtual`, `Trayectoria recurrente`, `Ground Truth`, `FPS`, `Inferencia`, `Ancho de Banda`) son comprensibles para un operador de seguridad o investigador? ¿Los encabezados y mensajes usan lenguaje natural en español en lugar de códigos técnicos crudos?
* **Señal de fallo:** Jerga interna del backend expuesta en alertas o métricas sin contexto ni unidad legible.

### H3. Control y Libertad del Usuario
* **Qué auditar en V.I:** ¿Puede el usuario cancelar el dibujo de un cerco con `Escape`, deshacer el último vértice con `Backspace`, cerrar el visor fotográfico con `Escape` o clic fuera, y volver desde Registro/Recuperar al Login sin perder orientación?
* **Señal de fallo:** Modales sin salida clara por teclado; tener que limpiar todo el cerco por un único clic erróneo.

### H4. Consistencia y Estándares
* **Qué auditar en V.I:** ¿Todas las pantallas comparten la misma barra superior, pestañas, jerarquía de botones primarios (`#f54e00` escaso) vs. secundarios, tamaños táctiles, formato de fechas (`dd/mm/yyyy`) y mensajes de error?
* **Señal de fallo:** Inconsistencia entre botones en MAYÚSCULAS y Capitalización de Frase; alturas distintas entre controles equivalentes.

### H5. Prevención de Errores
* **Qué auditar en V.I:** ¿Se muestran las reglas de validación (mínimo 4 y máximo 6 vértices, solo `.mp4`, formato de correo/clave, formato RTSP) *antes* de que el usuario cometa el error? ¿Se bloquean acciones inválidas con una pista clara de qué falta?
* **Señal de fallo:** Mensajes de error que aparecen solo tras enviar el formulario cuando una pista breve lo hubiera evitado.

### H6. Reconocimiento en Lugar de Recuerdo
* **Qué auditar en V.I:** ¿Son visibles los pasos de operación tanto en Monitoreo (*1. Conectar cámara → 2. Trazar 4–6 vértices → 3. Ajustar umbrales*) como en Evaluación (*1. Cargar `.mp4` → 2. Trazar cerco → 3. Ejecutar comparativa*)? ¿Las columnas y estados se identifican sin memorizar siglas?
* **Señal de fallo:** Lienzos vacíos sin guía rápida; controles de edición de vértices sin instrucción de arrastrar o atajos.

### H7. Flexibilidad y Eficiencia de Uso
* **Qué auditar en V.I:** ¿Los operadores recurrentes disponen de atajos de teclado para trazar/cerrar/deshacer vértices, cambiar entre pestañas rápidamente y navegar filas del historial con teclado?
* **Señal de fallo:** Flujo exclusivamente dependiente de clics precisos con ratón.

### H8. Estética y Diseño Minimalista
* **Qué auditar en V.I:** ¿La densidad de información mantiene el ritmo editorial de `DESIGN.md` (lienzo crema, *hairlines* de `1px`, sin ruido visual ni sombras) destacando lo crítico (video + cerco + alertas)?
* **Señal de fallo:** Sobrecarga de bordes, texto redundante o bloques comprimidos en pantallas de 768px–1024px.

### H9. Ayudar a Reconocer, Diagnosticar y Recuperarse de Errores
* **Qué auditar en V.I:** ¿Los mensajes de error indican **qué ocurrió**, **en qué campo** y **cómo resolverlo** (ej. permisos de cámara bloqueados, enlace RTSP inválido, sesión única activa, archivo distinto a `.mp4`)?
* **Señal de fallo:** Alertas genéricas sin guía de recuperación o sin asociación programática `aria-describedby`.

### H10. Ayuda y Documentación
* **Qué auditar en V.I:** ¿Existe ayuda contextual integrada, breve y colapsable (`<details>`) directamente en Monitoreo y Evaluación para resolver dudas sobre el cerco, los umbrales y el *Ground Truth* sin salir de la pantalla?
* **Señal de fallo:** Dependencia de manuales externos para entender cómo operar el cerco o interpretar las 8+4 métricas.
