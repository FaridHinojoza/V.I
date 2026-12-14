"""Pruebas unitarias e integrales para la Historia de Usuario 6 (US-06 / RF-09 / CP-05).

Verifica sobre CPU y memoria RAM conforme a Requisitos_Sistema_VI V 1.2:
1. `AnalizadorTrayectoriaRecurrente` (Zhang et al., 2023): filtrado espacial (deadband contra
   jitter), distancia acumulada `D_W`/`D_H` escalada al bounding box del cerco, cambios angulares
   `>90°` (+1) y `>160°` (+2), regla combinada `Distancia AND Ángulo` y presets Baja/Media/Alta.
2. `EvaluadorMerodeo`: verificación Point-in-Polygon, acumulación de `tiempo_estancia_seg`,
   detección por permanencia prolongada y por trayectoria recurrente, tolerancia a oclusiones
   breves, deduplicación de alertas, actualización de umbrales en caliente y estados Verde/Amarillo/Rojo.
3. `MotorVisionYMerodeo`: integración cohesiva de `EstrategiaCercoVirtual` + YOLO + ByteTrack + merodeo.
4. Canal WebSocket `/ws/monitoreo`: emisión en vivo de `tiempo_estancia_seg`, `trayectoria_recurrente`,
   `estado_cerco`, `merodeo`, conteo real en `metricas.alertas` y limpieza al borrar el cerco.
"""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import math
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
from backend.app.domain.cerco_virtual import CercoVirtualEnMemoria, EstadoCerco
from backend.app.domain.ports import CajaDeteccionCruda, DeteccionPeaton
from backend.app.domain.reglas_merodeo import (
    EvaluadorMerodeo,
    MotivoAlertaMerodeo,
    UmbralesMerodeo,
)
from backend.app.domain.trayectoria_recurrente import (
    AnalizadorTrayectoriaRecurrente,
    NivelSensibilidadTrayectoria,
)
from backend.app.main import create_app
from backend.app.vision.estrategias_roi import EstrategiaCercoVirtual
from backend.app.vision.motor_vision import MotorVisionYMerodeo
from backend.app.vision.tracker_bytetrack import RastreadorByteTrack
from backend.app.vision.yolo_detector import DetectorYOLOCPU, ImagenMemoria

_TEST_JWT_SECRET = "9f4b2c8e1a7d6f035b9e2c4a8d1f7036e5b9c2a4d8f1036e9b2c5a8d1f407362"


class _FakeRepo:
    """Repositorio mínimo en memoria para pruebas WebSocket de US-06."""

    def __init__(self, active_token: Optional[str] = None) -> None:
        self.active_token = active_token or str(uuid.uuid4())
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
    """Construye un PNG válido mínimo en memoria para pruebas WebSocket."""

    def _chunk(tag: bytes, datos: bytes) -> bytes:
        crc = zlib.crc32(tag + datos) & 0xFFFFFFFF
        return struct.pack(">I", len(datos)) + tag + datos + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", ancho, alto, 8, 2, 0, 0, 0)
    fila_cruda = b"\x00" + (b"\x20\x40\x60" * ancho)
    idat = zlib.compress(fila_cruda * min(alto, 2))
    png = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")
    return base64.b64encode(png).decode("ascii")


def _crear_cerco_central() -> CercoVirtualEnMemoria:
    """Construye un cerco cuadrado central [0.2..0.8] x [0.2..0.8] en memoria."""
    cerco = CercoVirtualEnMemoria()
    cerco.definir_vertices(
        [
            {"x": 0.20, "y": 0.20},
            {"x": 0.80, "y": 0.20},
            {"x": 0.80, "y": 0.80},
            {"x": 0.20, "y": 0.80},
        ]
    )
    return cerco


def _crear_peaton_en(
    cx: float,
    pies_y: float,
    track_id: int = 1,
    ancho: float = 0.06,
    alto: float = 0.16,
) -> DeteccionPeaton:
    """Construye una `DeteccionPeaton` con `punto_pies` exacto en `(cx, pies_y)`."""
    return DeteccionPeaton(
        x1=max(0.0, cx - ancho * 0.5),
        y1=max(0.0, pies_y - alto),
        x2=min(1.0, cx + ancho * 0.5),
        y2=min(1.0, pies_y),
        confianza=0.90,
        clase_id=0,
        track_id=track_id,
    )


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
# 1. Pruebas Unitarias de Trayectoria Recurrente (RF-09 / Zhang et al., 2023)
# ===========================================================================


