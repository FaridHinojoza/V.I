"""Auditoría estática de accesibilidad (WCAG 2.1 AA) e invariantes DESIGN.md para V.I.

Inspecciona las vistas HTML y hojas CSS de `frontend/` verificando:
- Estructura semántica (`lang`, `<h1>`, skip-link, labels, `aria-describedby`, `alt`, tablas).
- Contraste WCAG de pares clave de tokens CSS declarados en `:root`.
- Invariantes de proyecto: 0 `box-shadow` activos, 0 CDNs externos y límite < 1000 líneas.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
from typing import Dict, List, Optional, Tuple


ROOT_DIR = Path(__file__).resolve().parents[4]
FRONTEND_DIR = ROOT_DIR / "frontend"
MAX_FILE_LINES = 1000
FORBIDDEN_CDN_HOSTS = (
    "fonts.googleapis.com",
    "fonts.gstatic.com",
    "unpkg.com",
    "cdnjs",
    "jsdelivr",
    "cdn.",
)


@dataclass
class Finding:
    """Representa un hallazgo estático de accesibilidad o guardrail CSS."""

    file: str
    criterion: str
    severity: str
    message: str


class HtmlA11yParser(HTMLParser):
    """Analizador HTML ligero para recolectar señales de accesibilidad WCAG."""

    def __init__(self) -> None:
        super().__init__()
        self.html_lang: Optional[str] = None
        self.h1_count: int = 0
        self.has_main: bool = False
        self.has_skip_link: bool = False
        self.labels_for: set[str] = set()
        self.inputs: List[Dict[str, str]] = []
        self.images_without_alt: List[str] = []
        self.tables_count: int = 0
        self.captions_count: int = 0
        self.inline_events: List[str] = []
        self.external_urls: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        for key in attr_map:
            if key.startswith("on"):
                self.inline_events.append(f"<{tag} {key}>")
        for url_attr in ("href", "src"):
            val = attr_map.get(url_attr, "")
            if val.startswith(("http://", "https://", "//")):
                self.external_urls.append(val)

        if tag == "html":
            self.html_lang = attr_map.get("lang")
        elif tag == "h1":
            self.h1_count += 1
        elif tag == "main":
            self.has_main = True
        elif tag == "a" and attr_map.get("href", "").startswith("#"):
            if "skip" in attr_map.get("class", "").lower() or attr_map.get("href") == "#main-content":
                self.has_skip_link = True
        elif tag == "label" and attr_map.get("for"):
            self.labels_for.add(attr_map["for"])
        elif tag in ("input", "select", "textarea"):
            self.inputs.append(attr_map)
        elif tag == "img" and "alt" not in attr_map:
            self.images_without_alt.append(attr_map.get("id", "<sin-id>"))
        elif tag == "table":
            self.tables_count += 1
        elif tag == "caption":
            self.captions_count += 1


def _hex_to_rgb(hex_color: str) -> Optional[Tuple[float, float, float]]:
    clean = hex_color.strip().lstrip("#")
    if len(clean) == 3:
        clean = "".join(ch * 2 for ch in clean)
    if len(clean) != 6 or not re.fullmatch(r"[0-9a-fA-F]{6}", clean):
        return None
    return tuple(int(clean[i : i + 2], 16) / 255.0 for i in (0, 2, 4))


def _relative_luminance(rgb: Tuple[float, float, float]) -> float:
    """Calcula la luminancia relativa según especificación WCAG 2.1."""
    channels = [
        c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
        for c in rgb
    ]
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast_ratio(fg_hex: str, bg_hex: str) -> Optional[float]:
    """Devuelve la razón de contraste WCAG entre color de texto y fondo."""
    fg_rgb = _hex_to_rgb(fg_hex)
    bg_rgb = _hex_to_rgb(bg_hex)
    if fg_rgb is None or bg_rgb is None:
        return None
    l1 = _relative_luminance(fg_rgb)
    l2 = _relative_luminance(bg_rgb)
    lighter, darker = max(l1, l2), min(l1, l2)
    return round((lighter + 0.05) / (darker + 0.05), 2)


def audit_html_file(path: Path) -> List[Finding]:
    """Audita un archivo HTML del frontend contra criterios clave WCAG 2.1 AA."""
    rel = str(path.relative_to(ROOT_DIR))
    parser = HtmlA11yParser()
    parser.feed(path.read_text(encoding="utf-8"))
    findings: List[Finding] = []

    if not parser.html_lang:
        findings.append(Finding(rel, "WCAG 3.1.1", "high", "Falta atributo lang en <html>."))
    if parser.h1_count != 1:
        findings.append(Finding(rel, "WCAG 1.3.1", "high", f"Se esperaba 1 <h1>, encontrados: {parser.h1_count}."))
    if not parser.has_main:
        findings.append(Finding(rel, "WCAG 1.3.1", "high", "Falta landmark <main>."))
    if not parser.has_skip_link:
        findings.append(Finding(rel, "WCAG 2.4.1", "medium", "Falta enlace skip-link (#main-content)."))
    if parser.tables_count > parser.captions_count:
        findings.append(Finding(rel, "WCAG 1.3.1", "medium", "Existen tablas sin <caption> descriptivo."))
    for img_id in parser.images_without_alt:
        findings.append(Finding(rel, "WCAG 1.1.1", "high", f"Imagen sin atributo alt: {img_id}."))
    for evt in parser.inline_events:
        findings.append(Finding(rel, "CSP/Security", "critical", f"Manejador inline detectado: {evt}."))
    for ext in parser.external_urls:
        findings.append(Finding(rel, "CSP/Zero-CDN", "critical", f"Recurso externo detectado: {ext}."))

    for inp in parser.inputs:
        input_type = inp.get("type", "text").lower()
        input_id = inp.get("id", "")
        if input_type in ("hidden", "file"):
            continue
        if input_id and input_id not in parser.labels_for and not inp.get("aria-label"):
            findings.append(Finding(rel, "WCAG 3.3.2", "high", f"Control #{input_id} sin <label> o aria-label."))
        if input_type in ("text", "email", "password") and input_id and not inp.get("aria-describedby"):
            if "readonly" not in inp:
                findings.append(Finding(rel, "WCAG 3.3.1", "medium", f"Campo #{input_id} sin aria-describedby."))

    return findings


def audit_css_files() -> Tuple[List[Finding], Dict[str, float]]:
    """Audita hojas CSS buscando sombras activas, CDNs, tamaño y contraste de tokens."""
    findings: List[Finding] = []
    tokens: Dict[str, str] = {}
    has_reduced_motion = False

    for css_path in sorted((FRONTEND_DIR / "css").glob("*.css")):
        rel = str(css_path.relative_to(ROOT_DIR))
        raw = css_path.read_text(encoding="utf-8")
        line_count = len(raw.splitlines())
        if line_count > MAX_FILE_LINES:
            findings.append(Finding(rel, "AGENTS.md #10", "high", f"Excede {MAX_FILE_LINES} líneas ({line_count})."))

        clean = re.sub(r"/\*.*?\*/", "", raw, flags=re.S)
        if "prefers-reduced-motion" in clean:
            has_reduced_motion = True

        for host in FORBIDDEN_CDN_HOSTS:
            if host in clean.lower():
                findings.append(Finding(rel, "CSP/Zero-CDN", "critical", f"Referencia a CDN prohibido: {host}."))

        for match in re.finditer(r"box-shadow\s*:\s*([^;}{]+)", clean, flags=re.I):
            val = match.group(1).replace("!important", "").strip().lower()
            if val not in ("none", "0", "0px") and not val.startswith("var("):
                findings.append(Finding(rel, "DESIGN.md", "critical", f"box-shadow activo prohibido: {val}."))

        for name, value in re.findall(r"(--[a-z0-9-]+)\s*:\s*([^;}{]+);", clean, flags=re.I):
            tokens.setdefault(name.lower(), value.strip())

    if not has_reduced_motion:
        findings.append(Finding("frontend/css/*", "WCAG 2.3.3", "medium", "Falta regla @media (prefers-reduced-motion: reduce)."))

    ratios: Dict[str, float] = {}
    pairs = [
        ("ink_on_canvas", "--ink", "--canvas", 4.5),
        ("body_on_canvas", "--body", "--canvas", 4.5),
        ("muted_on_canvas", "--muted", "--canvas", 4.5),
        ("muted_on_card", "--muted", "--surface-card", 4.5),
        ("success_on_green_badge", tokens.get("--badge-success-fg", "--semantic-success"), "#e6f4ea", 4.5),
        ("warning_on_amber_badge", tokens.get("--badge-warning-fg", "--semantic-warning"), "#fbf3e4", 4.5),
        ("error_on_red_badge", tokens.get("--badge-error-fg", "--semantic-error"), "#fce8e6", 4.5),
    ]
    for label, fg_key, bg_key, min_ratio in pairs:
        fg = tokens.get(fg_key, fg_key)
        bg = tokens.get(bg_key, bg_key)
        ratio = contrast_ratio(fg, bg)
        if ratio is not None:
            ratios[label] = ratio
            if ratio < min_ratio:
                findings.append(
                    Finding("frontend/css/styles.css", "WCAG 1.4.3", "high", f"Contraste bajo en {label}: {ratio}:1 (mínimo {min_ratio}:1).")
                )

    return findings, ratios


def main() -> int:
    """Ejecuta la auditoría completa y muestra resultados estructurados en JSON."""
    all_findings: List[Finding] = []
    for html_path in sorted(FRONTEND_DIR.glob("*.html")):
        all_findings.extend(audit_html_file(html_path))

    css_findings, ratios = audit_css_files()
    all_findings.extend(css_findings)

    summary = {
        "total_findings": len(all_findings),
        "by_severity": {
            lvl: sum(1 for f in all_findings if f.severity == lvl)
            for lvl in ("critical", "high", "medium", "low")
        },
        "contrast_ratios": ratios,
        "findings": [asdict(f) for f in all_findings],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 1 if summary["by_severity"]["critical"] > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
