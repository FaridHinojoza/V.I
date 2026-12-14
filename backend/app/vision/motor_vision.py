"""Orquestador MotorVisionYMerodeo compartido por Monitoreo en Vivo y Modo Evaluación.

Unifica en una sola tubería cohesiva (Requisitos_Sistema_VI Capítulo 5.2 - Figura 4):
1. Aislamiento espacial del cerco virtual + detección de personas con YOLO (`EstrategiaCercoVirtual`).
2. Seguimiento continuo multi-objeto con asignación de `track_id` y trayectoria (`IRastreadorPeatones`).
3. Medición de tiempo de permanencia, detección de trayectorias recurrentes y estado del cerco
   (`EvaluadorMerodeo`, US-06 / RF-09).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, List, Optional, Tuple

from backend.app.domain.cerco_virtual import CercoVirtualEnMemoria, EstadoCerco
from backend.app.domain.ports import (
    DeteccionPeaton,
    IDetectorPeatones,
    IRastreadorPeatones,
    ResultadoDeteccionROI,
)
from backend.app.domain.reglas_merodeo import (
    EvaluadorMerodeo,
    ResultadoEvaluacionMerodeo,
    UmbralesMerodeo,
)
from backend.app.vision.estrategias_roi import EstrategiaCercoVirtual


# --- Resultado unificado por cuadro (detecciones ROI + seguimiento + estado de merodeo) ---
@dataclass(frozen=True)
class ResultadoAnalisisCuadro:
    """Resultado unificado de detección, seguimiento ByteTrack y evaluación de merodeo.

    Preserva compatibilidad total con el contrato de `ResultadoDeteccionROI` (US-04 / US-05)
    y añade la telemetría de permanencia y recurrencia de US-06 (`RF-09`).
    """

    resultado_roi: ResultadoDeteccionROI
    evaluacion_merodeo: ResultadoEvaluacionMerodeo

    @property
    def detecciones(self) -> Tuple[DeteccionPeaton, ...]:
        """Peatones detectados y rastreados dentro de la región activa."""
        return self.resultado_roi.detecciones

    @property
    def inferencia_ms(self) -> float:
        """Tiempo de procesamiento del detector y rastreador en milisegundos."""
        return self.resultado_roi.inferencia_ms

    @property
    def area_cerco_pct(self) -> float:
        """Porcentaje de área cubierta por el cerco frente a la escena completa."""
        return self.resultado_roi.area_cerco_pct

    @property
    def imgsz_usado(self) -> int:
        """Resolución múltiplo de 32 utilizada por YOLO en este cuadro."""
        return self.resultado_roi.imgsz_usado

    @property
    def dispositivo(self) -> str:
        """Dispositivo de cómputo informado por el adaptador de detección."""
        return self.resultado_roi.dispositivo

    @property
    def cerco_activo(self) -> bool:
        """Indica si existía un cerco cerrado de 4 a 6 vértices durante el análisis."""
        return self.resultado_roi.cerco_activo

    @property
    def peatones_detectados(self) -> int:
        """Conteo total de peatones actualmente dentro del cerco."""
        return self.resultado_roi.peatones_detectados

    @property
    def estado_cerco(self) -> EstadoCerco:
        """Estado semántico resultante del cerco (verde, amarillo o rojo)."""
        return self.evaluacion_merodeo.estado_cerco

    @property
    def alertas_confirmadas_sesion(self) -> int:
        """Total acumulado de alertas de merodeo confirmadas en la sesión."""
        return self.evaluacion_merodeo.alertas_confirmadas_sesion

    def to_dict(self) -> dict[str, Any]:
        """Serializa el resultado enriquecido para el evento WebSocket `resultado_deteccion`.

        Returns:
            Diccionario JSON compatible con US-04/US-05 más los campos de merodeo de US-06.
        """
        payload = self.resultado_roi.to_dict()
        detecciones_enriquecidas: List[dict[str, Any]] = []

        for det in self.resultado_roi.detecciones:
            item = det.to_dict()
            estado = self.evaluacion_merodeo.obtener_por_track_id(det.track_id)
            if estado is not None:
                item.update(
                    {
                        "tiempo_estancia_seg": round(estado.tiempo_estancia_seg, 2),
                        "distancia_acumulada_w": round(estado.distancia_acumulada_w, 4),
                        "distancia_acumulada_h": round(estado.distancia_acumulada_h, 4),
                        "umbral_distancia_w": round(estado.umbral_distancia_w, 4),
                        "umbral_distancia_h": round(estado.umbral_distancia_h, 4),
                        "puntaje_angular": estado.puntaje_angular,
                        "supera_distancia": estado.supera_distancia,
                        "supera_angulo": estado.supera_angulo,
                        "trayectoria_recurrente": estado.trayectoria_recurrente,
                        "merodeo_por_tiempo": estado.merodeo_por_tiempo,
                        "merodeo_confirmado": estado.merodeo_confirmado,
                        "motivo_alerta": estado.motivo_alerta,
                        "estado_peaton": estado.estado_peaton.value,
                    }
                )
            else:
                item.update(
                    {
                        "tiempo_estancia_seg": 0.0,
                        "distancia_acumulada_w": 0.0,
                        "distancia_acumulada_h": 0.0,
                        "umbral_distancia_w": 0.0,
                        "umbral_distancia_h": 0.0,
                        "puntaje_angular": 0,
                        "supera_distancia": False,
                        "supera_angulo": False,
                        "trayectoria_recurrente": False,
                        "merodeo_por_tiempo": False,
                        "merodeo_confirmado": False,
                        "motivo_alerta": None,
                        "estado_peaton": EstadoCerco.OBSERVACION.value,
                    }
                )
            detecciones_enriquecidas.append(item)

        payload["detecciones"] = detecciones_enriquecidas
        payload["estado_cerco"] = self.evaluacion_merodeo.estado_cerco.value
        payload["merodeo"] = self.evaluacion_merodeo.to_dict()
        return payload


# --- Orquestador del pipeline completo: ROI/YOLO -> ByteTrack -> EvaluadorMerodeo ---
class MotorVisionYMerodeo:
    """Orquesta YOLO + ByteTrack + EvaluadorMerodeo sobre el cerco virtual de una sesión."""

    def __init__(
        self,
        estrategia_cerco: EstrategiaCercoVirtual,
        detector: IDetectorPeatones,
        rastreador: IRastreadorPeatones,
        evaluador_merodeo: Optional[EvaluadorMerodeo] = None,
    ) -> None:
        """Inicializa el motor con instancias aisladas para la sesión activa.

        Args:
            estrategia_cerco: Estrategia de recorte espacial ROI y filtrado Point-in-Polygon.
            detector: Adaptador de detección de personas (YOLO).
            rastreador: Instancia de seguimiento ByteTrack exclusiva de la sesión.
            evaluador_merodeo: Evaluador de permanencia y trayectoria recurrente (US-06).
        """
        self._estrategia = estrategia_cerco
        self._detector = detector
        self._rastreador = rastreador
        self._evaluador = (
            evaluador_merodeo if evaluador_merodeo is not None else EvaluadorMerodeo()
        )

    @property
    def dispositivo(self) -> str:
        """Identificador del dispositivo de cómputo del detector subyacente."""
        return self._detector.dispositivo

    @property
    def evaluador_merodeo(self) -> EvaluadorMerodeo:
        """Acceso de solo lectura al evaluador de reglas de merodeo de la sesión."""
        return self._evaluador

    @property
    def umbrales_activos(self) -> UmbralesMerodeo:
        """Umbrales de merodeo actualmente vigentes en la sesión."""
        return self._evaluador.umbrales

    def actualizar_umbrales(self, nuevos_umbrales: UmbralesMerodeo) -> UmbralesMerodeo:
        """Actualiza los umbrales de permanencia y sensibilidad en caliente."""
        return self._evaluador.actualizar_umbrales(nuevos_umbrales)

    def reiniciar_sesion(self) -> None:
        """Purga pistas de ByteTrack, temporizadores y conteo de alertas al limpiar el cerco."""
        self._rastreador.reiniciar()
        self._evaluador.reiniciar()

    def procesar_cuadro(
        self,
        imagen: Any,
        cerco: CercoVirtualEnMemoria,
        timestamp: Optional[float] = None,
    ) -> ResultadoAnalisisCuadro:
        """Ejecuta un ciclo completo de visión artificial y reglas de merodeo (RF-07 a RF-09).

        Args:
            imagen: Fotograma BGR/RGB en memoria RAM.
            cerco: Cerco virtual dinámico activo en la sesión (4 a 6 vértices).
            timestamp: Marca de tiempo opcional en segundos (útil para videos MP4 y pruebas).

        Returns:
            `ResultadoAnalisisCuadro` con detecciones, rutas, permanencia y alertas.
        """
        resultado_roi = self._estrategia.procesar(
            imagen=imagen,
            cerco=cerco,
            detector=self._detector,
            rastreador=self._rastreador,
        )
        evaluacion = self._evaluador.evaluar(
            cerco=cerco,
            detecciones=resultado_roi.detecciones,
            timestamp=timestamp,
        )
        return ResultadoAnalisisCuadro(
            resultado_roi=resultado_roi,
            evaluacion_merodeo=evaluacion,
        )