def test_us06_nivel_sensibilidad_normalizacion_y_rechazo_invalido() -> None:
    """Verifica normalización de niveles numéricos/textuales y rechazo de entradas inválidas."""
    assert NivelSensibilidadTrayectoria.desde_valor(1) is NivelSensibilidadTrayectoria.BAJA
    assert NivelSensibilidadTrayectoria.desde_valor("2") is NivelSensibilidadTrayectoria.MEDIA
    assert NivelSensibilidadTrayectoria.desde_valor("ALTA") is NivelSensibilidadTrayectoria.ALTA
    assert NivelSensibilidadTrayectoria.ALTA.nivel_entero == 3

    for invalido in (0, 4, "extrema", "", True):
        with pytest.raises(ValueError):
            NivelSensibilidadTrayectoria.desde_valor(invalido)  # type: ignore[arg-type]


def test_us06_trayectoria_peaton_estatico_filtra_jitter_sin_falso_positivo() -> None:
    """Un peatón inmóvil con jitter de caja YOLO (<0.008) no debe disparar recurrencia."""
    analizador = AnalizadorTrayectoriaRecurrente(NivelSensibilidadTrayectoria.ALTA)
    offsets = [0.0, 0.002, -0.003, 0.001, -0.002, 0.003, -0.001, 0.002]
    ultimo = None
    for dx in offsets:
        ultimo = analizador.registrar_y_evaluar(
            1,
            (0.50 + dx, 0.55 + dx * 0.5),
            ancho_ref=0.60,
            alto_ref=0.60,
        )

    assert ultimo is not None
    assert ultimo.puntos_filtrados == 1
    assert ultimo.distancia_acumulada_w == 0.0
    assert ultimo.distancia_acumulada_h == 0.0
    assert ultimo.puntaje_angular == 0
    assert ultimo.es_recurrente is False


def test_us06_trayectoria_transito_lineal_normal_no_dispara_recurrencia() -> None:
    """Cruzar en línea recta aunque supere distancia tiene puntaje_angular=0 -> no recurre."""
    analizador = AnalizadorTrayectoriaRecurrente(NivelSensibilidadTrayectoria.ALTA)
    resultado = None
    # Cruce lineal amplio (D_W = 0.70 > 1.0 * 0.60), pero sin cambios de dirección
    for paso in range(21):
        x = 0.15 + paso * 0.035
        resultado = analizador.registrar_y_evaluar(
            1,
            (x, 0.55),
            ancho_ref=0.60,
            alto_ref=0.60,
        )

    assert resultado is not None
    assert resultado.distancia_acumulada_w > resultado.umbral_distancia_w
    assert resultado.supera_distancia is True
    assert resultado.puntaje_angular == 0
    assert resultado.supera_angulo is False
    assert resultado.es_recurrente is False


def test_us06_trayectoria_giros_cortos_sin_distancia_suficiente_no_dispara_recurrencia() -> None:
    """Giros >160° en un tramo corto (D_W <= umbral) no disparan por la regla AND de Zhang."""
    analizador = AnalizadorTrayectoriaRecurrente(NivelSensibilidadTrayectoria.MEDIA)
    # Oscilación corta: 0.50 -> 0.52 -> 0.50 -> 0.52 -> 0.50 -> 0.52 -> 0.50 (D_W = 0.12 << 0.90)
    puntos_cortos = [
        (0.50, 0.50),
        (0.52, 0.50),
        (0.50, 0.50),
        (0.52, 0.50),
        (0.50, 0.50),
        (0.52, 0.50),
        (0.50, 0.50),
    ]
    resultado = analizador.evaluar_secuencia(puntos_cortos, ancho_ref=0.60, alto_ref=0.60)

    assert resultado.puntaje_angular > 4
    assert resultado.supera_angulo is True
    assert resultado.supera_distancia is False
    assert resultado.es_recurrente is False


