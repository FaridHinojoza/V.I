# Principios de Material Design 3 Armonizados con `DESIGN.md` de V.I

Esta guía traduce los fundamentos de usabilidad de **Material Design 3** (claridad espacial, *affordances*, estados interactivos y ergonomía táctil) al lenguaje editorial estricto de **`DESIGN.md`** (validado por `tests/e2e/test_tier2_boundaries.py`).

## 1. Mapa de Armonización (Qué Adoptar vs. Qué Prohibir)

| Dimensión | Principio de Material Design 3 | Implementación Conforme a `DESIGN.md` en V.I |
| :--- | :--- | :--- |
| **Jerarquía de Superficies** | Separación tonal clara entre fondo, contenedor y elemento activo. | Lienzo crema `#f7f7f4` → panel `#ffffff` → subpanel `#fafaf7` con bordes *hairline* `1px solid #e6e5e0` / `#cfcdc4`. **Prohibido usar `box-shadow`**. |
| **Estados Interactivos** | Todo control debe comunicar visualmente `default`, `hover`, `focus-visible`, `active` y `disabled`. | Cambio sutil de borde/superficie en `hover`, anillo nítido `outline: 2px solid #26251e; outline-offset: 2px` en `focus-visible`, `#d04200` en `active` primario y cursor/contraste explícito en `disabled`. |
| **Objetivos Táctiles** | Mínimo recomendado `44px–48px` de altura/área interactiva. | Elevar controles críticos (`button`, `.tab`, `.modal-visor-close`, `.source-option`, `.password-toggle`, `.hist-btn-ver`) a mínimo `40–44px` de altura o área clicable garantizada. |
| **Escasez del Acento** | Un solo color primario de acción para guiar la atención hacia el CTA principal. | Reservar `#f54e00` únicamente al CTA principal de cada vista y la marca `V.I`; acciones secundarias en `#ffffff` con borde `#cfcdc4`. |
| **Tipografía y Escaneabilidad** | Jerarquía clara entre títulos, etiquetas, valores numéricos y notas. | Encabezados display siempre en `font-weight: 400` (prohibido `700/bold` en `h1–h3`), datos y telemetría en `JetBrains Mono` con `font-variant-numeric: tabular-nums` para evitar saltos horizontales al actualizar FPS/ms. |
| **Densidad y Responsive** | Adaptación fluida en Desktop (`>=1024px`), Tablet (`640–1023px`) y Mobile (`<640px`). | Grids fluidos con Tailwind CSS v4 local; cero desbordamiento horizontal; tablas con contenedor desplazable y pistas visuales. |
| **Movimiento Significativo** | Transiciones rápidas (`150–200ms`) que respeten la preferencia del usuario. | Transiciones breves en color/borde y regla obligatoria `@media (prefers-reduced-motion: reduce)` anulando animaciones. |

## 2. Invariantes E2E No Negociables
1. **Cero `box-shadow` activos** en cualquier hoja CSS servida.
2. **Cero colores pastel del timeline AI** (`#dfa88f`, `#9fc9a2`, `#9fbbe0`, `#c0a8dd`, `#c08532`) en vistas operativas/auth.
3. **Encabezados `h1–h3` en `font-weight: 400`**.
4. **Cero CDNs externos** (todo servido desde `/static/` bajo CSP `'self'`).
