"""Evaluador de reglas de merodeo peatonal en memoria de sesión (US-06 / RF-09 / CP-05).

Implementa la lógica de dominio central de la Épica EP-03:
- Verifica qué peatones rastreados por ByteTrack se encuentran dentro de `CercoVirtualEnMemoria`
  mediante Point-in-Polygon (Ray-Casting).
- Acumula con precisión los segundos de permanencia (`tiempo_estancia_seg`) por `track_id`
  con tolerancia acotada ante oclusiones breves para evitar reinicios espurios del temporizador.
- Integra `AnalizadorTrayectoriaRecurrente` basado en el criterio de Zhang et al. (2023)
  (deadband anti-jitter + distancia acumulada DH/DW escalada al bounding box del cerco +
  cambios angulares >90°/+1 y >160°/+2 con regla combinada Distancia AND Ángulo).
- Deriva el estado semántico del cerco (Verde -> Amarillo -> Rojo) y contabiliza alertas
  confirmadas sin duplicaciones por peatón mientras persiste el episodio de merodeo.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import math
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from backend.app.domain.cerco_virtual import CercoVirtualEnMemoria, EstadoCerco
from backend.app.domain.ports import DeteccionPeaton
from backend.app.domain.trayectoria_recurrente import (
    AnalizadorTrayectoriaRecurrente,
    NivelSensibilidadTrayectoria,
    PERFILES_SENSIBILIDAD_TRAYECTORIA,
    ResultadoTrayectoria,
)


# --- Motivos de alerta y configuración validada de umbrales de merodeo ---
class MotivoAlertaMerodeo(str, Enum):
    """Motivos oficiales de confirmación de merodeo (Requisitos_Sistema_VI Tabla 9)."""

    TIEMPO_PERMANENCIA = "Exceso de tiempo de permanencia"
    TRAYECTORIA_RECURRENTE = "Trayectoria recurrente"


@dataclass(frozen=True)
class UmbralesMerodeo:
    """Umbrales activos de la sesión para la evaluación de merodeo peatonal (US-06 / RF-09).

    Attributes:
        tiempo_permanencia_seg: Segundos límite dentro del cerco antes de confirmar alerta [5..300].
        sensibilidad_trayectoria: Nivel de sensibilidad (Baja/Media/Alta) mapeado a presets de Zhang.
        tolerancia_ausencia_seg: Ventana de gracia (s) ante oclusión breve antes de purgar pista.
        max_dt_cuadro_seg: Tope defensivo de incremento temporal entre dos cuadros consecutivos.
    """

    tiempo_permanencia_seg: float = 15.0
    sensibilidad_trayectoria: NivelSensibilidadTrayectoria = (
        NivelSensibilidadTrayectoria.MEDIA
    )
    tolerancia_ausencia_seg: float = 3.0
    max_dt_cuadro_seg: float = 10.0

    TIEMPO_MIN_SEG: float = 5.0
    TIEMPO_MAX_SEG: float = 300.0

    def __post_init__(self) -> None:
        if isinstance(self.tiempo_permanencia_seg, bool):
            raise ValueError(
                f"El umbral de tiempo de permanencia debe ser un número real; se recibió {self.tiempo_permanencia_seg!r}."
            )
        tiempo = float(self.tiempo_permanencia_seg)
        if not math.isfinite(tiempo) or not (self.TIEMPO_MIN_SEG <= tiempo <= self.TIEMPO_MAX_SEG):
            raise ValueError(
                f"El umbral de tiempo de permanencia debe estar entre {self.TIEMPO_MIN_SEG:.0f} "
                f"y {self.TIEMPO_MAX_SEG:.0f} segundos; se recibió {tiempo}."
            )
        sensibilidad = NivelSensibilidadTrayectoria.desde_valor(
            self.sensibilidad_trayectoria
        )
        object.__setattr__(self, "tiempo_permanencia_seg", round(tiempo, 2))
        object.__setattr__(self, "sensibilidad_trayectoria", sensibilidad)
        if float(self.tolerancia_ausencia_seg) < 0.0:
            raise ValueError("La tolerancia de ausencia no puede ser negativa.")
        if float(self.max_dt_cuadro_seg) <= 0.0:
            raise ValueError("El tope temporal por fotograma debe ser mayor que cero.")

    def to_dict(self) -> dict[str, Any]:
        """Serializa los umbrales vigentes (incluyendo parámetros Zhang) para WebSocket."""
        perfil = PERFILES_SENSIBILIDAD_TRAYECTORIA[self.sensibilidad_trayectoria]
        return {
            "tiempo_permanencia_seg": self.tiempo_permanencia_seg,
            "sensibilidad_trayectoria": self.sensibilidad_trayectoria.value,
            "nivel_trayectoria": self.sensibilidad_trayectoria.nivel_entero,
            "factor_distancia": perfil.factor_distancia,
            "umbral_cambios_angulares": perfil.umbral_cambios_angulares,
            "tolerancia_ausencia_seg": round(float(self.tolerancia_ausencia_seg), 2),
        }


# --- Estructuras inmutables de salida (por peatón y consolidadas del fotograma) ---
@dataclass(frozen=True)
class EstadoPeatonMerodeo:
    """Instantánea inmutable del análisis de merodeo de un peatón dentro del cerco."""

    track_id: int
    dentro_cerco: bool
    tiempo_estancia_seg: float
    distancia_acumulada_w: float
    distancia_acumulada_h: float
    umbral_distancia_w: float
    umbral_distancia_h: float
    puntaje_angular: int
    supera_distancia: bool
    supera_angulo: bool
    trayectoria_recurrente: bool
    merodeo_por_tiempo: bool
    merodeo_confirmado: bool
    motivo_alerta: Optional[str]
    estado_peaton: EstadoCerco

    def to_dict(self) -> dict[str, Any]:
        """Serializa el estado de merodeo individual al contrato JSON de telemetría."""
        return {
            "track_id": int(self.track_id),
            "dentro_cerco": bool(self.dentro_cerco),
            "tiempo_estancia_seg": round(float(self.tiempo_estancia_seg), 2),
            "distancia_acumulada_w": round(float(self.distancia_acumulada_w), 4),
            "distancia_acumulada_h": round(float(self.distancia_acumulada_h), 4),
            "umbral_distancia_w": round(float(self.umbral_distancia_w), 4),
            "umbral_distancia_h": round(float(self.umbral_distancia_h), 4),
            "puntaje_angular": int(self.puntaje_angular),
            "supera_distancia": bool(self.supera_distancia),
            "supera_angulo": bool(self.supera_angulo),
            "trayectoria_recurrente": bool(self.trayectoria_recurrente),
            "merodeo_por_tiempo": bool(self.merodeo_por_tiempo),
            "merodeo_confirmado": bool(self.merodeo_confirmado),
            "motivo_alerta": self.motivo_alerta,
            "estado_peaton": self.estado_peaton.value,
        }


@dataclass(frozen=True)
class ResultadoEvaluacionMerodeo:
    """Resultado consolidado de evaluar todos los peatones en un fotograma (RF-09)."""

    estado_cerco: EstadoCerco
    peatones: Tuple[EstadoPeatonMerodeo, ...]
    nuevas_alertas: Tuple[EstadoPeatonMerodeo, ...]
    alertas_confirmadas_sesion: int
    umbrales_activos: UmbralesMerodeo

    @property
    def peatones_en_alerta(self) -> int:
        """Cantidad de peatones activos actualmente en condición confirmada de merodeo."""
        return sum(1 for p in self.peatones if p.merodeo_confirmado)

    def obtener_por_track_id(self, track_id: Optional[int]) -> Optional[EstadoPeatonMerodeo]:
        """Busca el estado de merodeo asociado a un `track_id` concreto."""
        if track_id is None:
            return None
        for peaton in self.peatones:
            if peaton.track_id == track_id:
                return peaton
        return None

    def to_dict(self) -> dict[str, Any]:
        """Serializa el resumen de merodeo del cuadro para el canal WebSocket."""
        return {
            "estado_cerco": self.estado_cerco.value,
            "peatones_en_cerco": len(self.peatones),
            "peatones_en_alerta": self.peatones_en_alerta,
            "alertas_confirmadas": int(self.alertas_confirmadas_sesion),
            "nuevas_alertas": [a.to_dict() for a in self.nuevas_alertas],
            "umbrales_activos": self.umbrales_activos.to_dict(),
        }


# --- Estado interno en RAM por track_id y verificación geométrica de inclusión ---
class _RegistroPeatonEnCerco:
    """Estado mutable interno en RAM de un peatón mientras permanece en vigilancia."""

    def __init__(self, track_id: int, timestamp_inicial: float) -> None:
        self.track_id = int(track_id)
        self.tiempo_estancia_seg: float = 0.0
        self.ultimo_ts_dentro: float = float(timestamp_inicial)
        self.alerta_emitida: bool = False
        self.motivo_primario: Optional[str] = None
        self.ultimo_resultado_ruta: ResultadoTrayectoria = ResultadoTrayectoria()


def peaton_dentro_del_cerco(
    deteccion: DeteccionPeaton,
    cerco: CercoVirtualEnMemoria,
) -> bool:
    """Verifica geométricamente si un peatón está dentro del polígono (RF-09).

    Por qué se verifican `punto_pies` y `centroide`:
    Mantiene consistencia exacta con `EstrategiaCercoVirtual._filtrar_en_poligono`,
    soportando tanto cámaras elevadas (donde el punto de apoyo en el piso determina
    la entrada) como planos frontales donde los pies pueden quedar parcialmente ocluidos.

    Args:
        deteccion: Peatón detectado/rastreado en coordenadas normalizadas [0.0, 1.0].
        cerco: Cerco virtual activo en memoria.

    Returns:
        True si el peatón pertenece al interior del cerco cerrado; False en caso contrario.
    """
    if not cerco.esta_cerrado:
        return False
    pies_x, pies_y = deteccion.punto_pies
    cx, cy = deteccion.centroide
    return cerco.punto_dentro(pies_x, pies_y) or cerco.punto_dentro(cx, cy)


# --- Motor de reglas de merodeo: temporizadores, recurrencia y máquina de estados ---
class EvaluadorMerodeo:
    """Motor de reglas de merodeo aislado por sesión o corrida experimental (US-06 / RF-09).

    Mide el tiempo de permanencia acumulado dentro del polígono de 4 a 6 vértices y evalúa
    trayectorias recurrentes por `track_id` según los `UmbralesMerodeo` activos en memoria.
    """

    def __init__(
        self,
        umbrales: Optional[UmbralesMerodeo] = None,
        analizador_trayectoria: Optional[AnalizadorTrayectoriaRecurrente] = None,
    ) -> None:
        """Inicializa el evaluador limpio en memoria RAM sin persistencia previa.

        Args:
            umbrales: Umbrales de tiempo y sensibilidad activos al iniciar la sesión.
            analizador_trayectoria: Analizador opcional inyectable para pruebas unitarias.
        """
        self._umbrales = umbrales if umbrales is not None else UmbralesMerodeo()
        self._analizador = (
            analizador_trayectoria
            if analizador_trayectoria is not None
            else AnalizadorTrayectoriaRecurrente(
                sensibilidad=self._umbrales.sensibilidad_trayectoria
            )
        )
        self._registros: Dict[int, _RegistroPeatonEnCerco] = {}
        self._alertas_confirmadas_sesion: int = 0

    @property
    def umbrales(self) -> UmbralesMerodeo:
        """Retorna los umbrales de merodeo vigentes en la sesión."""
        return self._umbrales

    @property
    def alertas_confirmadas_sesion(self) -> int:
        """Contador acumulado de episodios únicos de merodeo confirmados en la sesión."""
        return self._alertas_confirmadas_sesion

    @property
    def pistas_activas(self) -> int:
        """Cantidad de peatones con temporizador retenido actualmente en memoria."""
        return len(self._registros)

    def actualizar_umbrales(self, nuevos_umbrales: UmbralesMerodeo) -> UmbralesMerodeo:
        """Actualiza los umbrales en caliente sin reiniciar video ni temporizadores activos.

        Args:
            nuevos_umbrales: Nueva configuración validada de tiempo y sensibilidad.

        Returns:
            La instancia `UmbralesMerodeo` recién aplicada.
        """
        self._umbrales = nuevos_umbrales
        self._analizador.actualizar_sensibilidad(nuevos_umbrales.sensibilidad_trayectoria)
        return self._umbrales

    def reiniciar(self) -> None:
        """Reinicia todos los temporizadores, trayectorias y conteo de alertas en RAM."""
        self._registros.clear()
        self._analizador.reiniciar()
        self._alertas_confirmadas_sesion = 0

    # Gestión interna de pistas en memoria y evaluación individual por peatón
    def _purgar_pistas_expiradas(
        self,
        ids_presentes_en_cerco: set[int],
        ahora: float,
    ) -> None:
        """Libera de RAM los peatones ausentes del cerco más allá de la ventana de gracia."""
        tolerancia = float(self._umbrales.tolerancia_ausencia_seg)
        expirados = [
            tid
            for tid, reg in self._registros.items()
            if tid not in ids_presentes_en_cerco
            and (ahora - reg.ultimo_ts_dentro) > tolerancia
        ]
        for tid in expirados:
            self._registros.pop(tid, None)
            self._analizador.eliminar_pista(tid)

    def _evaluar_registro_peaton(
        self,
        det: DeteccionPeaton,
        ahora: float,
        ancho_ref: float,
        alto_ref: float,
    ) -> Tuple[EstadoPeatonMerodeo, bool]:
        """Actualiza tiempo de estancia y trayectoria de Zhang para un peatón en el cerco."""
        assert det.track_id is not None
        tid = int(det.track_id)
        reg = self._registros.get(tid)

        if reg is None:
            reg = _RegistroPeatonEnCerco(track_id=tid, timestamp_inicial=ahora)
            self._registros[tid] = reg
        else:
            dt = max(0.0, ahora - reg.ultimo_ts_dentro)
            # Acotar saltos abruptos si el cliente pausó la pestaña o hubo congelamiento
            reg.tiempo_estancia_seg += min(dt, float(self._umbrales.max_dt_cuadro_seg))
            reg.ultimo_ts_dentro = ahora

        resultado_ruta = self._analizador.registrar_y_evaluar(
            tid,
            det.punto_pies,
            ancho_ref=ancho_ref,
            alto_ref=alto_ref,
        )
        reg.ultimo_resultado_ruta = resultado_ruta

        por_tiempo = reg.tiempo_estancia_seg >= self._umbrales.tiempo_permanencia_seg
        por_trayectoria = resultado_ruta.es_recurrente
        confirmado = por_tiempo or por_trayectoria

        motivo: Optional[str] = None
        if confirmado:
            if reg.motivo_primario is not None and (
                (reg.motivo_primario == MotivoAlertaMerodeo.TIEMPO_PERMANENCIA.value and por_tiempo)
                or (
                    reg.motivo_primario == MotivoAlertaMerodeo.TRAYECTORIA_RECURRENTE.value
                    and por_trayectoria
                )
            ):
                motivo = reg.motivo_primario
            elif por_tiempo:
                motivo = MotivoAlertaMerodeo.TIEMPO_PERMANENCIA.value
            else:
                motivo = MotivoAlertaMerodeo.TRAYECTORIA_RECURRENTE.value
            reg.motivo_primario = motivo
        else:
            reg.motivo_primario = None

        es_nueva_alerta = False
        if confirmado and not reg.alerta_emitida:
            reg.alerta_emitida = True
            self._alertas_confirmadas_sesion += 1
            es_nueva_alerta = True

        estado_individual = EstadoCerco.ALERTA if confirmado else EstadoCerco.OBSERVACION
        estado = EstadoPeatonMerodeo(
            track_id=tid,
            dentro_cerco=True,
            tiempo_estancia_seg=round(reg.tiempo_estancia_seg, 2),
            distancia_acumulada_w=round(resultado_ruta.distancia_acumulada_w, 4),
            distancia_acumulada_h=round(resultado_ruta.distancia_acumulada_h, 4),
            umbral_distancia_w=round(resultado_ruta.umbral_distancia_w, 4),
            umbral_distancia_h=round(resultado_ruta.umbral_distancia_h, 4),
            puntaje_angular=resultado_ruta.puntaje_angular,
            supera_distancia=resultado_ruta.supera_distancia,
            supera_angulo=resultado_ruta.supera_angulo,
            trayectoria_recurrente=por_trayectoria,
            merodeo_por_tiempo=por_tiempo,
            merodeo_confirmado=confirmado,
            motivo_alerta=motivo,
            estado_peaton=estado_individual,
        )
        return estado, es_nueva_alerta

    # Ciclo principal de evaluación por fotograma: actualiza estados y transiciona el cerco
    def evaluar(
        self,
        cerco: CercoVirtualEnMemoria,
        detecciones: Sequence[DeteccionPeaton],
        timestamp: Optional[float] = None,
    ) -> ResultadoEvaluacionMerodeo:
        """Ejecuta un ciclo completo de evaluación de merodeo sobre los peatones del cuadro.

        Args:
            cerco: Cerco virtual dinámico activo en la sesión (4 a 6 vértices).
            detecciones: Peatones rastreados por ByteTrack en el cuadro actual.
            timestamp: Reloj monotónico o de video en segundos (si es None usa `time.monotonic()`).

        Returns:
            `ResultadoEvaluacionMerodeo` con estados por peatón, alertas nuevas y color del cerco.
        """
        if not cerco.esta_cerrado:
            cerco.estado = EstadoCerco.NORMAL
            return ResultadoEvaluacionMerodeo(
                estado_cerco=EstadoCerco.NORMAL,
                peatones=(),
                nuevas_alertas=(),
                alertas_confirmadas_sesion=self._alertas_confirmadas_sesion,
                umbrales_activos=self._umbrales,
            )

        ahora = float(timestamp) if timestamp is not None else time.monotonic()
        bbox = cerco.obtener_bounding_box()
        ancho_ref = (bbox[2] - bbox[0]) if bbox is not None else 1.0
        alto_ref = (bbox[3] - bbox[1]) if bbox is not None else 1.0

        estados: List[EstadoPeatonMerodeo] = []
        nuevas_alertas: List[EstadoPeatonMerodeo] = []
        ids_en_cerco: set[int] = set()

        for det in detecciones:
            if det.track_id is None:
                continue
            if not peaton_dentro_del_cerco(det, cerco):
                continue
            tid = int(det.track_id)
            if tid in ids_en_cerco:
                continue
            ids_en_cerco.add(tid)

            estado_peaton, es_nueva = self._evaluar_registro_peaton(
                det,
                ahora,
                ancho_ref=ancho_ref,
                alto_ref=alto_ref,
            )
            estados.append(estado_peaton)
            if es_nueva:
                nuevas_alertas.append(estado_peaton)

        self._purgar_pistas_expiradas(ids_en_cerco, ahora)

        if any(e.merodeo_confirmado for e in estados):
            estado_cerco = EstadoCerco.ALERTA
        elif len(estados) > 0:
            estado_cerco = EstadoCerco.OBSERVACION
        else:
            estado_cerco = EstadoCerco.NORMAL

        cerco.estado = estado_cerco
        estados.sort(key=lambda item: item.track_id)
        nuevas_alertas.sort(key=lambda item: item.track_id)

        return ResultadoEvaluacionMerodeo(
            estado_cerco=estado_cerco,
            peatones=tuple(estados),
            nuevas_alertas=tuple(nuevas_alertas),
            alertas_confirmadas_sesion=self._alertas_confirmadas_sesion,
            umbrales_activos=self._umbrales,
        )