def test_us06_trayectoria_ida_y_vuelta_detecta_recurrencia_por_distancia_y_angulo() -> None:
    """Caminar ida y vuelta dentro del cerco supera D_W > 1.5*W y N_angle > 4 (Zhang MEDIA)."""
    analizador = AnalizadorTrayectoriaRecurrente(NivelSensibilidadTrayectoria.MEDIA)
    # En cerco de ancho 0.60, MEDIA exige D_W > 0.90 y N_angle > 4.
    # Dos recorridos completos ida y vuelta entre 0.25 y 0.55 => D_W = 1.20 y múltiples giros >160° (+2).
    ida = [0.25 + i * 0.05 for i in range(7)]  # 0.25 -> 0.55 (0.30)
    vuelta = list(reversed(ida[:-1]))  # 0.50 -> 0.25 (0.30)
    recorrido = ida + vuelta + ida[1:] + vuelta

    resultado = None
    for x in recorrido:
        resultado = analizador.registrar_y_evaluar(
            7,
            (x, 0.50),
            ancho_ref=0.60,
            alto_ref=0.60,
        )

    assert resultado is not None
    assert resultado.distancia_acumulada_w > resultado.umbral_distancia_w
    assert resultado.supera_distancia is True
    assert resultado.puntaje_angular > 4
    assert resultado.supera_angulo is True
    assert resultado.es_recurrente is True


def test_us06_trayectoria_circular_detecta_recurrencia() -> None:
    """Un recorrido circular prolongado supera distancia acumulada y cambios >90°/>160°."""
    analizador = AnalizadorTrayectoriaRecurrente(NivelSensibilidadTrayectoria.MEDIA)
    centro_x, centro_y, radio = 0.50, 0.50, 0.16
    resultado = None
    # Dos vueltas completas: D_W y D_H acumulados > 1.20 (> 0.90) y varios pasos >90°/+1 y >160°/+2
    for paso in range(49):
        angulo = (4.0 * math.pi * paso) / 48.0
        px = centro_x + radio * math.cos(angulo)
        py = centro_y + radio * math.sin(angulo)
        resultado = analizador.registrar_y_evaluar(
            3,
            (px, py),
            ancho_ref=0.60,
            alto_ref=0.60,
        )

    assert resultado is not None
    assert resultado.supera_distancia is True
    assert resultado.supera_angulo is True
    assert resultado.es_recurrente is True


def test_us06_sensibilidad_alta_media_baja_diferencia_umbral_y_actualiza_en_caliente() -> None:
    """Sensibilidad ALTA detecta recorridos más cortos que BAJA y reevalúa en caliente."""
    # En cerco de ancho 0.60:
    # - BAJA exige D_W > 1.50 (2.5x) y N_angle > 8
    # - ALTA exige D_W > 0.60 (1.0x) y N_angle > 2
    # Vaivén moderado: 0.25 -> 0.58 (0.33) -> 0.25 (0.33) => D_W = 0.66 y N_angle = 6 (>2, <=8)
    puntos_moderados = [
        (0.25, 0.50),
        (0.36, 0.50),
        (0.47, 0.50),
        (0.58, 0.50),
        (0.47, 0.50),
        (0.36, 0.50),
        (0.25, 0.50),
    ]

    analizador = AnalizadorTrayectoriaRecurrente(NivelSensibilidadTrayectoria.BAJA)
    res_baja = None
    for pt in puntos_moderados:
        res_baja = analizador.registrar_y_evaluar(1, pt, ancho_ref=0.60, alto_ref=0.60)
    assert res_baja is not None
    assert res_baja.es_recurrente is False

    # Subir sensibilidad a ALTA en caliente sin perder los acumuladores registrados
    analizador.actualizar_sensibilidad(NivelSensibilidadTrayectoria.ALTA)
    res_alta = analizador.registrar_y_evaluar(1, (0.25, 0.50), ancho_ref=0.60, alto_ref=0.60)
    assert res_alta.supera_distancia is True
    assert res_alta.supera_angulo is True
    assert res_alta.es_recurrente is True


# ===========================================================================
# 2. Pruebas Unitarias del Evaluador de Reglas de Merodeo (RF-09 / CP-05)
# ===========================================================================


