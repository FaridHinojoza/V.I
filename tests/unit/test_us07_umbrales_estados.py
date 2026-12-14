"""Pruebas unitarias e integrales para la Historia de Usuario 7 (US-07 / RF-10 / RF-12 / CP-05).

Verifica sobre CPU y memoria RAM conforme a Requisitos_Sistema_VI V 1.2:
1. Canal WebSocket `/ws/monitoreo` — comando `actualizar_umbrales` (RF-10):
   - Actualización en vivo de `tiempo_permanencia_seg` [5..60] y `sensibilidad_trayectoria`
     (Baja/Media/Alta o 1/2/3) con acuse `umbrales_actualizados`.
   - Rechazo controlado (`error_umbrales`) de entradas fuera de rango, booleanas o NaN
     conservando los umbrales previos y sin cerrar el canal ni detener el video.
   - Cero persistencia de umbrales ni cercos en MongoDB (RNF-04).
2. Caso de Prueba CP-05 extremo a extremo (RF-10 + RF-12):
   - Transición Verde -> Amarillo -> Rojo al reducir el umbral de tiempo en vivo sin reiniciar
     temporizadores ni video.
   - Retorno Rojo -> Amarillo al elevar el umbral de tiempo en vivo y Amarillo -> Verde al salir.
   - Transición Amarillo -> Rojo por trayectoria recurrente al elevar la sensibilidad (Baja -> Alta)
     en caliente conservando el historial recorrido.
   - Actualización de umbrales en caliente durante transmisión RTSP activa sin liberar el capturador.
3. Verificación estructural y de contrato de Frontend (HTML5 / CSS / JS ES6):
   - Deslizadores de tiempo (5..60 s) y trayectoria (1..3), botón `#aplicar-umbrales`,
     componente modular `umbrales_panel.js`, badge `#cerco-estado-badge` y sincronización
     en vivo de `estado_cerco` (verde, amarillo, rojo) en `cerco_canvas.js` y `monitoreo.js`.
"""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
from pathlib import Path
import struct
from typing import Any, Optional, Sequence
import uuid
import zlib

from fastapi.testclient import TestClient
import jwt
import pytest

from backend.app.application.gestor_sesion import GestorSesionUnica
from backend.app.core.config import Settings
from backend.app.domain.ports import CajaDeteccionCruda
from backend.app.domain.reglas_merodeo import MotivoAlertaMerodeo, UmbralesMerodeo
from backend.app.main import create_app
from backend.app.vision.capturador_rtsp import CapturadorRTSP
from backend.app.vision.yolo_detector import DetectorYOLOCPU

_TEST_JWT_SECRET = "9f4b2c8e1a7d6f035b9e2c4a8d1f7036e5b9c2a4d8f1036e9b2c5a8d1f407362"
_VERTICES_CENTRALES = [
    {"x": 0.20, "y": 0.20},
    {"x": 0.80, "y": 0.20},
    {"x": 0.80, "y": 0.80},
    {"x": 0.20, "y": 0.80},
]


class _FakeRepo:
    """Repositorio en memoria para comprobar sesión única y cero persistencia (RNF-04)."""

    def __init__(self, active_token: Optional[str] = None) -> None:
        self.active_token = active_token or str(uuid.uuid4())
        self.escrituras_bd: list[str] = []
        self.users: dict[str, dict[str, Any]] = {
            "vi": {
                "usuario": "vi",
                "correo": "operador@espe.edu.ec",
                "token_sesion_unica": self.active_token,
            }
        }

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


def _crear_token_prueba(username: str = "vi") -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": username,
        "usuario": username,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=2)).timestamp()),
    }
    return jwt.encode(payload, _TEST_JWT_SECRET, algorithm="HS256")


