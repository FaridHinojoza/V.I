"""Extractor automatizado de microcopy y textos de interfaz de V.I.

Recorre `frontend/*.html` y `frontend/js/**/*.js` para generar un inventario JSON
de botones, etiquetas, placeholders, aria-labels, encabezados, textos de estado
y mensajes de error para auditorías de UX Writing y accesibilidad.
"""

from __future__ import annotations

from html.parser import HTMLParser
import json
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple


ROOT_DIR = Path(__file__).resolve().parents[4]
FRONTEND_DIR = ROOT_DIR / "frontend"
TRACKED_TAGS = {"h1", "h2", "h3", "button", "a", "label", "p", "strong", "th", "caption", "summary"}


class CopyExtractorParser(HTMLParser):
    """Extrae textos visibles y atributos relevantes de UX Writing en HTML."""

    def __init__(self) -> None:
        super().__init__()
        self.items: List[Dict[str, str]] = []
        self._stack: List[Tuple[str, Dict[str, str], List[str]]] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        attr_map = {k.lower(): (v or "").strip() for k, v in attrs}
        for attr_name in ("placeholder", "aria-label", "title", "alt"):
            if attr_map.get(attr_name):
                self.items.append({
                    "kind": f"{tag}[{attr_name}]",
                    "id": attr_map.get("id", ""),
                    "text": attr_map[attr_name],
                })
        if tag in TRACKED_TAGS:
            self._stack.append((tag, attr_map, []))

    def handle_data(self, data: str) -> None:
        if self._stack:
            self._stack[-1][2].append(data)

    def handle_endtag(self, tag: str) -> None:
        if self._stack and self._stack[-1][0] == tag:
            _, attr_map, chunks = self._stack.pop()
            text = re.sub(r"\s+", " ", "".join(chunks)).strip()
            if text:
                self.items.append({
                    "kind": tag,
                    "id": attr_map.get("id", ""),
                    "text": text,
                })


def extract_html_copy(html_path: Path) -> List[Dict[str, str]]:
    """Extrae el inventario de microcopy de una vista HTML."""
    parser = CopyExtractorParser()
    parser.feed(html_path.read_text(encoding="utf-8"))
    return parser.items


def extract_js_messages(js_path: Path) -> List[str]:
    """Extrae mensajes de usuario legibles en español desde archivos JS."""
    raw = js_path.read_text(encoding="utf-8")
    clean = re.sub(r"/\*.*?\*/", "", raw, flags=re.S)
    clean = re.sub(r"//.*", "", clean)
    candidates = re.findall(r'"([^"\\]{6,180})"', clean)
    messages: List[str] = []
    seen: set[str] = set()
    for text in candidates:
        if " " not in text or text.startswith(("/", "http", "rtsp", "application/", "Bearer ")):
            continue
        if re.fullmatch(r"[A-Za-z0-9_.:/-]+", text):
            continue
        if text not in seen:
            seen.add(text)
            messages.append(text)
    return messages


def main() -> None:
    """Genera el inventario consolidado de UX Writing en JSON por salida estándar."""
    inventory: Dict[str, Any] = {"html_views": {}, "js_messages": {}}
    for html_path in sorted(FRONTEND_DIR.glob("*.html")):
        inventory["html_views"][html_path.name] = extract_html_copy(html_path)

    for js_path in sorted((FRONTEND_DIR / "js").rglob("*.js")):
        rel = str(js_path.relative_to(FRONTEND_DIR)).replace("\\", "/")
        msgs = extract_js_messages(js_path)
        if msgs:
            inventory["js_messages"][rel] = msgs

    print(json.dumps(inventory, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
