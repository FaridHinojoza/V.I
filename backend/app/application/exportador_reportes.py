"""Servicio de exportación de reportes históricos en .JSON y .CSV (US-10 / RF-16 / CP-08).

Consulta exclusivamente los registros pertenecientes al usuario autenticado (`usuario_id`)
en las colecciones `alertas` y `evaluaciones` de MongoDB local, sin almacenar archivos
intermedios en disco ni crear colecciones adicionales.
"""

from __future__ import annotations

import csv
from datetime import datetime, timedelta, timezone
import io
import json
from typing import Any, Optional, Tuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from bson import ObjectId

from backend.app.application.evaluador_mp4 import serializar_evaluacion_documento
from backend.app.application.servicio_alertas import serializar_alerta_documento
from backend.app.infrastructure.repositorio_mongodb import RepositorioMongoDB

try:
    _ZONA_LOCAL = ZoneInfo("America/Guayaquil")
except ZoneInfoNotFoundError:
    _ZONA_LOCAL = timezone(timedelta(hours=-5))

_CAMPOS_CSV_ALERTAS = (
    "id",
    "fecha",
    "hora",
    "track_id",
    "motivo_alerta",
    "tiempo_estancia_seg",
    "nombre_archivo",
    "fecha_evento",
)


class ExportadorReportes:
    """Construye exportaciones estructuradas .json y .csv aisladas por usuario propietario."""

    def __init__(self, repositorio: RepositorioMongoDB) -> None:
        self._repositorio = repositorio

    def construir_paquete_datos(
        self,
        *,
        usuario: str,
        usuario_id: ObjectId,
        filtro_motivo: Optional[str] = None,
        incluir_evaluaciones: bool = True,
    ) -> dict[str, Any]:
        """Consulta y serializa las alertas filtradas y evaluaciones del usuario autenticado."""
        motivo_limpio = filtro_motivo.strip() if isinstance(filtro_motivo, str) else None
        if motivo_limpio == "":
            motivo_limpio = None

        docs_alertas = self._repositorio.consultarAlertas(
            filtro_motivo=motivo_limpio,
            usuario_id=usuario_id,
        )
        alertas = [
            serializar_alerta_documento(doc, incluir_captura=False)
            for doc in docs_alertas
        ]

        evaluaciones = []
        if incluir_evaluaciones:
            docs_eval = self._repositorio.consultarEvaluaciones(usuario_id=usuario_id)
            evaluaciones = [serializar_evaluacion_documento(doc) for doc in docs_eval]

        ahora_local = datetime.now(timezone.utc).astimezone(_ZONA_LOCAL)
        return {
            "sistema": "V.I — Sistema de Vigilancia Inteligente",
            "usuario": usuario,
            "fecha_exportacion": ahora_local.strftime("%d/%m/%Y %H:%M:%S"),
            "filtro_motivo": motivo_limpio or "Todos los eventos",
            "resumen": {
                "total_alertas": len(alertas),
                "total_evaluaciones": len(evaluaciones),
            },
            "alertas": alertas,
            "evaluaciones": evaluaciones,
        }

    def exportar(
        self,
        *,
        usuario: str,
        usuario_id: ObjectId,
        formato: str = "json",
        filtro_motivo: Optional[str] = None,
        incluir_evaluaciones: bool = True,
    ) -> Tuple[bytes, str, str]:
        """Genera el archivo descargable en formato `.json` o `.csv` (RF-16 / CP-08).

        Returns:
            Tupla `(contenido_bytes, media_type, nombre_archivo)`.
        """
        fmt = (formato or "json").strip().lower()
        if fmt not in ("json", "csv"):
            raise ValueError("El formato de exportación debe ser 'json' o 'csv'.")

        paquete = self.construir_paquete_datos(
            usuario=usuario,
            usuario_id=usuario_id,
            filtro_motivo=filtro_motivo,
            incluir_evaluaciones=incluir_evaluaciones,
        )
        fecha_slug = datetime.now(timezone.utc).astimezone(_ZONA_LOCAL).strftime("%d-%m-%Y")
        usuario_slug = "".join(ch for ch in usuario if ch.isalnum() or ch in ("_", "-")) or "usuario"

        if fmt == "json":
            cuerpo = json.dumps(paquete, ensure_ascii=False, indent=2).encode("utf-8")
            return (
                cuerpo,
                "application/json; charset=utf-8",
                f"reporte_vi_{usuario_slug}_{fecha_slug}.json",
            )

        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=list(_CAMPOS_CSV_ALERTAS), extrasaction="ignore")
        writer.writeheader()
        for alerta in paquete["alertas"]:
            writer.writerow(alerta)
        # Prefijo BOM UTF-8 para apertura directa con acentos en Excel sobre Windows
        cuerpo_csv = ("\ufeff" + buffer.getvalue()).encode("utf-8")
        return (
            cuerpo_csv,
            "text/csv; charset=utf-8",
            f"reporte_vi_{usuario_slug}_{fecha_slug}.csv",
        )
