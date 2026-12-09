"""Modelos de valor de dominio para las ocho métricas computacionales (RF-11 / US-05 / V 1.2).

Define la estructura tipada e inmutable de telemetría operativa compartida entre
Monitoreo en Vivo (/ws/monitoreo) y Modo Evaluación Experimental (/api/evaluacion/mp4),
conforme a las Tablas 4 y 10 de Requisitos_Sistema_VI V 1.2.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


# --- Objeto de valor inmutable para las 8 métricas computacionales del sistema ---
@dataclass(frozen=True)
class MetricasOperativas:
    """Representa las 8 métricas computacionales instantáneas o promediadas del sistema V.I.

    Las cuatro métricas adicionales de efectividad operativa (Precisión, Sensibilidad,
    Puntaje F1 y Exactitud) son exclusivas del Modo Evaluación con Ground Truth (US-09),
    por lo que este objeto modela estrictamente el desempeño computacional y conteo.

    Attributes:
        fps: Velocidad de procesamiento en cuadros por segundo (>= 0.0).
        inferencia_ms: Latencia conjunta de detector YOLO + rastreador ByteTrack en ms (>= 0.0).
        area_cerco_pct: Porcentaje del fotograma cubierto por el cerco de 4 a 6 vértices [0..100].
        cpu_pct: Porcentaje de uso de procesador CPU del servidor [0..100].
        ram_mb: Consumo de memoria RAM residente del servidor en megabytes (>= 0.0).
        gpu_pct: Porcentaje de uso de GPU [0..100] (0.0 % bajo ejecución CPU pura RNF-01).
        ancho_banda_kbs: Tasa de transferencia del payload en kilobytes por segundo (>= 0.0).
        peatones: Cantidad de peatones rastreados actualmente dentro de la zona activa (>= 0).
        alertas: Total acumulado de alertas de merodeo confirmadas en la sesión (>= 0).
    """

    fps: float = 0.0
    inferencia_ms: float = 0.0
    area_cerco_pct: float = 0.0
    cpu_pct: float = 0.0
    ram_mb: float = 0.0
    gpu_pct: float = 0.0
    ancho_banda_kbs: float = 0.0
    peatones: int = 0
    alertas: int = 0

    # Inicialización en cero y serialización redondeada para el contrato WebSocket
    @classmethod
    def iniciales(cls) -> MetricasOperativas:
        """Construye un estado en cero para el arranque o reinicio de una sesión."""
        return cls()

    def to_dict(self) -> dict[str, Any]:
        """Serializa las 8 métricas computacionales al contrato JSON del canal WebSocket.

        Returns:
            Diccionario con valores numéricos redondeados listos para emisión en vivo.
        """
        return {
            "fps": round(max(0.0, float(self.fps)), 1),
            "inferencia_ms": round(max(0.0, float(self.inferencia_ms)), 2),
            "area_cerco_pct": round(min(100.0, max(0.0, float(self.area_cerco_pct))), 2),
            "cpu_pct": round(min(100.0, max(0.0, float(self.cpu_pct))), 1),
            "ram_mb": round(max(0.0, float(self.ram_mb)), 1),
            "gpu_pct": round(min(100.0, max(0.0, float(self.gpu_pct))), 1),
            "ancho_banda_kbs": round(max(0.0, float(self.ancho_banda_kbs)), 1),
            "peatones": max(0, int(self.peatones)),
            "alertas": max(0, int(self.alertas)),
        }


# --- Objeto de valor y cálculo de las 4 métricas de efectividad (Tabla 5 / RF-11 / RF-15) ---
@dataclass(frozen=True)
class MetricasEfectividad:
    """Matriz de confusión y las 4 métricas de efectividad operativa en Modo Evaluación.

    Attributes:
        tp: Verdaderos positivos (merodeos reales correctamente alertados).
        fp: Falsos positivos (alertas disparadas que exceden los positivos reales).
        fn: Falsos negativos (merodeos reales no detectados).
        tn: Verdaderos negativos (peatones normales correctamente ignorados).
        precision: Proporción TP / (TP + FP) en [0.0, 1.0].
        sensibilidad: Recall TP / (TP + FN) en [0.0, 1.0].
        f1_score: Media armónica entre precisión y sensibilidad en [0.0, 1.0].
        exactitud: Accuracy (TP + TN) / (TP + TN + FP + FN) en [0.0, 1.0].
    """

    tp: int = 0
    fp: int = 0
    fn: int = 0
    tn: int = 0
    precision: float = 0.0
    sensibilidad: float = 0.0
    f1_score: float = 0.0
    exactitud: float = 0.0

    def to_confusion_dict(self) -> dict[str, int]:
        """Serializa los conteos TP, FP, FN y TN para `ground_truth_dataset`."""
        return {
            "tp": int(self.tp),
            "fp": int(self.fp),
            "fn": int(self.fn),
            "tn": int(self.tn),
        }


def calcular_metricas_efectividad(
    positivos_reales: int,
    negativos_reales: int,
    alertas_detectadas: int,
) -> MetricasEfectividad:
    """Calcula TP, FP, FN, TN y las 4 métricas de efectividad operativa (Tabla 5).

    Por qué: En Modo Evaluación (.mp4) el evaluador introduce los conteos del Ground Truth
    del dataset público (`positivos_reales` y `negativos_reales`). Contrastar las alertas
    disparadas contra dichos conteos produce de forma determinística y reproducible la
    Precisión, Sensibilidad (Recall), Puntaje F1 y Exactitud para ambos modos.

    Args:
        positivos_reales: Cantidad de eventos de merodeo reales anotados en el video (>= 0).
        negativos_reales: Cantidad de peatones normales sin merodeo en el video (>= 0).
        alertas_detectadas: Cantidad de alertas confirmadas por el sistema en la pasada (>= 0).

    Returns:
        Instancia inmutable `MetricasEfectividad` con conteos y métricas redondeadas a 4 decimales.

    Raises:
        ValueError: Si alguno de los conteos de entrada es negativo.
    """
    pos = int(positivos_reales)
    neg = int(negativos_reales)
    alertas = int(alertas_detectadas)
    if pos < 0 or neg < 0 or alertas < 0:
        raise ValueError("Los conteos de Ground Truth y alertas no pueden ser negativos.")

    tp = min(alertas, pos)
    fp = max(0, alertas - pos)
    fn = max(0, pos - tp)
    tn = max(0, neg - fp)

    precision = (tp / (tp + fp)) if (tp + fp) > 0 else 0.0
    sensibilidad = (tp / (tp + fn)) if (tp + fn) > 0 else 0.0
    f1_score = (
        (2.0 * precision * sensibilidad / (precision + sensibilidad))
        if (precision + sensibilidad) > 0.0
        else 0.0
    )
    total_casos = tp + tn + fp + fn
    exactitud = ((tp + tn) / total_casos) if total_casos > 0 else 0.0

    return MetricasEfectividad(
        tp=tp,
        fp=fp,
        fn=fn,
        tn=tn,
        precision=round(precision, 4),
        sensibilidad=round(sensibilidad, 4),
        f1_score=round(f1_score, 4),
        exactitud=round(exactitud, 4),
    )
