"""Rutas REST autenticadas para Modo Evaluación Experimental .MP4 (US-09 / RF-15 / CP-07)."""

from __future__ import annotations

import json
import logging
from typing import Any, Optional

from bson import ObjectId
from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from pymongo.errors import PyMongoError

from backend.app.api.routes_alertas import _get_servicio_alertas, _resolver_usuario_autenticado
from backend.app.api.routes_auth import get_gestor_sesion
from backend.app.api.schemas import (
    EvaluacionComparativaResponse,
    ListadoEvaluacionesResponse,
)
from backend.app.application.evaluador_mp4 import (
    EvaluadorExperimentalMP4,
    VideoInvalidoError,
)
from backend.app.application.gestor_sesion import GestorSesionUnica
from backend.app.application.servicio_alertas import ServicioAlertas
from backend.app.core.concurrency import ejecutar_inferencia_cpu
from backend.app.core.config import Settings
from backend.app.domain.cerco_virtual import CercoInvalidoError
from backend.app.domain.ports import IDetectorPeatones
from backend.app.domain.reglas_merodeo import UmbralesMerodeo
from backend.app.infrastructure.repositorio_mongodb import RepositorioMongoDB
from backend.app.vision.yolo_detector import DetectorYOLOCPU

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/evaluacion", tags=["Modo Evaluación Experimental"])


def _obtener_evaluador(request: Request) -> EvaluadorExperimentalMP4:
    """Construye o recupera `EvaluadorExperimentalMP4` en CPU/RAM con soporte de inyección."""
    evaluador_inyectado: Optional[EvaluadorExperimentalMP4] = getattr(
        request.app.state, "evaluador_mp4", None
    )
    if evaluador_inyectado is not None:
        return evaluador_inyectado

    repo: Optional[RepositorioMongoDB] = getattr(request.app.state, "repositorio", None)
    if repo is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Repositorio de base de datos no inicializado.",
        )

    detector: Optional[IDetectorPeatones] = getattr(request.app.state, "detector_yolo", None)
    settings: Optional[Settings] = getattr(request.app.state, "settings", None)
    if detector is None:
        model_path = settings.yolo_model_path if settings is not None else "models/yolo11n.pt"
        detector = DetectorYOLOCPU.obtener_instancia(model_path=model_path)

    frame_reader = getattr(request.app.state, "mp4_frame_reader", None)
    return EvaluadorExperimentalMP4(
        repositorio=repo,
        detector=detector,
        padding_pct=settings.roi_padding_pct if settings is not None else 0.15,
        imgsz_max=settings.yolo_imgsz_max if settings is not None else 640,
        conf_min=settings.yolo_conf_threshold if settings is not None else 0.35,
        frame_reader=frame_reader,
    )


def _parsear_vertices_form(raw_vertices: str) -> list[Any]:
    """Parsea la cadena JSON de 4 a 6 vértices recibida en el formulario multipart."""
    try:
        parsed = json.loads(raw_vertices)
    except json.JSONDecodeError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El campo 'vertices' debe contener un arreglo JSON válido de 4 a 6 puntos.",
        ) from err
    if not isinstance(parsed, list):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El campo 'vertices' debe ser una lista de vértices normalizados.",
        )
    return parsed


@router.post("/mp4", response_model=EvaluacionComparativaResponse)
async def ejecutar_evaluacion_mp4(
    request: Request,
    video: UploadFile = File(...),
    vertices: str = Form(...),
    tiempo_permanencia_seg: float = Form(default=15.0),
    sensibilidad_trayectoria: str = Form(default="media"),
    positivos_reales: int = Form(default=0, ge=0, le=10000),
    negativos_reales: int = Form(default=0, ge=0, le=10000),
    authorization: Optional[str] = Header(default=None),
    gestor: GestorSesionUnica = Depends(get_gestor_sesion),
    servicio_alertas: ServicioAlertas = Depends(_get_servicio_alertas),
) -> EvaluacionComparativaResponse:
    """Recibe un video .mp4 y un cerco de 4-6 vértices, ejecuta la comparativa dual y guarda en BD."""
    _, usuario_id = _resolver_usuario_autenticado(authorization, gestor, servicio_alertas)
    lista_vertices = _parsear_vertices_form(vertices)

    try:
        umbrales = UmbralesMerodeo(
            tiempo_permanencia_seg=tiempo_permanencia_seg,
            sensibilidad_trayectoria=sensibilidad_trayectoria,  # type: ignore[arg-type]
        )
    except (ValueError, TypeError) as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)) from err

    contenido = await video.read()
    await video.close()
    evaluador = _obtener_evaluador(request)

    try:
        resultado = await ejecutar_inferencia_cpu(
            evaluador.ejecutar_comparativa_dual,
            nombre_archivo=video.filename or "",
            contenido_mp4=contenido,
            vertices=lista_vertices,
            usuario_id=usuario_id,
            umbrales=umbrales,
            positivos_reales=positivos_reales,
            negativos_reales=negativos_reales,
        )
    except (VideoInvalidoError, CercoInvalidoError, ValueError) as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)) from err
    except PyMongoError as err:
        logger.error("Error de MongoDB al guardar evaluación comparativa: %s", err)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No se pudo guardar el resultado de la evaluación en MongoDB local.",
        ) from err

    return EvaluacionComparativaResponse(**resultado)


@router.get("", response_model=ListadoEvaluacionesResponse)
def listar_evaluaciones(
    request: Request,
    limite: int = Query(default=50, ge=1, le=200),
    authorization: Optional[str] = Header(default=None),
    gestor: GestorSesionUnica = Depends(get_gestor_sesion),
    servicio_alertas: ServicioAlertas = Depends(_get_servicio_alertas),
) -> ListadoEvaluacionesResponse:
    """Retorna las evaluaciones comparativas registradas por el usuario autenticado."""
    _, usuario_id = _resolver_usuario_autenticado(authorization, gestor, servicio_alertas)
    evaluador = _obtener_evaluador(request)
    try:
        items = evaluador.listar_evaluaciones_usuario(usuario_id=usuario_id, limite=limite)
    except PyMongoError as err:
        logger.error("Error de MongoDB al listar evaluaciones: %s", err)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No se pudieron consultar las evaluaciones en este momento.",
        ) from err

    return ListadoEvaluacionesResponse(
        total=len(items),
        evaluaciones=[EvaluacionComparativaResponse(**item) for item in items],
    )
