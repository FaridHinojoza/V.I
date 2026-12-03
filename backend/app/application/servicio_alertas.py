"""Servicio de aplicación para persistencia y consulta de alertas con captura .jpg (US-08).

Cumple RF-13, RF-14, RNF-07 y CP-06:
- Al confirmarse una alerta roja, genera la captura .jpg anotada en CPU y la persiste
  automáticamente en la colección `alertas` de MongoDB local vinculada a `usuario_id`.
- Expone consultas autenticadas y aisladas por usuario propietario para poblar el panel
  de Monitoreo en Vivo y el Visor Ampliado de Captura Fotográfica (Figura 10).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
from typing import Any, List, Optional, Sequence
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from bson import ObjectId

from backend.app.domain.cerco_virtual import CercoVirtualEnMemoria
from backend.app.domain.ports import DeteccionPeaton
from backend.app.domain.reglas_merodeo import EstadoPeatonMerodeo
from backend.app.infrastructure.repositorio_mongodb import RepositorioMongoDB
from backend.app.vision.captura_alerta import generar_captura_alerta_jpg

logger = logging.getLogger(__name__)

# --- Zona horaria local y utilidades de serialización/nombrado de evidencias .jpg ---
try:
    _ZONA_LOCAL_SISTEMA = ZoneInfo("America/Guayaquil")
except ZoneInfoNotFoundError:
    _ZONA_LOCAL_SISTEMA = timezone(timedelta(hours=-5))


def _a_hora_local(fecha_evento: datetime) -> datetime:
    """Convierte una marca temporal UTC o naive a la zona horaria local del sistema."""
    dt_utc = (
        fecha_evento
        if fecha_evento.tzinfo is not None
        else fecha_evento.replace(tzinfo=timezone.utc)
    )
    return dt_utc.astimezone(_ZONA_LOCAL_SISTEMA)


def construir_nombre_archivo_alerta(track_id: int, fecha_evento: datetime) -> str:
    """Construye el nombre de archivo oficial: `alerta_idXX_DD-MM-YYYY.jpg`."""
    dt_local = _a_hora_local(fecha_evento)
    return f"alerta_id{int(track_id):02d}_{dt_local.strftime('%d-%m-%Y')}.jpg"


def serializar_alerta_documento(
    doc: dict[str, Any],
    *,
    incluir_captura: bool = True,
) -> dict[str, Any]:
    """Convierte un documento MongoDB de `alertas` al contrato JSON oficial de API/WS."""
    fecha_raw = doc.get("fecha_evento")
    if isinstance(fecha_raw, datetime):
        fecha_utc = (
            fecha_raw if fecha_raw.tzinfo is not None else fecha_raw.replace(tzinfo=timezone.utc)
        )
    else:
        fecha_utc = datetime.now(timezone.utc)

    fecha_local = _a_hora_local(fecha_utc)
    track_id = int(doc.get("track_id", 0))
    tiempo_seg = round(float(doc.get("tiempo_estancia_seg", 0.0)), 2)
    motivo = str(doc.get("motivo_alerta") or "Exceso de tiempo de permanencia")
    alerta_id = str(doc.get("_id", ""))
    usuario_id_val = doc.get("usuario_id")

    resultado: dict[str, Any] = {
        "id": alerta_id,
        "usuario_id": str(usuario_id_val) if usuario_id_val is not None else None,
        "track_id": track_id,
        "motivo_alerta": motivo,
        "tiempo_estancia_seg": tiempo_seg,
        "fecha_evento": fecha_utc.isoformat(),
        "fecha": fecha_local.strftime("%d/%m/%Y"),
        "hora": fecha_local.strftime("%H:%M:%S"),
        "nombre_archivo": construir_nombre_archivo_alerta(track_id, fecha_utc),
    }
    if incluir_captura:
        resultado["captura_jpg"] = str(doc.get("captura_jpg") or "")
    return resultado


# --- Servicio de aplicación para persistir y consultar alertas vinculadas a usuario_id ---
class ServicioAlertas:
    """Orquesta generación de evidencias .jpg, persistencia en MongoDB y consultas seguras."""

    def __init__(self, repositorio: RepositorioMongoDB) -> None:
        """Inicializa el servicio apoyado en el repositorio único de MongoDB local."""
        self._repositorio = repositorio

    def resolver_usuario_id(self, username: str) -> Optional[ObjectId]:
        """Obtiene el ObjectId del usuario autenticado desde la colección `usuarios`."""
        doc = self._repositorio.validarCredencialesUnicas(username)
        if not doc:
            return None
        raw_id = doc.get("_id")
        if isinstance(raw_id, ObjectId):
            return raw_id
        if isinstance(raw_id, str) and ObjectId.is_valid(raw_id):
            return ObjectId(raw_id)
        return None

    # Generación de captura anotada y guardado automático en MongoDB al confirmarse merodeo
    def registrar_alertas_confirmadas(
        self,
        *,
        usuario_id: Optional[ObjectId],
        imagen: Any,
        cerco: CercoVirtualEnMemoria,
        detecciones: Sequence[DeteccionPeaton],
        nuevas_alertas: Sequence[EstadoPeatonMerodeo],
        fecha_evento: Optional[datetime] = None,
    ) -> List[dict[str, Any]]:
        """Captura .jpg anotado y persiste cada nueva alerta confirmada en `alertas` (RF-13)."""
        if not nuevas_alertas:
            return []

        mapa_detecciones = {
            int(det.track_id): det for det in detecciones if det.track_id is not None
        }
        ahora = fecha_evento or datetime.now(timezone.utc)
        guardadas: List[dict[str, Any]] = []

        for alerta in nuevas_alertas:
            det = mapa_detecciones.get(int(alerta.track_id))
            captura_jpg = generar_captura_alerta_jpg(
                imagen=imagen,
                cerco=cerco,
                deteccion=det,
                track_id=int(alerta.track_id),
                tiempo_estancia_seg=float(alerta.tiempo_estancia_seg),
            )
            documento = {
                "track_id": int(alerta.track_id),
                "motivo_alerta": alerta.motivo_alerta or "Exceso de tiempo de permanencia",
                "tiempo_estancia_seg": round(float(alerta.tiempo_estancia_seg), 2),
                "captura_jpg": captura_jpg,
                "fecha_evento": ahora,
            }
            inserted_id = self._repositorio.guardarAlertaAutomatica(
                documento,
                usuario_id=usuario_id,
            )
            documento_completo = dict(documento)
            documento_completo["_id"] = inserted_id
            if usuario_id is not None:
                documento_completo["usuario_id"] = usuario_id
            guardadas.append(serializar_alerta_documento(documento_completo, incluir_captura=True))
            logger.info(
                "Alerta guardada en MongoDB: id=%s track_id=%d motivo=%s estancia=%.2fs",
                inserted_id,
                alerta.track_id,
                documento["motivo_alerta"],
                documento["tiempo_estancia_seg"],
            )

        return guardadas

    # Consultas de historial y detalle individual aisladas por usuario propietario
    def listar_alertas_usuario(
        self,
        usuario_id: ObjectId,
        *,
        filtro_motivo: Optional[str] = None,
        limite: int = 50,
    ) -> List[dict[str, Any]]:
        """Consulta las alertas pertenecientes exclusivamente al usuario autenticado."""
        docs = self._repositorio.consultarAlertas(
            filtro_motivo=filtro_motivo,
            usuario_id=usuario_id,
        )
        tope = max(1, min(200, int(limite)))
        return [
            serializar_alerta_documento(doc, incluir_captura=True)
            for doc in docs[:tope]
        ]

    def obtener_alerta_usuario(
        self,
        alerta_id: str,
        usuario_id: ObjectId,
    ) -> Optional[dict[str, Any]]:
        """Obtiene el detalle completo y captura .jpg de una alerta propiedad del usuario."""
        doc = self._repositorio.obtenerAlertaPorId(alerta_id, usuario_id=usuario_id)
        if doc is None:
            return None
        return serializar_alerta_documento(doc, incluir_captura=True)
