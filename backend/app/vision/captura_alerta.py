"""Generador de capturas fotográficas .jpg anotadas en CPU para alertas (US-08 / RF-13).

Dibuja sobre el fotograma exacto del instante de la infracción (Figura 10):
- El cerco virtual activo en estado de alerta (rojo).
- La caja delimitadora del peatón detectado con etiqueta `ID #XX | X.X s`.
- La polilínea de trayectoria recorrida y el punto de apoyo de pies.
Codifica en JPEG comprimido (`data:image/jpeg;base64,...`) íntegramente en CPU/RAM (RNF-01).
"""

from __future__ import annotations

import base64
from typing import Any, Optional, Sequence, Tuple

import cv2
import numpy as np

from backend.app.domain.cerco_virtual import CercoVirtualEnMemoria
from backend.app.domain.ports import DeteccionPeaton

# Paleta BGR alineada con DESIGN.md (Error #cf2d56, Ink #26251e, Primary #f54e00)
_BGR_ALERTA = (86, 45, 207)
_BGR_INK = (30, 37, 38)
_BGR_BLANCO = (247, 250, 250)
_BGR_TRAYECTORIA = (0, 78, 245)


# --- Preparación del lienzo BGR y superposición visual del cerco, trayectoria y etiqueta ---
def _preparar_lienzo_bgr(imagen: Any) -> np.ndarray:
    """Normaliza la entrada a una copia editable BGR uint8 de al menos 320x240."""
    if isinstance(imagen, np.ndarray) and imagen.ndim == 3 and imagen.shape[2] >= 3:
        return np.ascontiguousarray(imagen[:, :, :3].copy(), dtype=np.uint8)
    if isinstance(imagen, np.ndarray) and imagen.ndim == 2:
        return cv2.cvtColor(imagen.astype(np.uint8), cv2.COLOR_GRAY2BGR)

    # Respaldo defensivo para fotogramas sintéticos en pruebas unitarias sin matriz NumPy
    shape = getattr(imagen, "shape", None)
    alto = int(shape[0]) if shape and len(shape) >= 2 and int(shape[0]) >= 64 else 360
    ancho = int(shape[1]) if shape and len(shape) >= 2 and int(shape[1]) >= 64 else 640
    lienzo = np.full((alto, ancho, 3), (244, 247, 247), dtype=np.uint8)
    return lienzo


