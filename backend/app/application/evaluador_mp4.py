"""Evaluador experimental dual para videos .mp4 en CPU y RAM (US-09 / RF-15 / CP-07).

Ejecuta dos pasadas aisladas sobre una secuencia .mp4 sin almacenar el archivo de video
en base de datos (RNF-07):
1. Modo Con Cerco Virtual (`EstrategiaCercoVirtual` + ByteTrack + EvaluadorMerodeo).
2. Modo Escena Completa (`EstrategiaEscenaCompleta` + ByteTrack + EvaluadorMerodeo).

Mide las 8 métricas computacionales en ambos modos, registra metadatos de Ground Truth
para extracción .json y persiste automáticamente el documento comparativo en la colección
`evaluaciones` de MongoDB local vinculado a `usuario_id`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import logging
import os
from pathlib import Path
import tempfile
import time
from typing import Any, Callable, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from bson import ObjectId
import cv2
import psutil

from backend.app.domain.cerco_virtual import CercoVirtualEnMemoria
from backend.app.domain.metricas import calcular_metricas_efectividad
from backend.app.domain.ports import DeteccionPeaton, IDetectorPeatones
from backend.app.domain.reglas_merodeo import EvaluadorMerodeo, UmbralesMerodeo
from backend.app.infrastructure.repositorio_mongodb import RepositorioMongoDB
from backend.app.vision.captura_alerta import generar_captura_alerta_jpg
from backend.app.vision.estrategias_roi import (
    EstrategiaCercoVirtual,
    EstrategiaEscenaCompleta,
)
from backend.app.vision.tracker_bytetrack import RastreadorByteTrack

logger = logging.getLogger(__name__)

_MAX_VIDEO_BYTES = 250 * 1024 * 1024  # 250 MB tope defensivo en RAM/disco temporal
_MAX_CUADROS_EVALUACION = 60

try:
    _ZONA_LOCAL = ZoneInfo("America/Guayaquil")
except ZoneInfoNotFoundError:
    _ZONA_LOCAL = timezone(timedelta(hours=-5))


class VideoInvalidoError(ValueError):
    """Excepción de aplicación lanzada cuando el archivo no cumple RNF-06 (.mp4 válido)."""


@dataclass(frozen=True)
class _ResumenPasada:
    """Resumen consolidado de métricas y eventos de una pasada experimental."""

    fps: float
    inferencia_ms: float
    area_pct: float
    cpu_pct: float
    ram_mb: float
    gpu_pct: float
    ancho_banda_kbs: float
    detecciones: int
    alertas: int
    eventos_alerta: Tuple[dict[str, Any], ...]
    frame_destacado: Any = None
    det_destacada: Optional[DeteccionPeaton] = None
    estancia_destacada: float = 0.0


def validar_archivo_mp4(
    nombre_archivo: str,
    contenido: bytes,
    *,
    validar_cabecera_ftyp: bool = True,
) -> str:
    """Valida extensión exclusiva .mp4, tamaño acotado y cabecera ISO BMFF (RNF-06)."""
    limpio = Path((nombre_archivo or "").strip()).name
    if not limpio or not limpio.lower().endswith(".mp4"):
        raise VideoInvalidoError(
            "Formato no compatible: la modalidad de evaluación solo acepta archivos con extensión .mp4 (RNF-06)."
        )
    if not contenido or len(contenido) < 16:
        raise VideoInvalidoError("El archivo .mp4 está vacío o corrupto.")
    if len(contenido) > _MAX_VIDEO_BYTES:
        raise VideoInvalidoError("El archivo .mp4 excede el límite máximo permitido de 250 MB.")
    if validar_cabecera_ftyp and b"ftyp" not in contenido[:64]:
        raise VideoInvalidoError(
            "El contenido del archivo no corresponde a un contenedor de video .mp4 válido."
        )
    return limpio


def leer_fotogramas_mp4(
    contenido: bytes,
    max_cuadros: int = _MAX_CUADROS_EVALUACION,
) -> Tuple[List[Any], float]:
    """Decodifica hasta `max_cuadros` fotogramas representativos de un .mp4 en disco temporal."""
    tmp_path: Optional[str] = None
    cap: Optional[cv2.VideoCapture] = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as tmp:
            tmp.write(contenido)
            tmp_path = tmp.name

        cap = cv2.VideoCapture(tmp_path)
        if not cap.isOpened():
            raise VideoInvalidoError("No se pudo decodificar el archivo .mp4 con OpenCV.")

        fps_raw = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        fps_video = fps_raw if 1.0 <= fps_raw <= 120.0 else 15.0
        total_estimado = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        paso = max(1, total_estimado // max_cuadros) if total_estimado > max_cuadros else 1

        frames: List[Any] = []
        idx = 0
        while len(frames) < max_cuadros:
            ok, frame = cap.read()
            if not ok or frame is None:
                break
            if idx % paso == 0:
                frames.append(frame)
            idx += 1

        if not frames:
            raise VideoInvalidoError("El archivo .mp4 no contiene fotogramas legibles.")
        return frames, fps_video / float(paso)
    finally:
        if cap is not None:
            cap.release()
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def _ejecutar_pasada_modo(
    *,
    frames: Sequence[Any],
    fps_efectivo: float,
    cerco: CercoVirtualEnMemoria,
    detector: IDetectorPeatones,
    usar_cerco: bool,
    umbrales: UmbralesMerodeo,
    padding_pct: float,
    imgsz_max: int,
    conf_min: float,
) -> _ResumenPasada:
    """Ejecuta una corrida completa (Con Cerco o Escena Completa) recolectando las 8 métricas."""
    proceso = psutil.Process()
    proceso.cpu_percent(interval=None)
    nucleos = max(1, psutil.cpu_count(logical=True) or 1)

    estrategia_cerco = EstrategiaCercoVirtual(
        padding_pct=padding_pct,
        imgsz_max=imgsz_max,
        conf_min=conf_min,
    )
    estrategia_completa = EstrategiaEscenaCompleta(imgsz=imgsz_max, conf_min=conf_min)
    rastreador = RastreadorByteTrack(conf_alta=conf_min)
    evaluador = EvaluadorMerodeo(umbrales=umbrales)

    tiempos_ms: List[float] = []
    muestras_cpu: List[float] = []
    muestras_ram: List[float] = []
    track_ids_vistos: set[int] = set()
    pico_detecciones = 0
    eventos_alerta: List[dict[str, Any]] = []
    bytes_procesados = 0

    frame_destacado: Any = frames[0] if frames else None
    det_destacada: Optional[DeteccionPeaton] = None
    estancia_destacada = 0.0
    dt_paso = 1.0 / max(1.0, fps_efectivo)

    t_inicio_total = time.perf_counter()
    for idx, frame in enumerate(frames):
        ts_video = idx * dt_paso
        bytes_procesados += int(getattr(frame, "nbytes", 640 * 480 * 3))

        if usar_cerco:
            res_roi = estrategia_cerco.procesar(
                imagen=frame,
                cerco=cerco,
                detector=detector,
                rastreador=rastreador,
            )
        else:
            res_roi = estrategia_completa.procesar(
                imagen=frame,
                detector=detector,
                cerco_referencia=None,
                rastreador=rastreador,
            )

        ev_merodeo = evaluador.evaluar(
            cerco=cerco,
            detecciones=res_roi.detecciones,
            timestamp=ts_video,
        )

        tiempos_ms.append(float(res_roi.inferencia_ms))
        cpu_inst = min(100.0, max(0.0, proceso.cpu_percent(interval=None) / float(nucleos)))
        ram_inst = proceso.memory_info().rss / (1024.0 * 1024.0)
        muestras_cpu.append(cpu_inst)
        muestras_ram.append(ram_inst)

        pico_detecciones = max(pico_detecciones, len(res_roi.detecciones))
        for det in res_roi.detecciones:
            if det.track_id is not None:
                track_ids_vistos.add(int(det.track_id))

        mapa_det = {int(d.track_id): d for d in res_roi.detecciones if d.track_id is not None}
        for nueva in ev_merodeo.nuevas_alertas:
            eventos_alerta.append(
                {
                    "cuadro": idx,
                    "timestamp_seg": round(ts_video, 2),
                    "track_id": int(nueva.track_id),
                    "motivo_alerta": nueva.motivo_alerta,
                    "tiempo_estancia_seg": round(float(nueva.tiempo_estancia_seg), 2),
                }
            )
            if det_destacada is None and int(nueva.track_id) in mapa_det:
                frame_destacado = frame
                det_destacada = mapa_det[int(nueva.track_id)]
                estancia_destacada = float(nueva.tiempo_estancia_seg)

        if det_destacada is None and res_roi.detecciones:
            frame_destacado = frame
            det_destacada = res_roi.detecciones[0]
            est_prim = ev_merodeo.obtener_por_track_id(det_destacada.track_id)
            estancia_destacada = float(est_prim.tiempo_estancia_seg) if est_prim else 0.0

    duracion_total = max(1e-3, time.perf_counter() - t_inicio_total)
    total_frames = max(1, len(frames))
    inf_prom = sum(tiempos_ms) / total_frames
    fps_prom = round(total_frames / duracion_total, 1)
    cpu_prom = round(sum(muestras_cpu) / len(muestras_cpu), 1) if muestras_cpu else 0.0
    ram_prom = round(sum(muestras_ram) / len(muestras_ram), 1) if muestras_ram else 0.0
    # Ancho de banda interno equivalente en KB/s (tasa de flujo procesado en CPU)
    bw_kbs = round((bytes_procesados / 1024.0) / duracion_total, 1)
    area_pct = round(cerco.calcular_porcentaje_area(), 1) if usar_cerco else 100.0
    total_peatones = len(track_ids_vistos) if track_ids_vistos else pico_detecciones

    return _ResumenPasada(
        fps=fps_prom,
        inferencia_ms=round(inf_prom, 2),
        area_pct=area_pct,
        cpu_pct=cpu_prom,
        ram_mb=ram_prom,
        gpu_pct=0.0,
        ancho_banda_kbs=bw_kbs,
        detecciones=int(total_peatones),
        alertas=int(evaluador.alertas_confirmadas_sesion),
        eventos_alerta=tuple(eventos_alerta),
        frame_destacado=frame_destacado,
        det_destacada=det_destacada,
        estancia_destacada=round(estancia_destacada, 1),
    )


def serializar_evaluacion_documento(doc: dict[str, Any]) -> dict[str, Any]:
    """Serializa un documento de `evaluaciones` de MongoDB al contrato JSON oficial."""
    fecha_raw = doc.get("fecha_evaluacion")
    if isinstance(fecha_raw, datetime):
        fecha_utc = (
            fecha_raw if fecha_raw.tzinfo is not None else fecha_raw.replace(tzinfo=timezone.utc)
        )
    else:
        fecha_utc = datetime.now(timezone.utc)
    fecha_local = fecha_utc.astimezone(_ZONA_LOCAL)

    gt_dataset = doc.get("ground_truth_dataset")
    if not isinstance(gt_dataset, dict):
        gt_dataset = doc.get("ground_truth", {}) if isinstance(doc.get("ground_truth"), dict) else {}

    return {
        "id": str(doc.get("_id", "")),
        "usuario_id": str(doc["usuario_id"]) if doc.get("usuario_id") is not None else None,
        "nombre_video": str(doc.get("nombre_video", "")),
        "porcentaje_area_cerco": round(float(doc.get("porcentaje_area_cerco", 0.0)), 1),
        "fps_con_cerco": round(float(doc.get("fps_con_cerco", 0.0)), 1),
        "fps_escena_completa": round(float(doc.get("fps_escena_completa", 0.0)), 1),
        "inferencia_ms_con_cerco": round(float(doc.get("inferencia_ms_con_cerco", 0.0)), 2),
        "inferencia_ms_escena_completa": round(
            float(doc.get("inferencia_ms_escena_completa", 0.0)), 2
        ),
        "cpu_pct_con_cerco": round(float(doc.get("cpu_pct_con_cerco", 0.0)), 1),
        "cpu_pct_escena_completa": round(float(doc.get("cpu_pct_escena_completa", 0.0)), 1),
        "ram_mb_con_cerco": round(float(doc.get("ram_mb_con_cerco", 0.0)), 1),
        "ram_mb_escena_completa": round(float(doc.get("ram_mb_escena_completa", 0.0)), 1),
        "gpu_pct_con_cerco": round(float(doc.get("gpu_pct_con_cerco", 0.0)), 1),
        "gpu_pct_escena_completa": round(float(doc.get("gpu_pct_escena_completa", 0.0)), 1),
        "ancho_banda_kbs_con_cerco": round(
            float(doc.get("ancho_banda_kbs_con_cerco", 0.0)), 1
        ),
        "ancho_banda_kbs_escena_completa": round(
            float(doc.get("ancho_banda_kbs_escena_completa", 0.0)), 1
        ),
        "detecciones_con_cerco": int(doc.get("detecciones_con_cerco", 0)),
        "detecciones_escena_completa": int(doc.get("detecciones_escena_completa", 0)),
        "alertas_con_cerco": int(doc.get("alertas_con_cerco", 0)),
        "alertas_escena_completa": int(doc.get("alertas_escena_completa", 0)),
        "precision_con_cerco": round(float(doc.get("precision_con_cerco", 0.0)), 4),
        "precision_escena_completa": round(float(doc.get("precision_escena_completa", 0.0)), 4),
        "sensibilidad_con_cerco": round(float(doc.get("sensibilidad_con_cerco", 0.0)), 4),
        "sensibilidad_escena_completa": round(
            float(doc.get("sensibilidad_escena_completa", 0.0)), 4
        ),
        "f1_score_con_cerco": round(float(doc.get("f1_score_con_cerco", 0.0)), 4),
        "f1_score_escena_completa": round(float(doc.get("f1_score_escena_completa", 0.0)), 4),
        "exactitud_con_cerco": round(float(doc.get("exactitud_con_cerco", 0.0)), 4),
        "exactitud_escena_completa": round(float(doc.get("exactitud_escena_completa", 0.0)), 4),
        "cuadros_procesados": int(doc.get("cuadros_procesados", 0)),
        "ground_truth_dataset": gt_dataset,
        "ground_truth": gt_dataset,
        "fecha_evaluacion": fecha_utc.isoformat(),
        "fecha": fecha_local.strftime("%d/%m/%Y"),
        "hora": fecha_local.strftime("%H:%M:%S"),
    }


class EvaluadorExperimentalMP4:
    """Orquesta la evaluación comparativa dual de videos .mp4 en CPU/RAM (US-09 / RF-15)."""

    def __init__(
        self,
        repositorio: RepositorioMongoDB,
        detector: IDetectorPeatones,
        *,
        padding_pct: float = 0.15,
        imgsz_max: int = 640,
        conf_min: float = 0.35,
        frame_reader: Optional[Callable[[bytes, int], Tuple[List[Any], float]]] = None,
    ) -> None:
        self._repositorio = repositorio
        self._detector = detector
        self._padding_pct = padding_pct
        self._imgsz_max = imgsz_max
        self._conf_min = conf_min
        self._frame_reader = frame_reader or leer_fotogramas_mp4

    def ejecutar_comparativa_dual(
        self,
        *,
        nombre_archivo: str,
        contenido_mp4: bytes,
        vertices: Sequence[Any],
        usuario_id: ObjectId,
        umbrales: Optional[UmbralesMerodeo] = None,
        positivos_reales: int = 0,
        negativos_reales: int = 0,
        max_cuadros: int = _MAX_CUADROS_EVALUACION,
    ) -> dict[str, Any]:
        """Valida .mp4 y cerco (4-6 vértices), ejecuta ambas pasadas y persiste en MongoDB."""
        validar_cabecera = self._frame_reader is leer_fotogramas_mp4
        nombre_seguro = validar_archivo_mp4(
            nombre_archivo,
            contenido_mp4,
            validar_cabecera_ftyp=validar_cabecera,
        )
        cerco = CercoVirtualEnMemoria(vertices)
        umbrales_activos = umbrales if umbrales is not None else UmbralesMerodeo()

        frames, fps_efectivo = self._frame_reader(contenido_mp4, max_cuadros)
        res_cerco = _ejecutar_pasada_modo(
            frames=frames,
            fps_efectivo=fps_efectivo,
            cerco=cerco,
            detector=self._detector,
            usar_cerco=True,
            umbrales=umbrales_activos,
            padding_pct=self._padding_pct,
            imgsz_max=self._imgsz_max,
            conf_min=self._conf_min,
        )
        res_completa = _ejecutar_pasada_modo(
            frames=frames,
            fps_efectivo=fps_efectivo,
            cerco=cerco,
            detector=self._detector,
            usar_cerco=False,
            umbrales=umbrales_activos,
            padding_pct=self._padding_pct,
            imgsz_max=self._imgsz_max,
            conf_min=self._conf_min,
        )

        ef_cerco = calcular_metricas_efectividad(
            positivos_reales=positivos_reales,
            negativos_reales=negativos_reales,
            alertas_detectadas=res_cerco.alertas,
        )
        ef_completa = calcular_metricas_efectividad(
            positivos_reales=positivos_reales,
            negativos_reales=negativos_reales,
            alertas_detectadas=res_completa.alertas,
        )

        def _anotar_eventos_gt(
            eventos: Sequence[dict[str, Any]], tp_count: int
        ) -> list[dict[str, Any]]:
            return [
                {
                    **ev,
                    "ground_truth_alerta": {
                        "clasificacion": "TP" if idx < tp_count else "FP",
                    },
                }
                for idx, ev in enumerate(eventos)
            ]

        ahora = datetime.now(timezone.utc)
        ground_truth_dataset = {
            "formato_exportacion": "json",
            "positivos_reales": int(positivos_reales),
            "negativos_reales": int(negativos_reales),
            "con_cerco": ef_cerco.to_confusion_dict(),
            "escena_completa": ef_completa.to_confusion_dict(),
            "metricas_efectividad_objetivo": [
                "precision",
                "sensibilidad_recall",
                "puntaje_f1",
                "exactitud_accuracy",
            ],
            "umbrales_sesion": umbrales_activos.to_dict(),
            "eventos_con_cerco": _anotar_eventos_gt(res_cerco.eventos_alerta, ef_cerco.tp),
            "eventos_escena_completa": _anotar_eventos_gt(
                res_completa.eventos_alerta, ef_completa.tp
            ),
        }

        documento = {
            "nombre_video": nombre_seguro,
            "porcentaje_area_cerco": res_cerco.area_pct,
            "fps_con_cerco": res_cerco.fps,
            "fps_escena_completa": res_completa.fps,
            "inferencia_ms_con_cerco": res_cerco.inferencia_ms,
            "inferencia_ms_escena_completa": res_completa.inferencia_ms,
            "cpu_pct_con_cerco": res_cerco.cpu_pct,
            "cpu_pct_escena_completa": res_completa.cpu_pct,
            "ram_mb_con_cerco": res_cerco.ram_mb,
            "ram_mb_escena_completa": res_completa.ram_mb,
            "gpu_pct_con_cerco": res_cerco.gpu_pct,
            "gpu_pct_escena_completa": res_completa.gpu_pct,
            "ancho_banda_kbs_con_cerco": res_cerco.ancho_banda_kbs,
            "ancho_banda_kbs_escena_completa": res_completa.ancho_banda_kbs,
            "detecciones_con_cerco": res_cerco.detecciones,
            "detecciones_escena_completa": res_completa.detecciones,
            "alertas_con_cerco": res_cerco.alertas,
            "alertas_escena_completa": res_completa.alertas,
            "precision_con_cerco": ef_cerco.precision,
            "precision_escena_completa": ef_completa.precision,
            "sensibilidad_con_cerco": ef_cerco.sensibilidad,
            "sensibilidad_escena_completa": ef_completa.sensibilidad,
            "f1_score_con_cerco": ef_cerco.f1_score,
            "f1_score_escena_completa": ef_completa.f1_score,
            "exactitud_con_cerco": ef_cerco.exactitud,
            "exactitud_escena_completa": ef_completa.exactitud,
            "cuadros_procesados": len(frames),
            "ground_truth_dataset": ground_truth_dataset,
            "fecha_evaluacion": ahora,
        }
        inserted_id = self._repositorio.guardarEvaluacionAutomatica(
            documento,
            usuario_id=usuario_id,
        )
        doc_guardado = dict(documento)
        doc_guardado["_id"] = inserted_id
        doc_guardado["usuario_id"] = usuario_id

        resultado = serializar_evaluacion_documento(doc_guardado)
        if res_cerco.frame_destacado is not None:
            track_vista = (
                int(res_cerco.det_destacada.track_id)
                if res_cerco.det_destacada and res_cerco.det_destacada.track_id is not None
                else 1
            )
            resultado["preview_anotado_jpg"] = generar_captura_alerta_jpg(
                imagen=res_cerco.frame_destacado,
                cerco=cerco,
                deteccion=res_cerco.det_destacada,
                track_id=track_vista,
                tiempo_estancia_seg=res_cerco.estancia_destacada,
            )
        else:
            resultado["preview_anotado_jpg"] = ""

        logger.info(
            "Evaluación dual guardada en MongoDB: id=%s video=%s area=%.1f%% fps=%.1f vs %.1f",
            inserted_id,
            nombre_seguro,
            res_cerco.area_pct,
            res_cerco.fps,
            res_completa.fps,
        )
        return resultado

    def listar_evaluaciones_usuario(
        self,
        usuario_id: ObjectId,
        *,
        limite: int = 50,
    ) -> List[dict[str, Any]]:
        """Consulta las evaluaciones comparativas del usuario autenticado."""
        docs = self._repositorio.consultarEvaluaciones(usuario_id=usuario_id)
        tope = max(1, min(200, int(limite)))
        return [serializar_evaluacion_documento(doc) for doc in docs[:tope]]