def test_us06_umbrales_merodeo_validacion_rango_5_a_300() -> None:
    """Verifica los límites [5..300] segundos y exposición de presets Zhang en UmbralesMerodeo."""
    umbrales = UmbralesMerodeo(tiempo_permanencia_seg=15.0, sensibilidad_trayectoria=2)  # type: ignore[arg-type]
    assert umbrales.tiempo_permanencia_seg == 15.0
    assert umbrales.sensibilidad_trayectoria is NivelSensibilidadTrayectoria.MEDIA
    serializado = umbrales.to_dict()
    assert serializado["factor_distancia"] == 1.5
    assert serializado["umbral_cambios_angulares"] == 4

    umbrales_max = UmbralesMerodeo(tiempo_permanencia_seg=300.0, sensibilidad_trayectoria="baja")
    assert umbrales_max.tiempo_permanencia_seg == 300.0
    assert umbrales_max.to_dict()["factor_distancia"] == 2.5
    assert umbrales_max.to_dict()["umbral_cambios_angulares"] == 8

    with pytest.raises(ValueError):
        UmbralesMerodeo(tiempo_permanencia_seg=4.0)
    with pytest.raises(ValueError):
        UmbralesMerodeo(tiempo_permanencia_seg=301.0)


def test_us06_permanencia_prolongada_transiciona_verde_amarillo_rojo_y_deduplica() -> None:
    """Valida Verde -> Amarillo -> Rojo por tiempo acumulado y conteo único por episodio."""
    cerco = _crear_cerco_central()
    evaluador = EvaluadorMerodeo(UmbralesMerodeo(tiempo_permanencia_seg=15.0))
    peaton = _crear_peaton_en(0.50, 0.55, track_id=1)

    # Sin peatones -> Verde
    r0 = evaluador.evaluar(cerco, [], timestamp=0.0)
    assert r0.estado_cerco is EstadoCerco.NORMAL
    assert cerco.estado is EstadoCerco.NORMAL
    assert r0.alertas_confirmadas_sesion == 0

    # Ingreso al cerco (t=0) y permanencia en observación (t=10 < 15) -> Amarillo
    r1 = evaluador.evaluar(cerco, [peaton], timestamp=0.0)
    r2 = evaluador.evaluar(cerco, [peaton], timestamp=5.0)
    r3 = evaluador.evaluar(cerco, [peaton], timestamp=10.0)
    assert r1.estado_cerco is EstadoCerco.OBSERVACION
    assert r2.peatones[0].tiempo_estancia_seg == 5.0
    assert r3.peatones[0].tiempo_estancia_seg == 10.0
    assert r3.estado_cerco is EstadoCerco.OBSERVACION
    assert r3.peatones[0].merodeo_confirmado is False
    assert r3.alertas_confirmadas_sesion == 0

    # Supera 15s (t=15.5) -> Rojo y 1 nueva alerta
    r4 = evaluador.evaluar(cerco, [peaton], timestamp=15.5)
    assert r4.estado_cerco is EstadoCerco.ALERTA
    assert cerco.estado is EstadoCerco.ALERTA
    assert r4.peatones[0].tiempo_estancia_seg == 15.5
    assert r4.peatones[0].merodeo_por_tiempo is True
    assert r4.peatones[0].merodeo_confirmado is True
    assert r4.peatones[0].motivo_alerta == MotivoAlertaMerodeo.TIEMPO_PERMANENCIA.value
    assert len(r4.nuevas_alertas) == 1
    assert r4.alertas_confirmadas_sesion == 1

    # Cuadro posterior (t=18.0): sigue en Rojo pero NO duplica contador ni nuevas_alertas
    r5 = evaluador.evaluar(cerco, [peaton], timestamp=18.0)
    assert r5.estado_cerco is EstadoCerco.ALERTA
    assert r5.peatones[0].tiempo_estancia_seg == 18.0
    assert len(r5.nuevas_alertas) == 0
    assert r5.alertas_confirmadas_sesion == 1


