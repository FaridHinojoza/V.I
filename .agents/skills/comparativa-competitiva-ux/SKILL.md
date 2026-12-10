---
name: comparativa-competitiva-ux
description: >-
  Realiza comparativas competitivas de usabilidad, arquitectura de información y flujos de
  interacción analizando múltiples pestañas o sitios referentes en Chrome (mediante el plugin
  chrome-devtools o el subagente browser), sintetizando patrones transferibles al sistema V.I
  y publicando la matriz comparativa en Google Docs.
---

# Skill de Comparativa Competitiva UX en Chrome

Esta *skill* permite analizar en minutos sitios competidores o referentes de **videovigilancia inteligente (VMS), trazado de zonas ROI y monitoreo de métricas en tiempo real** usando las capacidades nativas de **Chrome DevTools** (`chrome-devtools` / `a11y-debugging`) o el subagente `browser`.

## Referencia Adjunta
* [Rúbrica de Benchmark Competitivo en 7 Dimensiones para VMS](./references/rubrica_benchmark_vms.md)

---

## Procedimiento de Comparativa Competitiva

### Paso 1: Detectar Fuente de Análisis en Chrome
1. **Con Chrome DevTools (`chrome-devtools` skill / MCP):** Si el usuario tiene pestañas abiertas en Chrome con competidores o demos, lista las pestañas abiertas y extrae estructura de navegación, títulos, jerarquía visual, controles de zonas/alertas y hallazgos de accesibilidad.
2. **Con URLs de referentes VMS (navegación activa):** Cuando no haya pestañas abiertas, inspecciona 3 a 4 referentes reconocidos del dominio de videovigilancia inteligente y analítica:
   * **Frigate NVR** (`https://docs.frigate.video/` / demo UI de zonas y eventos)
   * **Ubiquiti UniFi Protect** (`https://ui.com/camera-security` — arquitectura de eventos, timeline y alertas)
   * **Verkada** (`https://www.verkada.com/security-cameras/` — paneles de alerta, evidencia fotográfica y UX operativa)
   * **Shinobi / ZoneMinder** (`https://shinobi.video/` — controles de cámara en vivo, regiones y telemetría)

### Paso 2: Evaluar Contra la Rúbrica de 7 Dimensiones
Aplica `references/rubrica_benchmark_vms.md` evaluando cada referente (puntuación 1–5) y documentando:
* Qué resuelve mejor cada competidor (flujo de navegación, densidad de métricas, trazado de polígonos, claridad de alertas).
* Qué patrones **SÍ son transferibles a V.I** respetando `DESIGN.md` y la Matriz de Alcance de `Requisitos_Sistema_VI`.
* Qué patrones quedan **descartados por alcance** (multicámara, PTZ, cercos persistidos en BD, grabación continua, alertas por WhatsApp).

### Paso 3: Consolidar Matriz en Google Docs
Integra la tabla comparativa y las recomendaciones accionables en el documento maestro de auditoría UX (`Auditoria_Usabilidad_Accesibilidad_VI`) mediante `gdocs`.
