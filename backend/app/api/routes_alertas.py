"""Rutas REST autenticadas para consulta de alertas y capturas .jpg (US-08 / RF-13 / RF-14)."""

from __future__ import annotations

import logging
from typing import Optional

from bson import ObjectId
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from pymongo.errors import PyMongoError

from backend.app.api.routes_auth import _extract_bearer_token, get_gestor_sesion
from backend.app.api.schemas import AlertaDetalleResponse, ListadoAlertasResponse
from backend.app.application.gestor_sesion import GestorSesionUnica
from backend.app.application.servicio_alertas import ServicioAlertas
from backend.app.infrastructure.repositorio_mongodb import RepositorioMongoDB

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/alertas", tags=["Alertas y Capturas"])


# --- Dependencias internas: resolución del servicio y validación de propietario autenticado ---
def _get_servicio_alertas(request: Request) -> ServicioAlertas:
    """Resuelve `ServicioAlertas` desde app.state o lo construye sobre el repositorio activo."""
    servicio: Optional[ServicioAlertas] = getattr(request.app.state, "servicio_alertas", None)
    if servicio is not None:
        return servicio

    repo: Optional[RepositorioMongoDB] = getattr(request.app.state, "repositorio", None)
    if repo is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Servicio de alertas no inicializado en el servidor.",
        )
    servicio = ServicioAlertas(repositorio=repo)
    request.app.state.servicio_alertas = servicio
    return servicio


def _resolver_usuario_autenticado(
    authorization: Optional[str],
    gestor: GestorSesionUnica,
    servicio: ServicioAlertas,
) -> tuple[str, ObjectId]:
    """Valida el JWT de sesión única y obtiene el ObjectId del propietario en MongoDB."""
    token = _extract_bearer_token(authorization)
    username = gestor.verificarSesionUnicaActiva(token)
    if not username:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sesión inválida, expirada o cerrada.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    usuario_id = servicio.resolver_usuario_id(username)
    if usuario_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Cuenta de usuario no encontrada o sin identificador válido.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return username, usuario_id


# --- Endpoints REST: listado filtrado y detalle individual con captura .jpg ---
@router.get("", response_model=ListadoAlertasResponse)
def listar_alertas(
    motivo: Optional[str] = Query(default=None, max_length=120),
    limite: int = Query(default=50, ge=1, le=200),
    authorization: Optional[str] = Header(default=None),
    gestor: GestorSesionUnica = Depends(get_gestor_sesion),
    servicio: ServicioAlertas = Depends(_get_servicio_alertas),
) -> ListadoAlertasResponse:
    """Retorna las alertas con evidencia .jpg pertenecientes al usuario autenticado."""
    _, usuario_id = _resolver_usuario_autenticado(authorization, gestor, servicio)
    try:
        items = servicio.listar_alertas_usuario(
            usuario_id=usuario_id,
            filtro_motivo=motivo,
            limite=limite,
        )
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)) from err
    except PyMongoError as err:
        logger.error("Error de MongoDB al listar alertas: %s", err)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No se pudo consultar el historial de alertas en este momento.",
        ) from err

    return ListadoAlertasResponse(
        total=len(items),
        alertas=[AlertaDetalleResponse(**item) for item in items],
    )


@router.get("/{alerta_id}", response_model=AlertaDetalleResponse)
def obtener_alerta_detalle(
    alerta_id: str,
    authorization: Optional[str] = Header(default=None),
    gestor: GestorSesionUnica = Depends(get_gestor_sesion),
    servicio: ServicioAlertas = Depends(_get_servicio_alertas),
) -> AlertaDetalleResponse:
    """Consulta una alerta específica y su captura .jpg para el Visor Modal (RF-14 / CP-06)."""
    _, usuario_id = _resolver_usuario_autenticado(authorization, gestor, servicio)
    try:
        detalle = servicio.obtener_alerta_usuario(alerta_id=alerta_id, usuario_id=usuario_id)
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)) from err
    except PyMongoError as err:
        logger.error("Error de MongoDB al consultar alerta %s: %s", alerta_id, err)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No se pudo consultar el detalle de la alerta en este momento.",
        ) from err

    if detalle is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Alerta no encontrada para el usuario autenticado.",
        )
    return AlertaDetalleResponse(**detalle)