def test_us06_trayectoria_recurrente_dispara_alerta_antes_del_umbral_tiempo() -> None:
    """Un peatón con ruta recurrente dispara alerta aunque su tiempo sea menor al umbral."""
    cerco = _crear_cerco_central()
    evaluador = EvaluadorMerodeo(
        UmbralesMerodeo(
            tiempo_permanencia_seg=40.0,
            sensibilidad_trayectoria=NivelSensibilidadTrayectoria.MEDIA,
        )
    )

    # En cerco [0.2..0.8] (ancho 0.60), MEDIA exige D_W > 0.90 y N_angle > 4.
    # Dos ciclos ida y vuelta entre 0.25 y 0.60 => D_W = 1.40 > 0.90 y giros >160° (+2 cada uno).
    recorrido_x = [
        0.25, 0.35, 0.45, 0.55, 0.60,
        0.50, 0.40, 0.30, 0.25,
        0.35, 0.45, 0.55, 0.60,
        0.50, 0.40, 0.30, 0.25,
    ]
    ultimo = None
    for idx, px in enumerate(recorrido_x):
        peaton = _crear_peaton_en(px, 0.55, track_id=2)
        ultimo = evaluador.evaluar(cerco, [peaton], timestamp=idx * 0.5)

    assert ultimo is not None
    assert ultimo.peatones[0].tiempo_estancia_seg == 8.0  # Muy por debajo de 40s
    assert ultimo.peatones[0].merodeo_por_tiempo is False
    assert ultimo.peatones[0].supera_distancia is True
    assert ultimo.peatones[0].supera_angulo is True
    assert ultimo.peatones[0].trayectoria_recurrente is True
    assert ultimo.peatones[0].merodeo_confirmado is True
    assert ultimo.peatones[0].motivo_alerta == MotivoAlertaMerodeo.TRAYECTORIA_RECURRENTE.value
    assert ultimo.estado_cerco is EstadoCerco.ALERTA
    assert ultimo.alertas_confirmadas_sesion == 1


def test_us06_peaton_fuera_del_cerco_es_ignorado_por_point_in_polygon() -> None:
    """Verifica que RF-09 valide membresía en el polígono e ignore peatones externos."""
    cerco = _crear_cerco_central()
    evaluador = EvaluadorMerodeo(UmbralesMerodeo(tiempo_permanencia_seg=10.0))
    externo = _crear_peaton_en(0.05, 0.12, track_id=9)

    r1 = evaluador.evaluar(cerco, [externo], timestamp=0.0)
    r2 = evaluador.evaluar(cerco, [externo], timestamp=12.0)

    assert r1.estado_cerco is EstadoCerco.NORMAL
    assert r2.estado_cerco is EstadoCerco.NORMAL
    assert len(r2.peatones) == 0
    assert evaluador.pistas_activas == 0
    assert r2.alertas_confirmadas_sesion == 0


def test_us06_tolerancia_oclusion_breve_y_purga_al_salir_del_cerco() -> None:
    """Una oclusión breve conserva el temporizador; una ausencia prolongada libera RAM."""
    cerco = _crear_cerco_central()
    evaluador = EvaluadorMerodeo(
        UmbralesMerodeo(tiempo_permanencia_seg=15.0, tolerancia_ausencia_seg=3.0)
    )
    peaton = _crear_peaton_en(0.50, 0.55, track_id=4)

    evaluador.evaluar(cerco, [peaton], timestamp=0.0)
    evaluador.evaluar(cerco, [peaton], timestamp=6.0)
    # Oclusión breve de 1.5s (<= 3.0s)
    r_ocluido = evaluador.evaluar(cerco, [], timestamp=7.5)
    assert r_ocluido.estado_cerco is EstadoCerco.NORMAL
    assert evaluador.pistas_activas == 1  # Retenido en ventana de gracia

    # Reaparición dentro del cerco conserva el acumulado
    r_regreso = evaluador.evaluar(cerco, [peaton], timestamp=8.0)
    assert r_regreso.peatones[0].tiempo_estancia_seg == 8.0

    # Ausencia prolongada (> 3.0s) purga pista de memoria RAM
    evaluador.evaluar(cerco, [], timestamp=12.0)
    assert evaluador.pistas_activas == 0


