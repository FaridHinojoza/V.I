---
name: evaluacion-heuristica-ux
description: >-
  Audita la usabilidad visual, flujos de interacción y accesibilidad WCAG 2.1 AA de la aplicación
  web V.I (Vigilancia Inteligente) combinando las 10 Heurísticas de Jakob Nielsen, principios de
  Material Design 3 armonizados con DESIGN.md, análisis estático del frontend e inspección
  multimodal de capturas de pantalla en Desktop, Tablet y Mobile. Usar siempre antes y después de
  cambios significativos en frontend/.
---

# Skill de Evaluación Heurística Automática y Accesibilidad (WCAG 2.1 AA)

Esta *skill* dota al agente de un protocolo riguroso y repetible para auditar las **7 pantallas de V.I** (`/login`, `/registro`, `/recuperar`, `/monitoreo`, Modal Visor de Evidencia, `/evaluacion` y `/historial`), combinando verificación automatizada de código/tokens con inspección visual multimodal.

## Documentación de Referencia Adjunta (Carga Progresiva)

Consulta los archivos específicos bajo demanda:
* [Las 10 Heurísticas de Jakob Nielsen aplicadas a V.I y Escala de Severidad (0–4)](./references/10_heuristicas_nielsen.md)
* [Principios de Material Design 3 armonizados con DESIGN.md](./references/guia_material_design_y_design_vi.md)
* [Checklist Verificable WCAG 2.1 Nivel AA (POUR)](./references/checklist_wcag_2_1_aa.md)

---

## Procedimiento de Auditoría Paso a Paso

### Paso 1: Auditoría Estática de Código, Contraste e Invariantes
Ejecuta el script de inspección estática sobre `frontend/`:

```powershell
python .agents/skills/evaluacion-heuristica-ux/scripts/audit_a11y_static.py
```

Verifica en el reporte generado:
1. Estructura semántica HTML (`lang`, `<h1>`, `skip-link`, `<label>`, `aria-describedby`, `alt`, `caption`/`scope` en tablas).
2. Contraste matemático WCAG AA de los pares de tokens en `:root` (`>= 4.5:1` texto normal, `>= 3.0:1` elementos UI/texto grande).
3. Cumplimiento de guardrails de `DESIGN.md` y `AGENTS.md`: `0` `box-shadow` activos, `0` CDNs externos, límite `< 1000` líneas por archivo.

### Paso 2: Captura Multimodal de las 7 Pantallas y Flujos Interactivos
Con la aplicación activa en local (ej. `http://127.0.0.1:8000`) utiliza el subagente `browser` o las herramientas del plugin `chrome-devtools` (`a11y-debugging` / `chrome-devtools`) para:
1. Capturar vistas en 3 resoluciones clave de `DESIGN.md`: **Desktop (`1280×800`)**, **Tablet (`768×1024`)** y **Mobile (`390×844`)**.
2. Inspeccionar flujos críticos con teclado puro (`Tab`, `Shift+Tab`, `Enter`, `Escape`, `Backspace`):
   - Navegación por `skip-link` y orden de foco lógico.
   - Validación de formularios de acceso, registro y recuperación (foco en errores y anuncios `aria-live`).
   - Interacción del cerco virtual de 4 a 6 vértices (estado deshabilitado explicado, feedback visual y atajos).
   - Apertura, trampa de foco y cierre del modal Visor Fotográfico.
   - Carga y ejecución del Modo Evaluación `.mp4` y selección por teclado en Historial.

### Paso 3: Evaluación Heurística y Clasificación de Severidad
Evalúa cada captura y flujo contra las **10 Heurísticas de Nielsen** (`H1`–`H10`), **Material Design / DESIGN.md** y **WCAG 2.1 AA**. Asigna severidad de `0` (sin problema) a `4` (catastrófico).

### Paso 4: Formato Obligatorio de Entrega de Hallazgos
Entrega siempre una tabla consolidada con estas columnas:

| ID | Pantalla | Criterio (`H1–H10` / `WCAG` / `MD`) | Severidad (0–4) | Evidencia (archivo/selector/captura) | Remediación concreta (respetando `DESIGN.md` y E2E) |
| :--- | :--- | :--- | :---: | :--- | :--- |

## Guardrails Inviolables en Remediaciones
* Jamás proponer `box-shadow`, CDNs externos, `.innerHTML`, `localStorage` ni violar los 13 guardrails de `desarrollo-sistema-vi`.
* Toda mejora visual debe preservar los tokens de `DESIGN.md` y mantener en verde `pytest tests/unit` y `pytest tests/e2e`.