def _dibujar_cerco_en_alerta(lienzo: np.ndarray, cerco: CercoVirtualEnMemoria) -> None:
    """Superpone el polígono del cerco de 4 a 6 vértices con relleno translúcido rojo."""
    if not cerco.esta_cerrado:
        return
    alto, ancho = lienzo.shape[:2]
    puntos = np.array(
        [[int(round(vx * ancho)), int(round(vy * alto))] for vx, vy in cerco.vertices],
        dtype=np.int32,
    )
    overlay = lienzo.copy()
    cv2.fillPoly(overlay, [puntos], _BGR_ALERTA)
    cv2.addWeighted(overlay, 0.22, lienzo, 0.78, 0.0, dst=lienzo)
    cv2.polylines(lienzo, [puntos], isClosed=True, color=_BGR_ALERTA, thickness=3, lineType=cv2.LINE_AA)

    for idx, (px, py) in enumerate(puntos, start=1):
        cv2.circle(lienzo, (int(px), int(py)), 5, _BGR_BLANCO, -1, lineType=cv2.LINE_AA)
        cv2.circle(lienzo, (int(px), int(py)), 5, _BGR_ALERTA, 2, lineType=cv2.LINE_AA)
        cv2.putText(
            lienzo,
            f"V{idx}",
            (int(px) + 7, max(16, int(py) - 6)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.42,
            _BGR_INK,
            1,
            cv2.LINE_AA,
        )


def _dibujar_trayectoria_y_caja(
    lienzo: np.ndarray,
    deteccion: DeteccionPeaton,
    track_id: int,
    tiempo_estancia_seg: float,
) -> None:
    """Dibuja la trayectoria recorrida, la caja del peatón y la etiqueta `ID #XX | X.X s`."""
    alto, ancho = lienzo.shape[:2]

    # 1. Polilínea de trayectoria ByteTrack
    ruta: Sequence[Tuple[float, float]] = deteccion.trayectoria
    if len(ruta) >= 2:
        pts_ruta = np.array(
            [[int(round(px * ancho)), int(round(py * alto))] for px, py in ruta],
            dtype=np.int32,
        )
        cv2.polylines(lienzo, [pts_ruta], isClosed=False, color=_BGR_TRAYECTORIA, thickness=2, lineType=cv2.LINE_AA)
        for px, py in pts_ruta:
            cv2.circle(lienzo, (int(px), int(py)), 3, _BGR_INK, -1, lineType=cv2.LINE_AA)

    # 2. Punto de apoyo de pies
    pies_x, pies_y = deteccion.punto_pies
    cv2.circle(
        lienzo,
        (int(round(pies_x * ancho)), int(round(pies_y * alto))),
        4,
        _BGR_ALERTA,
        -1,
        lineType=cv2.LINE_AA,
    )

    # 3. Caja delimitadora y etiqueta superior
    x1 = max(0, min(ancho - 1, int(round(deteccion.x1 * ancho))))
    y1 = max(0, min(alto - 1, int(round(deteccion.y1 * alto))))
    x2 = max(x1 + 2, min(ancho - 1, int(round(deteccion.x2 * ancho))))
    y2 = max(y1 + 2, min(alto - 1, int(round(deteccion.y2 * alto))))
    cv2.rectangle(lienzo, (x1, y1), (x2, y2), _BGR_ALERTA, 2, lineType=cv2.LINE_AA)

    etiqueta = f"ID #{track_id:02d} | {tiempo_estancia_seg:.1f} s"
    (tw, th), baseline = cv2.getTextSize(etiqueta, cv2.FONT_HERSHEY_SIMPLEX, 0.48, 1)
    etiq_y2 = y1 if y1 >= (th + baseline + 8) else min(alto - 1, y1 + th + baseline + 8)
    etiq_y1 = max(0, etiq_y2 - th - baseline - 8)
    etiq_x2 = min(ancho - 1, x1 + tw + 12)
    cv2.rectangle(lienzo, (x1, etiq_y1), (etiq_x2, etiq_y2), _BGR_INK, -1)
    cv2.putText(
        lienzo,
        etiqueta,
        (x1 + 6, etiq_y2 - baseline - 3),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.48,
        _BGR_BLANCO,
        1,
        cv2.LINE_AA,
    )


# --- Punto de entrada: genera la imagen .jpg anotada y la devuelve como Data URI Base64 ---
def generar_captura_alerta_jpg(
    imagen: Any,
    cerco: CercoVirtualEnMemoria,
    deteccion: Optional[DeteccionPeaton],
    track_id: int,
    tiempo_estancia_seg: float,
    calidad_jpeg: int = 85,
) -> str:
    """Renderiza el instante de la alerta en CPU y lo codifica como Data URI `.jpg`.

    Args:
        imagen: Fotograma BGR original del instante de la alerta.
        cerco: Cerco virtual activo en memoria (4 a 6 vértices).
        deteccion: Detección y trayectoria del peatón que disparó la alerta.
        track_id: Identificador continuo asignado por ByteTrack.
        tiempo_estancia_seg: Permanencia acumulada en segundos dentro del cerco.
        calidad_jpeg: Nivel de compresión JPEG (1..100, por defecto 85).

    Returns:
        Cadena Data URI `data:image/jpeg;base64,<contenido>` lista para almacenar
        en `alertas.captura_jpg` y renderizar en el visor web.
    """
    lienzo = _preparar_lienzo_bgr(imagen)
    _dibujar_cerco_en_alerta(lienzo, cerco)
    if deteccion is not None:
        _dibujar_trayectoria_y_caja(
            lienzo=lienzo,
            deteccion=deteccion,
            track_id=track_id,
            tiempo_estancia_seg=tiempo_estancia_seg,
        )

    calidad = max(30, min(95, int(calidad_jpeg)))
    ok, buffer = cv2.imencode(".jpg", lienzo, [int(cv2.IMWRITE_JPEG_QUALITY), calidad])
    if not ok:
        raise RuntimeError("No se pudo codificar la captura fotográfica en formato .jpg.")
    b64 = base64.b64encode(buffer.tobytes()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"