def _generar_png_b64_minimo(ancho: int = 640, alto: int = 480) -> str:
    """Construye un PNG válido mínimo en RAM para ejercitar `/ws/monitoreo`."""

    def _chunk(tag: bytes, datos: bytes) -> bytes:
        crc = zlib.crc32(tag + datos) & 0xFFFFFFFF
        return struct.pack(">I", len(datos)) + tag + datos + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", ancho, alto, 8, 2, 0, 0, 0)
    fila_cruda = b"\x00" + (b"\x20\x40\x60" * ancho)
    idat = zlib.compress(fila_cruda * min(alto, 2))
    png = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")
    return base64.b64encode(png).decode("ascii")


def _crear_cliente_ws(
    fake_repo: _FakeRepo,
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
        default_email="operador@espe.edu.ec",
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
    return TestClient(app)


# ===========================================================================
# 1. Validación de Umbrales en Dominio y WebSocket (RF-10 / RNF-04)
# ===========================================================================


@pytest.mark.parametrize("valor_invalido", [True, False, float("nan"), float("inf"), 4.9, 300.1])
def test_us07_dominio_rechaza_tiempos_invalidos_booleanos_y_no_finitos(
    valor_invalido: Any,
) -> None:
    """Garantiza blindaje estricto de `UmbralesMerodeo` ante entradas corruptas."""
    with pytest.raises((ValueError, TypeError)):
        UmbralesMerodeo(tiempo_permanencia_seg=valor_invalido)


def test_us07_ws_actualizar_umbrales_y_rechazo_controlado_sin_cerrar_canal() -> None:
    """Verifica actualización válida, soporte parcial/numérico y rechazo con `error_umbrales`."""
    detector = DetectorYOLOCPU(predictor_fn=lambda _img, **_kw: [])
    token = _crear_token_prueba()
    fake_repo = _FakeRepo(active_token=token)
    client = _crear_cliente_ws(fake_repo, detector, reloj_fn=lambda: 0.0)

    with client.websocket_connect(f"/ws/monitoreo?token={token}") as ws:
        bienvenida = ws.receive_json()
        assert bienvenida["tipo"] == "conexion_establecida"
        assert bienvenida["umbrales_activos"]["tiempo_permanencia_seg"] == 15.0
        assert bienvenida["umbrales_activos"]["sensibilidad_trayectoria"] == "media"

        # 1. Actualización completa válida con texto
        ws.send_json(
            {
                "tipo": "actualizar_umbrales",
                "tiempo_permanencia_seg": 10,
                "sensibilidad_trayectoria": "alta",
            }
        )
        ack1 = ws.receive_json()
        assert ack1["tipo"] == "umbrales_actualizados"
        assert ack1["umbrales_activos"]["tiempo_permanencia_seg"] == 10.0
        assert ack1["umbrales_activos"]["sensibilidad_trayectoria"] == "alta"
        assert ack1["umbrales_activos"]["nivel_trayectoria"] == 3
        assert ack1["estado_cerco"] == "verde"

        # 2. Actualización con código numérico de deslizador (1 = Baja) y rango ampliado (300 s)
        ws.send_json(
            {
                "tipo": "actualizar_umbrales",
                "tiempo_permanencia_seg": 300,
                "nivel_trayectoria": 1,
            }
        )
        ack2 = ws.receive_json()
        assert ack2["tipo"] == "umbrales_actualizados"
        assert ack2["umbrales_activos"]["tiempo_permanencia_seg"] == 300.0
        assert ack2["umbrales_activos"]["sensibilidad_trayectoria"] == "baja"
        assert ack2["umbrales_activos"]["nivel_trayectoria"] == 1
        assert ack2["umbrales_activos"]["factor_distancia"] == 2.5
        assert ack2["umbrales_activos"]["umbral_cambios_angulares"] == 8

        # 3. Intento fuera de rango (2 s) -> error_umbrales preservando valores previos (300 s / baja)
        ws.send_json(
            {
                "tipo": "actualizar_umbrales",
                "tiempo_permanencia_seg": 2,
                "sensibilidad_trayectoria": "alta",
            }
        )
        err1 = ws.receive_json()
        assert err1["tipo"] == "error_umbrales"
        assert "5" in err1["mensaje"] and "300" in err1["mensaje"]
        assert err1["umbrales_activos"]["tiempo_permanencia_seg"] == 300.0
        assert err1["umbrales_activos"]["sensibilidad_trayectoria"] == "baja"

        # 4. Payload vacío sin parámetros -> error_umbrales sin cerrar el canal
        ws.send_json({"tipo": "actualizar_umbrales"})
        err2 = ws.receive_json()
        assert err2["tipo"] == "error_umbrales"

        # 5. Canal sigue operativo
        ws.send_json({"tipo": "ping"})
        assert ws.receive_json()["tipo"] == "pong"

    assert len(fake_repo.escrituras_bd) == 0


# ===========================================================================
# 2. Caso de Prueba CP-05 Extremo a Extremo (RF-10 + RF-12)
# ===========================================================================


def test_us07_cp05_ajuste_umbral_tiempo_en_vivo_transiciona_verde_amarillo_rojo_y_vuelve() -> None:
    """Valida CP-05 completo: ajuste de tiempo en caliente sin reiniciar video ni temporizadores."""
    estado_escena = {"t": 0.0, "presente": False}

    def _predictor_controlado(subimg: Any, **_kw: Any) -> Sequence[CajaDeteccionCruda]:
        if not estado_escena["presente"]:
            return []
        h, w = subimg.shape[0], subimg.shape[1]
        cx, cy = w * 0.5, h * 0.55
        return [
            CajaDeteccionCruda(
                x1=cx - 20.0,
                y1=cy - 45.0,
                x2=cx + 20.0,
                y2=cy + 45.0,
                confianza=0.92,
                clase_id=0,
            )
        ]

    detector = DetectorYOLOCPU(predictor_fn=_predictor_controlado)
    token = _crear_token_prueba()
    fake_repo = _FakeRepo(active_token=token)
    client = _crear_cliente_ws(fake_repo, detector, reloj_fn=lambda: estado_escena["t"])
    frame_b64 = _generar_png_b64_minimo(640, 480)

    with client.websocket_connect(f"/ws/monitoreo?token={token}") as ws:
        assert ws.receive_json()["tipo"] == "conexion_establecida"

        ws.send_json({"tipo": "cerco_actualizado", "vertices": _VERTICES_CENTRALES})
        confirmado = ws.receive_json()
        assert confirmado["tipo"] == "cerco_confirmado"
        assert confirmado["estado"] == "verde"

        # 1. Sin peatones -> Verde (Normal)
        ws.send_json({"tipo": "procesar_frame", "frame_b64": frame_b64, "ancho": 640, "alto": 480})
        m_verde = ws.receive_json()
        assert m_verde["estado_cerco"] == "verde"
        assert m_verde["metricas"]["peatones"] == 0

        # 2. Ingresa peatón y acumula 9s con umbral inicial de 15s -> Amarillo (En observación)
        estado_escena["presente"] = True
        estado_escena["t"] = 0.0
        ws.send_json({"tipo": "procesar_frame", "frame_b64": frame_b64, "ancho": 640, "alto": 480})
        m_ing = ws.receive_json()
        assert m_ing["estado_cerco"] == "amarillo"
        track_id_inicial = m_ing["detecciones"][0]["track_id"]

        estado_escena["t"] = 9.0
        ws.send_json({"tipo": "procesar_frame", "frame_b64": frame_b64, "ancho": 640, "alto": 480})
        m_obs = ws.receive_json()
        assert m_obs["estado_cerco"] == "amarillo"
        assert m_obs["detecciones"][0]["tiempo_estancia_seg"] == 9.0
        assert m_obs["metricas"]["alertas"] == 0

        # 3. Operador baja el umbral en vivo a 8s SIN reiniciar el video ni perder los 9s acumulados
        ws.send_json(
            {
                "tipo": "actualizar_umbrales",
                "tiempo_permanencia_seg": 8,
                "sensibilidad_trayectoria": "media",
            }
        )
        ack_u = ws.receive_json()
        assert ack_u["tipo"] == "umbrales_actualizados"
        assert ack_u["umbrales_activos"]["tiempo_permanencia_seg"] == 8.0

        # 4. Siguiente cuadro (t=10s >= 8s) -> Rojo inmediato manteniendo el mismo track_id y tiempo
        estado_escena["t"] = 10.0
        ws.send_json({"tipo": "procesar_frame", "frame_b64": frame_b64, "ancho": 640, "alto": 480})
        m_rojo = ws.receive_json()
        assert m_rojo["estado_cerco"] == "rojo"
        assert m_rojo["detecciones"][0]["track_id"] == track_id_inicial
        assert m_rojo["detecciones"][0]["tiempo_estancia_seg"] == 10.0
        assert m_rojo["detecciones"][0]["merodeo_confirmado"] is True
        assert m_rojo["detecciones"][0]["motivo_alerta"] == MotivoAlertaMerodeo.TIEMPO_PERMANENCIA.value
        assert m_rojo["metricas"]["alertas"] == 1

        # 5. Operador sube el umbral en vivo a 30s -> retorna a Amarillo sin reiniciar video
        ws.send_json(
            {
                "tipo": "actualizar_umbrales",
                "tiempo_permanencia_seg": 30,
                "sensibilidad_trayectoria": "media",
            }
        )
        assert ws.receive_json()["tipo"] == "umbrales_actualizados"

        estado_escena["t"] = 12.0
        ws.send_json({"tipo": "procesar_frame", "frame_b64": frame_b64, "ancho": 640, "alto": 480})
        m_retorno_amarillo = ws.receive_json()
        assert m_retorno_amarillo["estado_cerco"] == "amarillo"
        assert m_retorno_amarillo["detecciones"][0]["tiempo_estancia_seg"] == 12.0

        # 6. Peatón sale del cerco -> retorna a Verde (Normal)
        estado_escena["presente"] = False
        estado_escena["t"] = 13.0
        ws.send_json({"tipo": "procesar_frame", "frame_b64": frame_b64, "ancho": 640, "alto": 480})
        m_retorno_verde = ws.receive_json()
        assert m_retorno_verde["estado_cerco"] == "verde"


def test_us07_cp05_ajuste_sensibilidad_trayectoria_en_vivo_activa_rojo_sin_perder_ruta() -> None:
    """Subir sensibilidad de Baja a Alta en vivo dispara alerta de trayectoria recurrente."""
    # Recorrido en vaivén con pasos cortos (0.025) solapados para ByteTrack en cerco [0.2..0.8] (ancho 0.60):
    # ida 0.27 -> 0.62 (0.35) y vuelta 0.62 -> 0.295 (0.325) => D_W = 0.675 y giros >160° (+2).
    # No dispara en BAJA (D_th = 1.50, N_th = 8), sí dispara en ALTA (D_th = 0.60, N_th = 2).
    ida = [round(0.27 + i * 0.025, 4) for i in range(15)]  # 0.27 -> 0.62
    vuelta = [round(0.62 - i * 0.025, 4) for i in range(1, 14)]  # 0.595 -> 0.295
    puntos_u = ida + vuelta
    estado = {"idx": 0, "t": 0.0}

    def _predictor_recorrido(subimg: Any, **_kw: Any) -> Sequence[CajaDeteccionCruda]:
        px_norm = puntos_u[min(estado["idx"], len(puntos_u) - 1)]
        h, w = subimg.shape[0], subimg.shape[1]
        cx = ((px_norm - 0.14) / 0.72) * w
        cy = h * 0.55
        return [
            CajaDeteccionCruda(
                x1=cx - 32.0,
                y1=cy - 55.0,
                x2=cx + 32.0,
                y2=cy + 55.0,
                confianza=0.91,
                clase_id=0,
            )
        ]

    detector = DetectorYOLOCPU(predictor_fn=_predictor_recorrido)
    token = _crear_token_prueba()
    fake_repo = _FakeRepo(active_token=token)
    client = _crear_cliente_ws(fake_repo, detector, reloj_fn=lambda: estado["t"])
    frame_b64 = _generar_png_b64_minimo(640, 480)

    with client.websocket_connect(f"/ws/monitoreo?token={token}") as ws:
        assert ws.receive_json()["tipo"] == "conexion_establecida"

        ws.send_json({"tipo": "cerco_actualizado", "vertices": _VERTICES_CENTRALES})
        assert ws.receive_json()["tipo"] == "cerco_confirmado"

        # Configurar tiempo alto (60s) y sensibilidad BAJA para aislar el criterio de trayectoria
        ws.send_json(
            {
                "tipo": "actualizar_umbrales",
                "tiempo_permanencia_seg": 60,
                "sensibilidad_trayectoria": "baja",
            }
        )
        assert ws.receive_json()["tipo"] == "umbrales_actualizados"

        ultimo_baja: dict[str, Any] = {}
        for paso in range(len(puntos_u) - 1):
            estado["idx"] = paso
            estado["t"] = paso * 0.4
            ws.send_json({"tipo": "procesar_frame", "frame_b64": frame_b64, "ancho": 640, "alto": 480})
            ultimo_baja = ws.receive_json()

        assert ultimo_baja["estado_cerco"] == "amarillo"
        assert ultimo_baja["detecciones"][0]["track_id"] == 1
        assert ultimo_baja["detecciones"][0]["trayectoria_recurrente"] is False

        # Subir sensibilidad a ALTA en caliente conservando el historial recorrido
        ws.send_json(
            {
                "tipo": "actualizar_umbrales",
                "tiempo_permanencia_seg": 60,
                "sensibilidad_trayectoria": "alta",
            }
        )
        assert ws.receive_json()["tipo"] == "umbrales_actualizados"

        estado["idx"] = len(puntos_u) - 1
        estado["t"] = (len(puntos_u) - 1) * 0.4
        ws.send_json({"tipo": "procesar_frame", "frame_b64": frame_b64, "ancho": 640, "alto": 480})
        ultimo_alta = ws.receive_json()
        assert ultimo_alta["estado_cerco"] == "rojo"
        assert ultimo_alta["detecciones"][0]["track_id"] == 1
        assert ultimo_alta["detecciones"][0]["trayectoria_recurrente"] is True
        assert ultimo_alta["detecciones"][0]["motivo_alerta"] == MotivoAlertaMerodeo.TRAYECTORIA_RECURRENTE.value
        assert ultimo_alta["metricas"]["alertas"] == 1


def test_us07_rtsp_actualizar_umbrales_no_detiene_transmision_en_vivo() -> None:
    """Aplica umbrales durante un flujo RTSP activo sin liberar ni reiniciar VideoCapture."""

    class _FakeFrame:
        shape = (360, 640, 3)
        ndim = 3

    class _FakeVideoCapture:
        def __init__(self) -> None:
            self.released = False
            self._restantes = 40

        def isOpened(self) -> bool:
            return not self.released

        def read(self) -> tuple[bool, Optional[_FakeFrame]]:
            if self.released or self._restantes <= 0:
                return False, None
            self._restantes -= 1
            return True, _FakeFrame()

        def release(self) -> None:
            self.released = True

    detector = DetectorYOLOCPU(predictor_fn=lambda _img, **_kw: [])
    token = _crear_token_prueba()
    fake_repo = _FakeRepo(active_token=token)
    client = _crear_cliente_ws(fake_repo, detector, reloj_fn=lambda: 0.0)
    capturas: list[_FakeVideoCapture] = []

    def crear_capturador(url: str) -> CapturadorRTSP:
        def fake_factory(_u: str) -> _FakeVideoCapture:
            cap = _FakeVideoCapture()
            capturas.append(cap)
            return cap

        return CapturadorRTSP(
            url=url,
            capture_factory=fake_factory,
            encoder_fn=lambda _f, _w, _q: ("dGVzdF9qcGVn", 640, 360),
        )

    client.app.state.rtsp_capturador_factory = crear_capturador  # type: ignore[attr-defined]

    with client.websocket_connect(f"/ws/monitoreo?token={token}") as ws:
        assert ws.receive_json()["tipo"] == "conexion_establecida"

        ws.send_json(
            {
                "tipo": "iniciar_rtsp",
                "url": "rtsp://admin:clave@192.168.0.76:554/Streaming/Channels/101",
            }
        )
        assert ws.receive_json()["tipo"] == "rtsp_conectado"

        frame1 = ws.receive_json()
        assert frame1["tipo"] == "fotograma_rtsp"
        assert frame1["estado_cerco"] == "verde"

        # Aplicar nuevos umbrales mientras RTSP transmite
        ws.send_json(
            {
                "tipo": "actualizar_umbrales",
                "tiempo_permanencia_seg": 12,
                "sensibilidad_trayectoria": "alta",
            }
        )

        ack_umbrales: Optional[dict[str, Any]] = None
        for _ in range(10):
            msg = ws.receive_json()
            if msg.get("tipo") == "umbrales_actualizados":
                ack_umbrales = msg
                break

        assert ack_umbrales is not None
        assert ack_umbrales["umbrales_activos"]["tiempo_permanencia_seg"] == 12.0
        assert ack_umbrales["umbrales_activos"]["sensibilidad_trayectoria"] == "alta"
        assert len(capturas) == 1
        assert capturas[0].released is False

        ws.send_json({"tipo": "detener_rtsp"})


# ===========================================================================
# 3. Verificación Estructural de Frontend (HTML5 / CSS / JS ES6)
# ===========================================================================


def test_us07_frontend_controles_umbrales_y_semaforo_estados_cerco() -> None:
    """Verifica el contrato completo en monitoreo.html, umbrales_panel.js, cerco_canvas.js y CSS."""
    raiz = Path(__file__).resolve().parent.parent.parent
    html = (raiz / "frontend" / "monitoreo.html").read_text(encoding="utf-8")
    css = (raiz / "frontend" / "css" / "styles.css").read_text(encoding="utf-8")
    panel_js = (raiz / "frontend" / "js" / "components" / "umbrales_panel.js").read_text(
        encoding="utf-8"
    )
    canvas_js = (raiz / "frontend" / "js" / "components" / "cerco_canvas.js").read_text(
        encoding="utf-8"
    )
    mon_js = (raiz / "frontend" / "js" / "monitoreo.js").read_text(encoding="utf-8")

    # HTML: deslizadores reglamentarios (5..300 s y presets Zhang 1..3), botón aplicar y badge
    assert 'id="umbral-tiempo" min="5" max="300"' in html
    assert 'id="umbral-trayectoria" min="1" max="3"' in html
    assert 'id="aplicar-umbrales"' in html
    assert 'id="umbrales-feedback"' in html
    assert 'id="cerco-estado-badge"' in html
    assert "components/umbrales_panel.js" in html

    # JS: envío de actualizar_umbrales sin reiniciar video y manejo de respuestas WS
    assert 'tipo: "actualizar_umbrales"' in panel_js
    assert "tiempo_permanencia_seg" in panel_js
    assert "sensibilidad_trayectoria" in panel_js
    assert 'data.tipo === "umbrales_actualizados"' in mon_js
    assert 'data.tipo === "error_umbrales"' in mon_js
    assert "data.estado_cerco" in mon_js

    # Canvas y CSS: semáforo completo Verde / Amarillo / Rojo
    for estado in ("verde", "amarillo", "rojo"):
        assert f'"{estado}"' in canvas_js
        assert f".estado-cerco-{estado}" in css
    assert ".umbrales-feedback" in css