def test_us06_actualizar_umbrales_en_caliente_reevalua_sin_reiniciar_tiempo() -> None:
    """Ajustar umbrales en sesión aplica inmediatamente sobre el tiempo ya acumulado."""
    cerco = _crear_cerco_central()
    evaluador = EvaluadorMerodeo(UmbralesMerodeo(tiempo_permanencia_seg=25.0))
    peaton = _crear_peaton_en(0.50, 0.55, track_id=5)

    evaluador.evaluar(cerco, [peaton], timestamp=0.0)
    r_previo = evaluador.evaluar(cerco, [peaton], timestamp=10.0)
    assert r_previo.estado_cerco is EstadoCerco.OBSERVACION

    # Reducir umbral a 8s en caliente -> en el siguiente cuadro confirma alerta sin perder 10s
    evaluador.actualizar_umbrales(UmbralesMerodeo(tiempo_permanencia_seg=8.0))
    r_actual = evaluador.evaluar(cerco, [peaton], timestamp=11.0)
    assert r_actual.peatones[0].tiempo_estancia_seg == 11.0
    assert r_actual.estado_cerco is EstadoCerco.ALERTA
    assert r_actual.alertas_confirmadas_sesion == 1


# ===========================================================================
# 3. Integración MotorVisionYMerodeo, WebSocket CP-05 y Frontend Canvas
# ===========================================================================


def test_us06_motor_vision_y_merodeo_orquesta_roi_bytetrack_y_merodeo() -> None:
    """Valida que MotorVisionYMerodeo integre ROI + YOLO + ByteTrack + EvaluadorMerodeo."""
    cerco = _crear_cerco_central()
    estrategia = EstrategiaCercoVirtual(padding_pct=0.10, conf_min=0.35)
    tracker = RastreadorByteTrack()
    evaluador = EvaluadorMerodeo(UmbralesMerodeo(tiempo_permanencia_seg=10.0))

    def _predictor_fijo(subimg: ImagenMemoria, **_kw: Any) -> Sequence[CajaDeteccionCruda]:
        ox, oy = subimg.offset_x, subimg.offset_y
        return [
            CajaDeteccionCruda(
                x1=300.0 - ox,
                y1=190.0 - oy,
                x2=340.0 - ox,
                y2=310.0 - oy,
                confianza=0.91,
                clase_id=0,
            )
        ]

    detector = DetectorYOLOCPU(predictor_fn=_predictor_fijo)
    motor = MotorVisionYMerodeo(estrategia, detector, tracker, evaluador)
    frame = ImagenMemoria(ancho=640, alto=480)

    r1 = motor.procesar_cuadro(frame, cerco, timestamp=0.0)
    r2 = motor.procesar_cuadro(frame, cerco, timestamp=6.0)
    r3 = motor.procesar_cuadro(frame, cerco, timestamp=11.0)

    assert r1.estado_cerco is EstadoCerco.OBSERVACION
    assert r2.estado_cerco is EstadoCerco.OBSERVACION
    assert r3.estado_cerco is EstadoCerco.ALERTA
    assert r3.alertas_confirmadas_sesion == 1

    payload = r3.to_dict()
    assert payload["estado_cerco"] == "rojo"
    assert payload["merodeo"]["alertas_confirmadas"] == 1
    assert payload["detecciones"][0]["track_id"] == 1
    assert payload["detecciones"][0]["tiempo_estancia_seg"] == 11.0
    assert payload["detecciones"][0]["merodeo_confirmado"] is True


