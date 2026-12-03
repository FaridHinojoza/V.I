"""Rutas REST autenticadas para exportación de reportes .JSON y .CSV (US-10 / RF-16 / CP-08)."""

from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from pymongo.errors import PyMongoError

from backend.app.api.routes_alertas import _get_servicio_alertas, _resolver_usuario_autenticado
from backend.app.api.routes_auth import get_gestor_sesion
from backend.app.application.exportador_reportes import ExportadorReportes
from backend.app.application.gestor_sesion import GestorSesionUnica
from backend.app.application.servicio_alertas import ServicioAlertas
from backend.app.infrastructure.repositorio_mongodb import RepositorioMongoDB

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/reportes", tags=["Historial y Reportes"])


def _get_exportador(request: Request) -> ExportadorReportes:
    """Resuelve `ExportadorReportes` desde app.state o lo construye sobre el repositorio activo."""
    exportador: Optional[ExportadorReportes] = getattr(
        request.app.state, "exportador_reportes", None
    )
    if exportador is not None:
        return exportador

    repo: Optional[RepositorioMongoDB] = getattr(request.app.state, "repositorio", None)
    if repo is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Repositorio de base de datos no inicializado.",
        )
    exportador = ExportadorReportes(repositorio=repo)
    request.app.state.exportador_reportes = exportador
    return exportador


@router.get("/exportar")
def exportar_reportes(
    formato: str = Query(default="json", max_length=10),
    motivo: Optional[str] = Query(default=None, max_length=120),
    incluir_evaluaciones: bool = Query(default=True),
    authorization: Optional[str] = Header(default=None),
    gestor: GestorSesionUnica = Depends(get_gestor_sesion),
    servicio_alertas: ServicioAlertas = Depends(_get_servicio_alertas),
    exportador: ExportadorReportes = Depends(_get_exportador),
) -> Response:
    """Descarga en formato .json o .csv el historial filtrado y evaluaciones del usuario."""
    username, usuario_id = _resolver_usuario_autenticado(authorization, gestor, servicio_alertas)
    try:
        contenido, media_type, nombre_archivo = exportador.exportar(
            usuario=username,
            usuario_id=usuario_id,
            formato=formato,
            filtro_motivo=motivo,
            incluir_evaluaciones=incluir_evaluaciones,
        )
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)) from err
    except PyMongoError as err:
        logger.error("Error de MongoDB al exportar reportes: %s", err)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No se pudo generar el reporte en este momento.",
        ) from err

    return Response(
        content=contenido,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{nombre_archivo}"',
            "Cache-Control": "no-store",
        },
    )
