---
name: revision-ux-writing-a11y
description: >-
  Audita y mejora el UX Writing, microcopy, claridad, lenguaje inclusivo y accesibilidad textual
  (botones, etiquetas, placeholders, mensajes de error, estados vacíos y atributos ARIA) de la
  aplicación web V.I, protegiendo las cadenas verificadas por pruebas E2E y publicando la matriz
  Antes vs. Después en Google Docs mediante gdocs. Usar al revisar textos de interfaz o preparar
  entregables de usabilidad.
---

# Skill de Revisión de UX Writing, Microcopy y Accesibilidad Textual

Esta *skill* analiza sistemáticamente todos los textos de interfaz de **V.I** (`frontend/*.html` y `frontend/js/**/*.js`) y gestiona la matriz de revisión y mejoras en **Google Docs** (`gdocs`).

## Referencias Adjuntas
* [Guía de UX Writing, Lenguaje Inclusivo y Legibilidad para V.I](./references/guia_ux_writing_inclusivo.md)
* [Mapa de Copy Protegido por Pruebas E2E](./references/mapa_copy_protegido_e2e.md)

---

## Procedimiento de Revisión Paso a Paso

### Paso 1: Extraer el Inventario Completo de Microcopy
Ejecuta el extractor automático sobre `frontend/`:

```powershell
python .agents/skills/revision-ux-writing-a11y/scripts/extract_ui_copy.py
```

El script devuelve un JSON agrupado por vista y módulo con: botones, enlaces, labels, placeholders, `aria-label`, textos de estado vacío, ayudas y mensajes de error/alerta en JS.

### Paso 2: Evaluar Bajo Estándares de UX Writing y Accesibilidad
Para cada bloque de microcopy, verifica:
1. **Claridad y orientación a la acción:** Los botones indican exactamente qué sucederá (*Verbo + Objeto*); sin ambigüedades ni tecnicismos crudos.
2. **Mensajes de error constructivos (Heurística #9):** Responden *Qué pasó* + *Cómo corregirlo*, sin culpar a la persona usuaria.
3. **Lenguaje inclusivo y neutro en español:** Prioriza formulaciones neutras o directas (*"la persona"*, *"quien opera"*, *"ingrese su contraseña"*) evitando sesgos innecesarios.
4. **Legibilidad y escaneabilidad:** Frases breves (idealmente ≤ 20 palabras por instrucción), evitando bloques en MAYÚSCULAS extensos que perjudican la lectura rápida y lectores de pantalla.
5. **Accesibilidad ARIA:** Coherencia entre texto visible, `aria-label`, `aria-describedby` y mensajes de `aria-live`.

### Paso 3: Cruzar con el Mapa de Copy Protegido por E2E
Antes de proponer el reemplazo de cualquier etiqueta literal, consulta `references/mapa_copy_protegido_e2e.md`:
* **Protegido E2E:** Conservar la cadena literal exacta en el DOM; aportar claridad mediante ayudas contiguas, subtítulos o `aria-label`/`aria-describedby`.
* **Editable:** Refinar directamente texto, ortografía, tono y precisión.

### Paso 4: Publicar Matriz en Google Docs (`gdocs`)
1. Lee la skill `gdocs` antes de invocar la CLI `gdocs`.
2. Crea o actualiza el documento de auditoría UX (p. ej. `Auditoria_Usabilidad_Accesibilidad_VI`) — **nunca sobrescribas `DesarrolloHistoriasUsuario` ni `Requisitos_Sistema_VI`** salvo cuando se cierre una historia formal `US-XX`.
3. Incluye la tabla comparativa: `Pantalla` | `Elemento` | `Texto actual` | `Problema detectado` | `Propuesta mejorada` | `Estado E2E`.
