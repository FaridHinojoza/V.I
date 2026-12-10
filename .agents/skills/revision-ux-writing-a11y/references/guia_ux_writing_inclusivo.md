# Guía de UX Writing, Lenguaje Inclusivo y Legibilidad para V.I

## 1. Principios de Voz y Tono de V.I
* **Claro, sereno y operativo:** V.I es un sistema de vigilancia inteligente y evaluación científica; el lenguaje debe inspirar confianza técnica sin resultar críptico ni alarmista.
* **Trato consistente:** Mantener **usted** de manera uniforme en todas las pantallas (ya establecido en el sistema: *"Ingrese su usuario"*, *"Seleccione un archivo .mp4"*). Nunca mezclar *tú* y *usted* en la misma vista.

## 2. Reglas por Tipo de Microcopy
1. **Botones (CTAs):**
   * Usar `Verbo + Objeto` claro (*"Iniciar Cámara"*, *"Dibujar Cerco"*, *"Descargar Imagen .JPG"*).
   * Evitar texto genérico como *"Aceptar"*, *"Enviar"* o *"OK"*.
   * Los botones de cierre iconográficos (`X`) deben tener `aria-label` específico (*"Cerrar visor de evidencia"*).
2. **Mensajes de error (WCAG 3.3.1 / 3.3.3 + Nielsen #9):**
   * Estructura obligatoria: **[Qué falló] + [Cómo resolverlo]**.
   * Ejemplo malo: *"Error 422"* o *"RTSP inválido"*.
   * Ejemplo bueno: *"El enlace RTSP no tiene un formato válido. Use el esquema rtsp://usuario:clave@ip:puerto/ruta."*
3. **Estados vacíos (*Empty States*):**
   * Explicar **por qué** está vacío y **qué acción** lo poblará (*"Sin alertas registradas en la sesión actual. Las alertas aparecerán aquí cuando un peatón supere los umbrales configurados."*).
4. **Pistas de prevención de errores (Nielsen #5):**
   * Mostrar restricciones antes de enviar el formulario (ej. longitud mínima, 4 a 6 vértices, solo archivos `.mp4`).
5. **Microcopy para lectores de pantalla (`aria-label` / `aria-live`):**
   * Conciso y sin repetir el rol que ya anuncia el navegador (escribir `aria-label="Cerrar visor"`, no `"Botón cerrar visor"`).
   * Para estados dinámicos del cerco o cámara, redactar frases completas (*"Cerco cerrado con 4 vértices. Estado normal."*).

## 3. Lenguaje Inclusivo y Estándares de Lectura en Español
* Usar términos neutros o colectivos naturales en español: *"la cuenta"*, *"la persona"*, *"peatones"*, *"quien opera el sistema"*.
* Mantener oraciones de ayuda por debajo de **18–22 palabras** (legibilidad alta en escala Fernández-Huerta, nivel ≥ 65 "Normal–Fácil").
* Evitar siglas sin contexto en etiquetas visibles (`FPS`, `ms`, `KB/s` deben ir acompañadas de su nombre o descripción accesible).
