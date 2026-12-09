"""Pruebas unitarias e integrales para la Historia de Usuario 9 (US-09 / RF-15 / CP-07).

Verifica sobre CPU y memoria RAM conforme a Requisitos_Sistema_VI V 1.2 y Figuras 11-13:
1. Validación estricta de formato .mp4 (RNF-06): rechaza otras extensiones y archivos corruptos.
2. Bloqueo de cercos fuera del rango [4..6] vértices (RNF-04 / RNF-05).
3. Caso de Prueba CP-07 extremo a extremo:
   - `POST /api/evaluacion/mp4` ejecuta comparativa dual (Con Cerco vs. Escena Completa),
     reporta las 8 métricas computacionales sobre CPU/RAM (`gpu_pct == 0.0`), incluye
     estructura `ground_truth` para exportación `.json` y persiste en `evaluaciones`
     vinculado a `usuario_id` sin almacenar el archivo `.mp4` (RNF-07).
   - Aislamiento multiusuario en `GET /api/evaluacion` y rechazo `401` sin sesión.
4. Verificación estructural de Pantalla 6 (Figuras 11, 12 y 13) y ruta `/evaluacion`.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from typing import Any, List, Optional, Sequence, Tuple
import uuid

from bson import ObjectId
from fastapi.testclient import TestClient
import jwt
import numpy as np
import pytest

from backend.app.application.evaluador_mp4 import VideoInvalidoError, validar_archivo_mp4
from backend.app.application.gestor_sesion import GestorSesionUnica
from backend.app.application.servicio_alertas import ServicioAlertas
from backend.app.core.config import Settings
from backend.app.domain.metricas import calcular_metricas_efectividad
from backend.app.domain.ports import CajaDeteccionCruda
from backend.app.main import create_app
from backend.app.vision.yolo_detector import DetectorYOLOCPU

_TEST_JWT_SECRET = "9f4b2c8e1a7d6f035b9e2c4a8d1f7036e5b9c2a4d8f1036e9b2c5a8d1f407362"
_VERTICES_4 = [
    {"x": 0.20, "y": 0.20},
    {"x": 0.80, "y": 0.20},
    {"x": 0.80, "y": 0.80},
    {"x": 0.20, "y": 0.80},
]
_FAKE_MP4_BYTES = b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2mp41" + (b"\x00" * 64)


class _FakeRepoEvaluaciones:
    """Repositorio en memoria que simula `usuarios` y `evaluaciones` con ObjectId."""

    def __init__(self, token_op1: str, token_op2: str) -> None:
        self.uid_op1 = ObjectId()
        self.uid_op2 = ObjectId()
        self.users: dict[str, dict[str, Any]] = {
            "vi": {
                "_id": self.uid_op1,
                "usuario": "vi",
                "correo": "op1@espe.edu.ec",
                "token_sesion_unica": token_op1,
            },
            "operador2": {
                "_id": self.uid_op2,
                "usuario": "operador2",
                "correo": "op2@espe.edu.ec",
                "token_sesion_unica": token_op2,
            },
        }
        self.evaluaciones: list[dict[str, Any]] = []

    def ping(self) -> bool:
        return True

    def esperar_conexion(self, max_retries: int = 1, delay_seconds: float = 0.0) -> bool:
        return True

    def close(self) -> None:
        pass

    def inicializarCuentaUnica(self) -> None:
        pass

    def asegurarIndicesUsuarios(self) -> None:
        pass

    def validarCredencialesUnicas(self, usuario: str) -> Optional[dict[str, Any]]:
        u = self.users.get(usuario)
        return dict(u) if u else None

    def guardarEvaluacionAutomatica(
        self,
        evaluacion: dict[str, Any],
        *,
        usuario_id: Optional[ObjectId] = None,
    ) -> ObjectId:
        doc = dict(evaluacion)
        doc["_id"] = ObjectId()
        if usuario_id is not None:
            doc["usuario_id"] = usuario_id
        doc.setdefault("fecha_evaluacion", datetime.now(timezone.utc))
        self.evaluaciones.append(doc)
        return doc["_id"]

    def consultarEvaluaciones(
        self,
        *,
        usuario_id: Optional[ObjectId] = None,
    ) -> list[dict[str, Any]]:
        res = [
            dict(d)
            for d in self.evaluaciones
            if usuario_id is None or d.get("usuario_id") == usuario_id
        ]
        res.sort(key=lambda item: item["fecha_evaluacion"], reverse=True)
        return res


def _crear_token(username: str) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": username,
            "usuario": username,
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(hours=2)).timestamp()),
            "jti": str(uuid.uuid4()),
        },
        _TEST_JWT_SECRET,
        algorithm="HS256",
    )


def _fake_reader_frames(_contenido: bytes, max_cuadros: int) -> Tuple[List[Any], float]:
    """Genera 8 fotogramas BGR sintéticos en RAM (fps=1.0 -> 7s totales)."""
    cantidad = min(8, max_cuadros)
    return [np.full((240, 320, 3), 210, dtype=np.uint8) for _ in range(cantidad)], 1.0


def _crear_cliente(fake_repo: _FakeRepoEvaluaciones) -> TestClient:
    def _predictor(subimg: Any, **_kw: Any) -> Sequence[CajaDeteccionCruda]:
        h, w = subimg.shape[0], subimg.shape[1]
        cx, cy = w * 0.5, h * 0.55
        return [
            CajaDeteccionCruda(
                x1=cx - 18.0,
                y1=cy - 36.0,
                x2=cx + 18.0,
                y2=cy + 36.0,
                confianza=0.90,
                clase_id=0,
            )
        ]

    settings = Settings(
        mongo_uri="mongodb://localhost:27017",
        mongo_db_name="vi_test_db",
        jwt_secret=_TEST_JWT_SECRET,
        jwt_algorithm="HS256",
        jwt_expiration_minutes=120,
        default_username="vi",
        default_email="op1@espe.edu.ec",
        default_password="OperadorVI2026*",
        bcrypt_rounds=4,
        smtp_host="",
        smtp_port=587,
        smtp_user="",
        smtp_password="",
        smtp_from="no-reply@espe.edu.ec",
        app_port=8000,
        log_level="INFO",
    )
    gestor = GestorSesionUnica(repositorio=fake_repo, settings=settings)  # type: ignore[arg-type]
    app = create_app(settings=settings, repositorio=fake_repo, gestor=gestor)  # type: ignore[arg-type]
    app.state.detector_yolo = DetectorYOLOCPU(predictor_fn=_predictor)
    app.state.servicio_alertas = ServicioAlertas(repositorio=fake_repo)  # type: ignore[arg-type]
    app.state.mp4_frame_reader = _fake_reader_frames
    return TestClient(app)


# ===========================================================================
# 1. Validación estricta .MP4 (RNF-06)
# ===========================================================================


@pytest.mark.parametrize("nombre", ["video.avi", "clip.mov", "camara.mkv", "foto.jpg", "sin_ext"])
def test_us09_rechaza_extensiones_distintas_a_mp4(nombre: str) -> None:
    """RNF-06: solo se admiten archivos con extensión .mp4."""
    with pytest.raises(VideoInvalidoError):
        validar_archivo_mp4(nombre, _FAKE_MP4_BYTES)


def test_us09_rechaza_mp4_vacio_o_sin_cabecera_ftyp() -> None:
    """RNF-06: rechaza archivos .mp4 vacíos o cuyo contenido no sea contenedor ISO BMFF."""
    with pytest.raises(VideoInvalidoError):
        validar_archivo_mp4("prueba.mp4", b"")
    with pytest.raises(VideoInvalidoError):
        validar_archivo_mp4("prueba.mp4", b"NOT_A_VALID_MP4_CONTAINER_HEADER")


# ===========================================================================
# 2. Caso de Prueba CP-07 Extremo a Extremo (RF-15 / RNF-01 / RNF-05..07)
# ===========================================================================


def test_us09_cp07_comparativa_dual_mp4_persistencia_y_aislamiento() -> None:
    """Valida CP-07: .mp4 + cerco 4-6 vértices -> 8 métricas duales + BD por usuario sin video."""
    token1 = _crear_token("vi")
    token2 = _crear_token("operador2")
    fake_repo = _FakeRepoEvaluaciones(token_op1=token1, token_op2=token2)
    client = _crear_cliente(fake_repo)

    # 1. Sin autenticación -> 401
    res_no_auth = client.post(
        "/api/evaluacion/mp4",
        files={"video": ("campus.mp4", _FAKE_MP4_BYTES, "video/mp4")},
        data={"vertices": json.dumps(_VERTICES_4)},
    )
    assert res_no_auth.status_code == 401

    # 2. Extensión distinta a .mp4 -> 400 (RNF-06)
    res_avi = client.post(
        "/api/evaluacion/mp4",
        headers={"Authorization": f"Bearer {token1}"},
        files={"video": ("campus.avi", _FAKE_MP4_BYTES, "video/x-msvideo")},
        data={"vertices": json.dumps(_VERTICES_4)},
    )
    assert res_avi.status_code == 400
    assert ".mp4" in res_avi.json()["detail"].lower()

    # 3. Cerco con menos de 4 vértices -> 400 (RNF-05)
    res_3v = client.post(
        "/api/evaluacion/mp4",
        headers={"Authorization": f"Bearer {token1}"},
        files={"video": ("campus.mp4", _FAKE_MP4_BYTES, "video/mp4")},
        data={"vertices": json.dumps(_VERTICES_4[:3])},
    )
    assert res_3v.status_code == 400

    # 4. Ejecución válida CP-07 con 4 vértices y umbral 5s -> genera alerta en 8 cuadros (7s)
    res_ok = client.post(
        "/api/evaluacion/mp4",
        headers={"Authorization": f"Bearer {token1}"},
        files={"video": ("secuencia_campus_espe_01.mp4", _FAKE_MP4_BYTES, "video/mp4")},
        data={
            "vertices": json.dumps(_VERTICES_4),
            "tiempo_permanencia_seg": "5",
            "sensibilidad_trayectoria": "media",
        },
    )
    assert res_ok.status_code == 200
    body = res_ok.json()
    assert body["nombre_video"] == "secuencia_campus_espe_01.mp4"
    assert body["porcentaje_area_cerco"] == 36.0
    assert body["fps_con_cerco"] > 0.0
    assert body["fps_escena_completa"] > 0.0
    assert body["inferencia_ms_con_cerco"] >= 0.0
    assert body["inferencia_ms_escena_completa"] >= 0.0
    assert body["ram_mb_con_cerco"] > 0.0
    assert body["ram_mb_escena_completa"] > 0.0
    assert body["gpu_pct_con_cerco"] == 0.0
    assert body["gpu_pct_escena_completa"] == 0.0
    assert body["ancho_banda_kbs_con_cerco"] > 0.0
    assert body["ancho_banda_kbs_escena_completa"] > 0.0
    assert body["detecciones_con_cerco"] >= 1
    assert body["alertas_con_cerco"] >= 1
    assert body["cuadros_procesados"] == 8
    assert body["ground_truth"]["formato_exportacion"] == "json"
    assert body["preview_anotado_jpg"].startswith("data:image/jpeg;base64,")

    # 5. Persistencia en MongoDB vinculada a usuario_id y SIN guardar bytes de video (RNF-07)
    assert len(fake_repo.evaluaciones) == 1
    doc_bd = fake_repo.evaluaciones[0]
    assert doc_bd["usuario_id"] == fake_repo.uid_op1
    assert doc_bd["nombre_video"] == "secuencia_campus_espe_01.mp4"
    assert "video" not in doc_bd and "contenido_mp4" not in doc_bd

    # 6. Aislamiento multiusuario en GET /api/evaluacion
    list_u1 = client.get("/api/evaluacion", headers={"Authorization": f"Bearer {token1}"})
    assert list_u1.status_code == 200
    assert list_u1.json()["total"] == 1

    list_u2 = client.get("/api/evaluacion", headers={"Authorization": f"Bearer {token2}"})
    assert list_u2.status_code == 200
    assert list_u2.json()["total"] == 0


# ===========================================================================
# 3. Verificación de Vista /evaluacion y Contrato Frontend (Figuras 11-13)
# ===========================================================================


def test_us09_vista_evaluacion_y_wireframes_figuras_11_a_13() -> None:
    """Verifica ruta GET /evaluacion, CSP media-src blob y elementos de Figuras 11-13."""
    token1 = _crear_token("vi")
    token2 = _crear_token("operador2")
    client = _crear_cliente(_FakeRepoEvaluaciones(token_op1=token1, token_op2=token2))

    res_page = client.get("/evaluacion")
    assert res_page.status_code == 200
    assert "media-src 'self' blob:" in res_page.headers["content-security-policy"]

    raiz = Path(__file__).resolve().parent.parent.parent
    html = (raiz / "frontend" / "evaluacion.html").read_text(encoding="utf-8")
    js = (raiz / "frontend" / "js" / "evaluacion.js").read_text(encoding="utf-8")
    mon_html = (raiz / "frontend" / "monitoreo.html").read_text(encoding="utf-8")

    # Figuras 11-13: Controles y tabla de 8 métricas
    assert "ESCENA DE EVALUACIÓN Y CERCO" in html
    assert "COMPARATIVA DE RENDIMIENTO COMPUTACIONAL" in html
    assert "Seleccionar Video .MP4" in html
    assert "Cambiar Video .MP4" in js
    assert "Limpiar Cerco" in html
    assert "Ejecutar Comparativa Dual" in html
    assert "Descargar JSON" in html
    for metrica in (
        "Velocidad (FPS)",
        "Inferencia (ms)",
        "Área Procesada (%)",
        "Uso de CPU (%)",
        "Consumo de RAM (MB)",
        "Uso de GPU (%)",
        "Ancho de Banda (KB/s)",
        "Peatones / Alertas",
        "Precisión",
        "Sensibilidad (Recall)",
        "Puntaje F1",
        "Exactitud (Accuracy)",
    ):
        assert metrica in html

    assert 'id="gt-positivos"' in html
    assert 'id="gt-negativos"' in html
    assert '"/api/evaluacion/mp4"' in js
    assert 'id="tab-evaluacion"' in mon_html


def test_us09_ground_truth_y_cuatro_metricas_efectividad() -> None:
    """Verifica el cálculo determinístico y persistencia de las 4 métricas de efectividad (RF-11/RF-15)."""
    # Caso 1: Cálculo directo sobre matriz de confusión (2 positivos reales, 3 negativos reales, 1 alerta)
    ef = calcular_metricas_efectividad(positivos_reales=2, negativos_reales=3, alertas_detectadas=1)
    assert (ef.tp, ef.fp, ef.fn, ef.tn) == (1, 0, 1, 3)
    assert ef.precision == 1.0
    assert ef.sensibilidad == 0.5
    assert ef.f1_score == round(2 * 1.0 * 0.5 / 1.5, 4)
    assert ef.exactitud == 0.8

    # Caso 2: Validación defensiva ante conteos negativos
    with pytest.raises(ValueError):
        calcular_metricas_efectividad(positivos_reales=-1, negativos_reales=2, alertas_detectadas=1)

    # Caso 3: Flujo completo POST /api/evaluacion/mp4 con Ground Truth y persistencia en Tabla 10
    token1 = _crear_token("vi")
    token2 = _crear_token("operador2")
    fake_repo = _FakeRepoEvaluaciones(token_op1=token1, token_op2=token2)
    client = _crear_cliente(fake_repo)

    res = client.post(
        "/api/evaluacion/mp4",
        headers={"Authorization": f"Bearer {token1}"},
        files={"video": ("dataset_iitb_01.mp4", _FAKE_MP4_BYTES, "video/mp4")},
        data={
            "vertices": json.dumps(_VERTICES_4),
            "tiempo_permanencia_seg": "5.0",
            "sensibilidad_trayectoria": "media",
            "positivos_reales": "1",
            "negativos_reales": "4",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["precision_con_cerco"] == 1.0
    assert body["sensibilidad_con_cerco"] == 1.0
    assert body["f1_score_con_cerco"] == 1.0
    assert body["exactitud_con_cerco"] == 1.0
    assert body["ground_truth_dataset"]["positivos_reales"] == 1
    assert body["ground_truth_dataset"]["negativos_reales"] == 4
    assert body["ground_truth_dataset"]["con_cerco"] == {"tp": 1, "fp": 0, "fn": 0, "tn": 4}

    doc_bd = fake_repo.evaluaciones[0]
    for campo in (
        "ground_truth_dataset",
        "precision_con_cerco",
        "precision_escena_completa",
        "sensibilidad_con_cerco",
        "sensibilidad_escena_completa",
        "f1_score_con_cerco",
        "f1_score_escena_completa",
        "exactitud_con_cerco",
        "exactitud_escena_completa",
    ):
        assert campo in doc_bd
