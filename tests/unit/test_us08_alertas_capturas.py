"""Pruebas unitarias e integrales para la Historia de Usuario 8 (US-08 / RF-13 / RF-14 / CP-06).

Verifica sobre CPU y memoria RAM conforme a Requisitos_Sistema_VI V 1.2 y Figuras 9-10:
1. Generación de fotografía `.jpg` anotada en CPU (`captura_alerta.py`, RF-13 / RNF-01).
2. Guardado automático en la colección `alertas` vinculada a `usuario_id` (RF-13 / RNF-07).
3. Flujo extremo a extremo CP-06:
   - Confirmación de alerta roja en `/ws/monitoreo` -> captura `.jpg` automática + guardado en BD
     + evento WebSocket `alerta_generada` sin duplicación.
   - Consulta autenticada en `GET /api/alertas` y `GET /api/alertas/{id}` (RF-14) con
     aislamiento estricto multiusuario por `usuario_id` y rechazo `401`/`404`.
4. Verificación estructural de Frontend (Figuras 9 y 10 en HTML, CSS y JS ES6).
"""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
from pathlib import Path
import struct
from typing import Any, Optional, Sequence
import uuid
import zlib

from bson import ObjectId
import cv2
from fastapi.testclient import TestClient
import jwt
import numpy as np
import pytest

from backend.app.application.gestor_sesion import GestorSesionUnica
from backend.app.application.servicio_alertas import (
    ServicioAlertas,
    construir_nombre_archivo_alerta,
)
from backend.app.core.config import Settings
from backend.app.domain.cerco_virtual import CercoVirtualEnMemoria
from backend.app.domain.ports import CajaDeteccionCruda, DeteccionPeaton
from backend.app.domain.reglas_merodeo import MotivoAlertaMerodeo
from backend.app.main import create_app
from backend.app.vision.captura_alerta import generar_captura_alerta_jpg
from backend.app.vision.yolo_detector import DetectorYOLOCPU

_TEST_JWT_SECRET = "9f4b2c8e1a7d6f035b9e2c4a8d1f7036e5b9c2a4d8f1036e9b2c5a8d1f407362"
_VERTICES_CENTRALES = [
    {"x": 0.20, "y": 0.20},
    {"x": 0.80, "y": 0.20},
    {"x": 0.80, "y": 0.80},
    {"x": 0.20, "y": 0.80},
]


class _FakeRepoAlertas:
    """Repositorio en memoria que simula las colecciones `usuarios` y `alertas` con ObjectId."""

    def __init__(self, token_op1: str, token_op2: Optional[str] = None) -> None:
        self.uid_op1 = ObjectId()
        self.uid_op2 = ObjectId()
        self.users: dict[str, dict[str, Any]] = {
            "vi": {
                "_id": self.uid_op1,
                "usuario": "vi",
                "correo": "operador1@espe.edu.ec",
                "token_sesion_unica": token_op1,
            },
            "operador2": {
                "_id": self.uid_op2,
                "usuario": "operador2",
                "correo": "operador2@espe.edu.ec",
                "token_sesion_unica": token_op2 or "",
            },
        }
        self.alertas: list[dict[str, Any]] = []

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
        user = self.users.get(usuario)
        return dict(user) if user else None

    def guardarAlertaAutomatica(
        self,
        alerta: dict[str, Any],
        *,
        usuario_id: Optional[ObjectId] = None,
    ) -> ObjectId:
        doc = dict(alerta)
        doc["_id"] = ObjectId()
        if usuario_id is not None:
            doc["usuario_id"] = usuario_id
        doc.setdefault("fecha_evento", datetime.now(timezone.utc))
        self.alertas.append(doc)
        return doc["_id"]

    def consultarAlertas(
        self,
        filtro_motivo: Optional[str] = None,
        *,
        filtroMotivo: Optional[str] = None,
        usuario_id: Optional[ObjectId] = None,
    ) -> list[dict[str, Any]]:
        motivo = filtro_motivo if filtro_motivo is not None else filtroMotivo
        resultados = []
        for doc in self.alertas:
            if usuario_id is not None and doc.get("usuario_id") != usuario_id:
                continue
            if motivo and doc.get("motivo_alerta") != motivo:
                continue
            resultados.append(dict(doc))
        resultados.sort(key=lambda item: item["fecha_evento"], reverse=True)
        return resultados

    def obtenerAlertaPorId(
        self,
        alerta_id: Any,
        *,
        usuario_id: Optional[ObjectId] = None,
    ) -> Optional[dict[str, Any]]:
        if not isinstance(alerta_id, (str, ObjectId)):
            return None
        if isinstance(alerta_id, str) and not ObjectId.is_valid(alerta_id):
            return None
        oid = alerta_id if isinstance(alerta_id, ObjectId) else ObjectId(alerta_id)
        for doc in self.alertas:
            if doc.get("_id") != oid:
                continue
            if usuario_id is not None and doc.get("usuario_id") != usuario_id:
                continue
            return dict(doc)
        return None


