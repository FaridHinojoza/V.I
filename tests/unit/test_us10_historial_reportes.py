"""Pruebas unitarias e integrales para la Historia de Usuario 10 (US-10 / RF-16 / CP-08).

Verifica conforme a Requisitos_Sistema_VI V 1.2 y Figuras 14 y 15:
1. Filtrado de alertas por motivo en `GET /api/alertas?motivo=...` con aislamiento por `usuario_id`.
2. Exportación descargable `.json` y `.csv` en `GET /api/reportes/exportar` (RF-16 / CP-08),
   rechazo `401` sin sesión, rechazo `400` ante formato no soportado y cero fuga entre cuentas.
3. Ruta `GET /historial` y contrato estructural de Pantalla 7 (Figuras 14 y 15) más
   navegación habilitada en las tres pestañas principales.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from typing import Any, Optional
import uuid

from bson import ObjectId
from fastapi.testclient import TestClient
import jwt

from backend.app.application.exportador_reportes import ExportadorReportes
from backend.app.application.gestor_sesion import GestorSesionUnica
from backend.app.application.servicio_alertas import ServicioAlertas
from backend.app.core.config import Settings
from backend.app.main import create_app

_TEST_JWT_SECRET = "9f4b2c8e1a7d6f035b9e2c4a8d1f7036e5b9c2a4d8f1036e9b2c5a8d1f407362"


class _FakeRepoHistorial:
    """Repositorio en memoria con datos multiusuario en `alertas` y `evaluaciones`."""

    def __init__(self, token_u1: str, token_u2: str) -> None:
        self.uid1 = ObjectId()
        self.uid2 = ObjectId()
        self.users: dict[str, dict[str, Any]] = {
            "vi": {
                "_id": self.uid1,
                "usuario": "vi",
                "correo": "op1@espe.edu.ec",
                "token_sesion_unica": token_u1,
            },
            "operador2": {
                "_id": self.uid2,
                "usuario": "operador2",
                "correo": "op2@espe.edu.ec",
                "token_sesion_unica": token_u2,
            },
        }
        base = datetime(2026, 12, 2, 18, 0, 0, tzinfo=timezone.utc)
        self.alertas: list[dict[str, Any]] = [
            {
                "_id": ObjectId(),
                "usuario_id": self.uid1,
                "track_id": 4,
                "motivo_alerta": "Trayectoria recurrente",
                "tiempo_estancia_seg": 18.5,
                "captura_jpg": "data:image/jpeg;base64,/9j/4AAQ",
                "fecha_evento": base + timedelta(minutes=21),
            },
            {
                "_id": ObjectId(),
                "usuario_id": self.uid1,
                "track_id": 2,
                "motivo_alerta": "Exceso de tiempo de permanencia",
                "tiempo_estancia_seg": 16.0,
                "captura_jpg": "data:image/jpeg;base64,/9j/4AAQ",
                "fecha_evento": base + timedelta(minutes=14),
            },
            {
                "_id": ObjectId(),
                "usuario_id": self.uid2,
                "track_id": 9,
                "motivo_alerta": "Exceso de tiempo de permanencia",
                "tiempo_estancia_seg": 25.0,
                "captura_jpg": "data:image/jpeg;base64,/9j/4AAQ",
                "fecha_evento": base + timedelta(minutes=30),
            },
        ]
        self.evaluaciones: list[dict[str, Any]] = [
            {
                "_id": ObjectId(),
                "usuario_id": self.uid1,
                "nombre_video": "secuencia_campus_espe_01.mp4",
                "porcentaje_area_cerco": 38.5,
                "fps_con_cerco": 31.8,
                "fps_escena_completa": 16.4,
                "inferencia_ms_con_cerco": 12.6,
                "inferencia_ms_escena_completa": 29.8,
                "cpu_pct_con_cerco": 41.2,
                "cpu_pct_escena_completa": 78.6,
                "ram_mb_con_cerco": 675.0,
                "ram_mb_escena_completa": 940.0,
                "gpu_pct_con_cerco": 0.0,
                "gpu_pct_escena_completa": 0.0,
                "ancho_banda_kbs_con_cerco": 395.0,
                "ancho_banda_kbs_escena_completa": 640.0,
                "detecciones_con_cerco": 4,
                "detecciones_escena_completa": 9,
                "alertas_con_cerco": 2,
                "alertas_escena_completa": 2,
                "cuadros_procesados": 60,
                "ground_truth": {"formato_exportacion": "json"},
                "fecha_evaluacion": base,
            }
        ]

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

    def consultarAlertas(
        self,
        filtro_motivo: Optional[str] = None,
        *,
        filtroMotivo: Optional[str] = None,
        usuario_id: Optional[ObjectId] = None,
    ) -> list[dict[str, Any]]:
        motivo = filtro_motivo if filtro_motivo is not None else filtroMotivo
        res = []
        for doc in self.alertas:
            if usuario_id is not None and doc.get("usuario_id") != usuario_id:
                continue
            if motivo and doc.get("motivo_alerta") != motivo:
                continue
            res.append(dict(doc))
        res.sort(key=lambda item: item["fecha_evento"], reverse=True)
        return res

    def consultarEvaluaciones(
        self,
        *,
        usuario_id: Optional[ObjectId] = None,
    ) -> list[dict[str, Any]]:
        return [
            dict(d)
            for d in self.evaluaciones
            if usuario_id is None or d.get("usuario_id") == usuario_id
        ]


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


def _crear_cliente(repo: _FakeRepoHistorial) -> TestClient:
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
    gestor = GestorSesionUnica(repositorio=repo, settings=settings)  # type: ignore[arg-type]
    app = create_app(settings=settings, repositorio=repo, gestor=gestor)  # type: ignore[arg-type]
    app.state.servicio_alertas = ServicioAlertas(repositorio=repo)  # type: ignore[arg-type]
    app.state.exportador_reportes = ExportadorReportes(repositorio=repo)  # type: ignore[arg-type]
    return TestClient(app)


def test_us10_cp08_filtrado_alertas_y_exportacion_json_csv_aislada() -> None:
    """Valida CP-08: filtrado por motivo, descarga .json/.csv y aislamiento multiusuario."""
    t1 = _crear_token("vi")
    t2 = _crear_token("operador2")
    repo = _FakeRepoHistorial(token_u1=t1, token_u2=t2)
    client = _crear_cliente(repo)

    # 1. Sin autenticación -> 401
    assert client.get("/api/reportes/exportar").status_code == 401

    # 2. Formato no soportado -> 400
    res_bad = client.get(
        "/api/reportes/exportar?formato=xml",
        headers={"Authorization": f"Bearer {t1}"},
    )
    assert res_bad.status_code == 400

    # 3. Filtrado por motivo en GET /api/alertas (RF-16)
    res_rec = client.get(
        "/api/alertas?motivo=Trayectoria%20recurrente",
        headers={"Authorization": f"Bearer {t1}"},
    )
    assert res_rec.status_code == 200
    assert res_rec.json()["total"] == 1
    assert res_rec.json()["alertas"][0]["track_id"] == 4

    # 4. Exportación JSON filtrada para usuario 1
    res_json = client.get(
        "/api/reportes/exportar?formato=json&motivo=Trayectoria%20recurrente",
        headers={"Authorization": f"Bearer {t1}"},
    )
    assert res_json.status_code == 200
    assert "attachment" in res_json.headers["content-disposition"]
    assert ".json" in res_json.headers["content-disposition"]
    paquete = json.loads(res_json.text)
    assert paquete["usuario"] == "vi"
    assert paquete["filtro_motivo"] == "Recorrido repetitivo"
    assert paquete["resumen"]["total_alertas"] == 1
    assert paquete["resumen"]["total_evaluaciones"] == 1
    alerta_exp = paquete["alertas"][0]
    assert alerta_exp["motivo_alerta"] == "Recorrido repetitivo"
    assert "duracion_en_zona_segundos" in alerta_exp
    for campo_oculto in ("id", "usuario_id", "track_id", "fecha_evento", "captura_jpg"):
        assert campo_oculto not in alerta_exp
    assert "id" not in paquete["evaluaciones"][0]
    assert "usuario_id" not in paquete["evaluaciones"][0]

    # 5. Exportación CSV completa para usuario 1 (2 alertas propias, sin alerta de u2)
    res_csv = client.get(
        "/api/reportes/exportar?formato=csv",
        headers={"Authorization": f"Bearer {t1}"},
    )
    assert res_csv.status_code == 200
    assert "text/csv" in res_csv.headers["content-type"]
    assert ".csv" in res_csv.headers["content-disposition"]
    assert "Recorrido repetitivo" in res_csv.text
    assert "Tiempo en zona excedido" in res_csv.text
    primera_linea_csv = res_csv.text.lstrip("\ufeff").splitlines()[0]
    assert "track_id" not in primera_linea_csv
    assert not primera_linea_csv.startswith("id,")
    assert "Duración en zona (segundos)" in primera_linea_csv
    assert "id09" not in res_csv.text

    # 6. Exportación Excel (.xlsx) formateado para usuario 1
    res_xlsx = client.get(
        "/api/reportes/exportar?formato=xlsx",
        headers={"Authorization": f"Bearer {t1}"},
    )
    assert res_xlsx.status_code == 200
    assert "spreadsheetml.sheet" in res_xlsx.headers["content-type"]
    assert ".xlsx" in res_xlsx.headers["content-disposition"]
    assert res_xlsx.content.startswith(b"PK")

    # 7. Aislamiento multiusuario: usuario 2 exporta solo su alerta y omite evaluaciones al no tener
    res_u2 = client.get(
        "/api/reportes/exportar?formato=json",
        headers={"Authorization": f"Bearer {t2}"},
    )
    assert res_u2.status_code == 200
    paq_u2 = json.loads(res_u2.text)
    assert paq_u2["resumen"]["total_alertas"] == 1
    assert "evaluaciones" not in paq_u2
    assert "total_evaluaciones" not in paq_u2["resumen"]
    assert paq_u2["alertas"][0]["motivo_alerta"] == "Tiempo en zona excedido"


def test_us10_vista_historial_y_wireframes_figuras_14_y_15() -> None:
    """Verifica GET /historial, contrato de Figuras 14-15 y navegación completa en 3 pestañas."""
    t1 = _crear_token("vi")
    t2 = _crear_token("operador2")
    client = _crear_cliente(_FakeRepoHistorial(token_u1=t1, token_u2=t2))

    res_page = client.get("/historial")
    assert res_page.status_code == 200
    assert "HISTORIAL DE ALERTAS DE MERODEO" in res_page.text

    raiz = Path(__file__).resolve().parent.parent.parent
    html = (raiz / "frontend" / "historial.html").read_text(encoding="utf-8")
    js = (raiz / "frontend" / "js" / "historial.js").read_text(encoding="utf-8")
    mon_html = (raiz / "frontend" / "monitoreo.html").read_text(encoding="utf-8")
    eval_html = (raiz / "frontend" / "evaluacion.html").read_text(encoding="utf-8")

    # Figuras 14 y 15
    assert "Filtrar por motivo:" in html
    assert 'id="filtro-fecha"' in html
    assert 'id="btn-limpiar-filtros"' in html
    assert "Exportar Excel" in html
    assert 'id="btn-exportar-excel"' in html
    assert "HISTORIAL DE ALERTAS DE MERODEO" in html
    assert "EVIDENCIA FOTOGRÁFICA" in html
    assert "Ninguna alerta seleccionada" in html
    assert "Detalle del Evento Seleccionado" in html
    assert "AMPLIAR CAPTURA" in html
    assert "VISOR DE EVIDENCIA FOTOGRÁFICA" in html
    assert "/api/reportes/exportar?formato=" in js

    # Las 3 pestañas habilitadas en Monitoreo, Evaluación e Historial
    assert 'id="tab-historial"' in mon_html
    assert 'id="tab-historial"' in eval_html
    assert 'id="tab-monitoreo"' in html
    assert 'id="tab-evaluacion"' in html


def test_us10_generador_xlsx_ooxml_valido_escape_y_vacio() -> None:
    """Valida que generar_excel_alertas produzca OOXML válido con escape XML y soporte lista vacía."""
    import io
    import xml.etree.ElementTree as ET
    import zipfile

    from backend.app.application.generador_xlsx import generar_excel_alertas

    for paquete, texto_esperado in [
        (
            {
                "usuario": "vi_test<&>",
                "fecha_exportacion": "2026-12-14 00:00:00",
                "filtro_motivo": "Todos los eventos",
                "alertas": [],
            },
            "Sin alertas registradas",
        ),
        (
            {
                "usuario": "vi",
                "fecha_exportacion": "2026-12-14 00:00:00",
                "filtro_motivo": "Tiempo en zona excedido",
                "alertas": [
                    {
                        "fecha": "14/12/2026",
                        "hora": "00:01:02",
                        "motivo_alerta": "Tiempo <excedido> & alerta",
                        "duracion_en_zona_segundos": 18.5,
                        "nombre_archivo": "alerta_20261214.jpg",
                    }
                ],
            },
            "alerta_20261214.jpg",
        ),
    ]:
        data = generar_excel_alertas(paquete)
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            nombres = set(zf.namelist())
            assert {
                "[Content_Types].xml",
                "_rels/.rels",
                "xl/workbook.xml",
                "xl/_rels/workbook.xml.rels",
                "xl/styles.xml",
                "xl/worksheets/sheet1.xml",
            }.issubset(nombres)
            for xml_name in nombres:
                ET.fromstring(zf.read(xml_name))
            sheet_txt = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
            assert texto_esperado in sheet_txt


def test_us10_verificar_sesion_expone_fecha_creacion_desde_object_id() -> None:
    """Valida que /api/auth/verificar retorne fecha_creacion en ISO-8601 UTC desde _id."""
    tok1 = _crear_token("vi")
    tok2 = _crear_token("operador2")
    repo = _FakeRepoHistorial(tok1, tok2)
    esperada = datetime(2026, 12, 11, 15, 30, 0, tzinfo=timezone.utc)
    repo.users["vi"]["_id"] = ObjectId.from_datetime(esperada)
    repo.users["operador2"]["_id"] = "id_sin_timestamp"

    client = _crear_cliente(repo)
    res_ok = client.get("/api/auth/verificar", headers={"Authorization": f"Bearer {tok1}"})
    assert res_ok.status_code == 200
    body_ok = res_ok.json()
    assert body_ok["valido"] is True
    assert body_ok["fecha_creacion"] == esperada.isoformat()

    res_none = client.get("/api/auth/verificar", headers={"Authorization": f"Bearer {tok2}"})
    assert res_none.status_code == 200
    assert res_none.json()["fecha_creacion"] is None


def test_us10_calendario_valida_rango_sin_futuras_ni_anteriores_a_cuenta() -> None:
    """Verifica el contrato de validación min/max del selector de fecha en Pantalla 7."""
    root = Path(__file__).resolve().parents[2]
    picker_js = (root / "frontend" / "js" / "components" / "calendario_picker.js").read_text(
        encoding="utf-8"
    )
    historial_js = (root / "frontend" / "js" / "historial.js").read_text(encoding="utf-8")

    assert "establecerFechaMinima" in picker_js
    assert "motivoDeshabilitada" in picker_js
    assert "cal-day-disabled" in picker_js
    assert "data.fecha_creacion" in historial_js
    assert "calendarioCtrl.establecerFechaMinima" in historial_js