def test_us06_websocket_cp05_mide_permanencia_detecta_merodeo_y_reinicia_al_limpiar() -> None:
    """Valida extremo a extremo US-06 en /ws/monitoreo con reloj determinista."""
    reloj_simulado = {"t": 0.0}

    def _predictor_centrado(subimg: Any, **_kw: Any) -> Sequence[CajaDeteccionCruda]:
        h, w = subimg.shape[0], subimg.shape[1]
        cx, cy = w * 0.5, h * 0.55
        return [
            CajaDeteccionCruda(
                x1=cx - 20.0,
                y1=cy - 45.0,
                x2=cx + 20.0,
                y2=cy + 45.0,
                confianza=0.90,
                clase_id=0,
            )
        ]

    detector = DetectorYOLOCPU(predictor_fn=_predictor_centrado)
    token = _crear_token_prueba()
    fake_repo = _FakeRepo(active_token=token)
    client = _crear_cliente_ws(fake_repo, detector, reloj_fn=lambda: reloj_simulado["t"])
    frame_b64 = _generar_png_b64_minimo(640, 480)

    with client.websocket_connect(f"/ws/monitoreo?token={token}") as ws:
        bienvenida = ws.receive_json()
        assert bienvenida["tipo"] == "conexion_establecida"
        assert bienvenida["umbrales_activos"]["tiempo_permanencia_seg"] == 15.0
        assert bienvenida["umbrales_activos"]["sensibilidad_trayectoria"] == "media"

        ws.send_json(
            {
                "tipo": "cerco_actualizado",
                "vertices": [
                    {"x": 0.2, "y": 0.2},
                    {"x": 0.8, "y": 0.2},
                    {"x": 0.8, "y": 0.8},
                    {"x": 0.2, "y": 0.8},
                ],
            }
        )
        assert ws.receive_json()["tipo"] == "cerco_confirmado"

        # Cuadro 1 (t=0s) y Cuadro 2 (t=8s) -> En observación (Amarillo, 0 alertas)
        reloj_simulado["t"] = 0.0
        ws.send_json({"tipo": "procesar_frame", "frame_b64": frame_b64, "ancho": 640, "alto": 480})
        msg1 = ws.receive_json()
        assert msg1["estado_cerco"] == "amarillo"
        assert msg1["metricas"]["alertas"] == 0

        reloj_simulado["t"] = 8.0
        ws.send_json({"tipo": "procesar_frame", "frame_b64": frame_b64, "ancho": 640, "alto": 480})
        msg2 = ws.receive_json()
        assert msg2["estado_cerco"] == "amarillo"
        assert msg2["detecciones"][0]["tiempo_estancia_seg"] == 8.0
        assert msg2["metricas"]["alertas"] == 0

        # Cuadro 3 (t=16s >= 15s) -> Alerta confirmada (Rojo, 1 alerta)
        reloj_simulado["t"] = 16.0
        ws.send_json({"tipo": "procesar_frame", "frame_b64": frame_b64, "ancho": 640, "alto": 480})
        msg3 = ws.receive_json()
        assert msg3["estado_cerco"] == "rojo"
        assert msg3["detecciones"][0]["tiempo_estancia_seg"] == 16.0
        assert msg3["detecciones"][0]["merodeo_confirmado"] is True
        assert msg3["detecciones"][0]["motivo_alerta"] == MotivoAlertaMerodeo.TIEMPO_PERMANENCIA.value
        assert msg3["merodeo"]["alertas_confirmadas"] == 1
        assert msg3["metricas"]["alertas"] == 1

        # Limpiar cerco debe reiniciar temporizadores, pistas y contador de alertas
        ws.send_json({"tipo": "limpiar_cerco"})
        assert ws.receive_json()["tipo"] == "cerco_limpiado"

        ws.send_json({"tipo": "procesar_frame", "frame_b64": frame_b64, "ancho": 640, "alto": 480})
        msg_limpio = ws.receive_json()
        assert msg_limpio["cerco_activo"] is False
        assert msg_limpio["estado_cerco"] == "verde"
        assert msg_limpio["metricas"]["alertas"] == 0


def test_us06_frontend_canvas_muestra_tiempo_estancia_y_etiqueta_merodeo() -> None:
    """Verifica que cerco_canvas.js muestre permanencia/recurrencia sin adelantar US-07."""
    raiz = Path(__file__).resolve().parent.parent.parent
    canvas_js = (raiz / "frontend" / "js" / "components" / "cerco_canvas.js").read_text(
        encoding="utf-8"
    )
    html = (raiz / "frontend" / "monitoreo.html").read_text(encoding="utf-8")

    assert "det.tiempo_estancia_seg" in canvas_js
    assert "det.merodeo_confirmado" in canvas_js
    assert "det.trayectoria_recurrente" in canvas_js
    assert 'id="aplicar-umbrales" disabled' in html