def _crear_token_prueba(username: str = "vi") -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": username,
        "usuario": username,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=2)).timestamp()),
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(payload, _TEST_JWT_SECRET, algorithm="HS256")


def _generar_png_b64_minimo(ancho: int = 640, alto: int = 480) -> str:
    def _chunk(tag: bytes, datos: bytes) -> bytes:
        crc = zlib.crc32(tag + datos) & 0xFFFFFFFF
        return struct.pack(">I", len(datos)) + tag + datos + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", ancho, alto, 8, 2, 0, 0, 0)
    fila_cruda = b"\x00" + (b"\x30\x50\x70" * ancho)
    idat = zlib.compress(fila_cruda * min(alto, 2))
    png = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")
    return base64.b64encode(png).decode("ascii")


def _crear_cliente_app(
    fake_repo: _FakeRepoAlertas,
    detector: DetectorYOLOCPU,
    reloj_fn: Any,
) -> TestClient:
    settings = Settings(
        mongo_uri="mongodb://localhost:27017",
        mongo_db_name="vi_test_db",
        jwt_secret=_TEST_JWT_SECRET,
        jwt_algorithm="HS256",
        jwt_expiration_minutes=120,
        default_username="vi",
        default_email="operador1@espe.edu.ec",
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
    app.state.detector_yolo = detector
    app.state.reloj_monotonico = reloj_fn
    app.state.servicio_alertas = ServicioAlertas(repositorio=fake_repo)  # type: ignore[arg-type]
    return TestClient(app)


# ===========================================================================
# 1. Generación de Fotografía .JPG Anotada en CPU (RF-13 / RNF-01)
# ===========================================================================


def test_us08_generar_captura_jpg_anotada_en_cpu_valida() -> None:
    """Verifica codificación JPEG válida con cerco, caja y trayectoria dibujados en CPU."""
    frame = np.full((360, 640, 3), 230, dtype=np.uint8)
    cerco = CercoVirtualEnMemoria([(0.2, 0.2), (0.8, 0.2), (0.8, 0.8), (0.2, 0.8)])
    deteccion = DeteccionPeaton(
        x1=0.42,
        y1=0.35,
        x2=0.56,
        y2=0.72,
        confianza=0.91,
        track_id=4,
        trayectoria=((0.45, 0.70), (0.48, 0.65), (0.50, 0.72)),
    )

    data_uri = generar_captura_alerta_jpg(
        imagen=frame,
        cerco=cerco,
        deteccion=deteccion,
        track_id=4,
        tiempo_estancia_seg=18.5,
    )

    assert data_uri.startswith("data:image/jpeg;base64,")
    raw_bytes = base64.b64decode(data_uri.split(",", 1)[1])
    assert raw_bytes[:3] == b"\xff\xd8\xff"

    decodificada = cv2.imdecode(np.frombuffer(raw_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
    assert decodificada is not None
    assert decodificada.shape == (360, 640, 3)


def test_us08_nombre_archivo_alerta_sigue_formato_wireframe() -> None:
    """Valida el formato de archivo `alerta_idXX_DD-MM-YYYY.jpg` en hora local."""
    fecha = datetime(2026, 11, 20, 18, 21, 4, tzinfo=timezone.utc)
    assert construir_nombre_archivo_alerta(4, fecha) == "alerta_id04_20-11-2026.jpg"
    assert construir_nombre_archivo_alerta(12, fecha) == "alerta_id12_20-11-2026.jpg"


# ===========================================================================
# 2. Caso de Prueba CP-06 Extremo a Extremo (WS -> MongoDB -> REST)
# ===========================================================================


def test_us08_cp06_autocaptura_jpg_persistencia_y_visor_rest_aislado() -> None:
    """Valida CP-06: alerta roja guarda .jpg en BD por usuario, emite WS y se consulta por REST."""
    estado = {"t": 0.0}

    def _predictor_fijo(subimg: Any, **_kw: Any) -> Sequence[CajaDeteccionCruda]:
        h, w = subimg.shape[0], subimg.shape[1]
        cx, cy = w * 0.5, h * 0.55
        return [
            CajaDeteccionCruda(
                x1=cx - 24.0,
                y1=cy - 50.0,
                x2=cx + 24.0,
                y2=cy + 50.0,
                confianza=0.93,
                clase_id=0,
            )
        ]

    token1 = _crear_token_prueba("vi")
    token2 = _crear_token_prueba("operador2")
    fake_repo = _FakeRepoAlertas(token_op1=token1, token_op2=token2)
    detector = DetectorYOLOCPU(predictor_fn=_predictor_fijo)
    client = _crear_cliente_app(fake_repo, detector, reloj_fn=lambda: estado["t"])
    frame_b64 = _generar_png_b64_minimo(640, 480)

    alerta_ws: Optional[dict[str, Any]] = None

    with client.websocket_connect(f"/ws/monitoreo?token={token1}") as ws:
        assert ws.receive_json()["tipo"] == "conexion_establecida"

        ws.send_json({"tipo": "cerco_actualizado", "vertices": _VERTICES_CENTRALES})
        assert ws.receive_json()["tipo"] == "cerco_confirmado"

        ws.send_json(
            {
                "tipo": "actualizar_umbrales",
                "tiempo_permanencia_seg": 6,
                "sensibilidad_trayectoria": "media",
            }
        )
        assert ws.receive_json()["tipo"] == "umbrales_actualizados"

        # Cuadro 1 (t=0s): Amarillo, aún sin alertas guardadas
        estado["t"] = 0.0
        ws.send_json({"tipo": "procesar_frame", "frame_b64": frame_b64, "ancho": 640, "alto": 480})
        m1 = ws.receive_json()
        assert m1["tipo"] == "resultado_deteccion"
        assert m1["estado_cerco"] == "amarillo"
        assert len(fake_repo.alertas) == 0

        # Cuadro 2 (t=7s >= 6s): Rojo -> dispara captura .jpg, guarda en BD y emite alerta_generada
        estado["t"] = 7.0
        ws.send_json({"tipo": "procesar_frame", "frame_b64": frame_b64, "ancho": 640, "alto": 480})
        m2 = ws.receive_json()
        assert m2["tipo"] == "resultado_deteccion"
        assert m2["estado_cerco"] == "rojo"

        ev_alerta = ws.receive_json()
        assert ev_alerta["tipo"] == "alerta_generada"
        alerta_ws = ev_alerta["alerta"]
        assert alerta_ws["track_id"] == 1
        assert alerta_ws["motivo_alerta"] == MotivoAlertaMerodeo.TIEMPO_PERMANENCIA.value
        assert alerta_ws["tiempo_estancia_seg"] == 7.0
        assert alerta_ws["captura_jpg"].startswith("data:image/jpeg;base64,")
        assert alerta_ws["nombre_archivo"].startswith("alerta_id01_")
        assert alerta_ws["nombre_archivo"].endswith(".jpg")

        # Cuadro 3 (t=9s): sigue en Rojo pero NO duplica registro en BD ni evento alerta_generada
        estado["t"] = 9.0
        ws.send_json({"tipo": "procesar_frame", "frame_b64": frame_b64, "ancho": 640, "alto": 480})
        m3 = ws.receive_json()
        assert m3["tipo"] == "resultado_deteccion"
        assert m3["estado_cerco"] == "rojo"

    # Verificar persistencia exacta en MongoDB vinculada a usuario_id (Tabla 8 / RNF-07)
    assert len(fake_repo.alertas) == 1
    doc_bd = fake_repo.alertas[0]
    assert doc_bd["usuario_id"] == fake_repo.uid_op1
    assert doc_bd["track_id"] == 1
    assert doc_bd["motivo_alerta"] == MotivoAlertaMerodeo.TIEMPO_PERMANENCIA.value
    assert doc_bd["captura_jpg"].startswith("data:image/jpeg;base64,")

    assert alerta_ws is not None
    alerta_id = alerta_ws["id"]

    # Consulta REST sin token -> 401
    assert client.get("/api/alertas").status_code == 401
    assert client.get(f"/api/alertas/{alerta_id}").status_code == 401

    # Consulta REST del propietario (usuario 1) -> 200 con foto .jpg y metadatos completos
    res_lista = client.get("/api/alertas", headers={"Authorization": f"Bearer {token1}"})
    assert res_lista.status_code == 200
    body_lista = res_lista.json()
    assert body_lista["total"] == 1
    assert body_lista["alertas"][0]["id"] == alerta_id

    res_det = client.get(
        f"/api/alertas/{alerta_id}",
        headers={"Authorization": f"Bearer {token1}"},
    )
    assert res_det.status_code == 200
    detalle = res_det.json()
    assert detalle["id"] == alerta_id
    assert detalle["track_id"] == 1
    assert detalle["captura_jpg"].startswith("data:image/jpeg;base64,")
    assert len(detalle["fecha"]) == 10
    assert len(detalle["hora"]) == 8

    # Aislamiento multiusuario: operador2 no puede ver alertas ni abrir el visor de operador1
    res_lista_op2 = client.get("/api/alertas", headers={"Authorization": f"Bearer {token2}"})
    assert res_lista_op2.status_code == 200
    assert res_lista_op2.json()["total"] == 0

    res_det_op2 = client.get(
        f"/api/alertas/{alerta_id}",
        headers={"Authorization": f"Bearer {token2}"},
    )
    assert res_det_op2.status_code == 404

    # ID malformado -> 404 limpio
    res_bad_id = client.get(
        "/api/alertas/id-invalido-123",
        headers={"Authorization": f"Bearer {token1}"},
    )
    assert res_bad_id.status_code == 404


# ===========================================================================
# 3. Verificación Estructural de Frontend (Figuras 9 y 10)
# ===========================================================================


def test_us08_frontend_wireframes_tarjetas_y_modal_visor() -> None:
    """Verifica que monitoreo.html, alertas_panel.js, visor_alerta.css y monitoreo.js cumplan Figuras 9-10."""
    raiz = Path(__file__).resolve().parent.parent.parent
    html = (raiz / "frontend" / "monitoreo.html").read_text(encoding="utf-8")
    css = (raiz / "frontend" / "css" / "visor_alerta.css").read_text(encoding="utf-8")
    alertas_js = (raiz / "frontend" / "js" / "components" / "alertas_panel.js").read_text(
        encoding="utf-8"
    )
    mon_js = (raiz / "frontend" / "js" / "monitoreo.js").read_text(encoding="utf-8")

    # Figura 9: Panel Alertas en Tiempo Real
    assert 'id="alertas-lista"' in html
    assert 'id="alertas-vacio"' in html
    assert "Ver Captura" in alertas_js

    # Figura 10: Modal Visor de Evidencia Fotográfica
    assert 'id="modal-visor-alerta"' in html
    assert "VISOR DE EVIDENCIA FOTOGRÁFICA" in html
    assert "DETALLE DEL EVENTO" in html
    assert '<span class="visor-dato-label">Identificador</span>' in html
    assert "Identificador (ByteTrack)" not in html
    assert "Motivo" in html
    assert "Tiempo en cerco" in html
    assert "Fecha" in html
    assert "Hora" in html
    assert "Archivo" in html
    assert 'id="visor-imagen-jpg"' in html
    assert 'id="visor-descargar-jpg"' in html
    assert "DESCARGAR IMAGEN .JPG" in html
    assert 'id="visor-cerrar-btn"' in html
    assert 'id="visor-cerrar-x"' in html
    assert "components/alertas_panel.js" in html
    assert "css/visor_alerta.css" in html

    # Contrato JS y CSS
    assert 'data.tipo === "alerta_generada"' in mon_js
    assert '"/api/alertas/"' in alertas_js
    assert ".modal-visor-header" in css
    assert ".alerta-card" in css
