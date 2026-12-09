"""FastAPI application factory, lifespan seeding, security headers, and routes for Sistema V.I."""

from __future__ import annotations

from contextlib import asynccontextmanager
import logging
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from backend.app.api.routes_alertas import router as alertas_router
from backend.app.api.routes_auth import router as auth_router
from backend.app.api.routes_evaluacion import router as evaluacion_router
from backend.app.api.routes_reportes import router as reportes_router
from backend.app.api.routes_ws_monitoreo import router as monitoreo_router
from backend.app.api.schemas import HealthResponse
from backend.app.application.gestor_sesion import GestorSesionUnica
from backend.app.application.servicio_alertas import ServicioAlertas
from backend.app.core.config import Settings, get_settings
from backend.app.infrastructure.repositorio_mongodb import RepositorioMongoDB

# --- Rutas estáticas y política de seguridad de contenido (CSP) ---
FRONTEND_DIR = Path(__file__).resolve().parent.parent.parent / "frontend"

_CSP_POLICY = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self'; "
    "img-src 'self' data:; "
    "connect-src 'self'; "
    "frame-ancestors 'none'"
)

_CSP_POLICY_EVALUACION = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self'; "
    "img-src 'self' data:; "
    "media-src 'self' blob:; "
    "connect-src 'self'; "
    "frame-ancestors 'none'"
)


# --- Utilidades internas de logging y entrega de vistas HTML ---
def _configure_logging(log_level: str) -> None:
    level = getattr(logging, log_level.upper(), logging.INFO)
    root_logger = logging.getLogger()
    if not root_logger.handlers:
        logging.basicConfig(
            level=level,
            format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        )
    else:
        root_logger.setLevel(level)


def _serve_html_page(filename: str) -> Response:
    target = FRONTEND_DIR / filename
    if target.is_file():
        return FileResponse(target, media_type="text/html; charset=utf-8")
    return JSONResponse(
        status_code=404,
        content={"detail": f"Vista '{filename}' aún no disponible."},
    )


# --- Fábrica principal de la aplicación FastAPI ---
def create_app(
    settings: Optional[Settings] = None,
    repositorio: Optional[RepositorioMongoDB] = None,
    gestor: Optional[GestorSesionUnica] = None,
) -> FastAPI:
    """Create and configure the Sistema V.I FastAPI application."""

    # Ciclo de vida (arranque y apagado): valida secretos, conecta MongoDB y crea servicios compartidos
    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI):
        active_settings = settings if settings is not None else get_settings()
        _configure_logging(active_settings.log_level)
        active_settings.validate_jwt_secret()

        owns_repo = repositorio is None
        if repositorio is None:
            active_repo = RepositorioMongoDB(
                uri_conexion=active_settings.mongo_uri,
                db_name=active_settings.mongo_db_name,
                default_username=active_settings.default_username,
                default_email=active_settings.default_email,
                default_password=active_settings.default_password,
                bcrypt_rounds=active_settings.bcrypt_rounds,
            )
            if not active_repo.esperar_conexion(max_retries=10, delay_seconds=1.0):
                active_repo.close()
                raise RuntimeError(
                    "No se pudo establecer conexión con MongoDB local."
                )
        else:
            active_repo = repositorio

        active_repo.inicializarCuentaUnica()
        active_gestor = (
            gestor
            if gestor is not None
            else GestorSesionUnica(
                repositorio=active_repo, settings=active_settings
            )
        )

        fastapi_app.state.settings = active_settings
        fastapi_app.state.repositorio = active_repo
        fastapi_app.state.gestor_sesion = active_gestor
        fastapi_app.state.servicio_alertas = ServicioAlertas(repositorio=active_repo)

        try:
            yield
        finally:
            if owns_repo:
                active_repo.close()

    fastapi_app = FastAPI(
        title="Sistema V.I — Control de Acceso y Monitoreo",
        version="1.0.0",
        lifespan=lifespan,
    )
    if settings is not None:
        fastapi_app.state.settings = settings
    if repositorio is not None:
        fastapi_app.state.repositorio = repositorio
    if gestor is not None:
        fastapi_app.state.gestor_sesion = gestor

    # Middleware HTTP: inyecta cabeceras de seguridad (CSP, X-Frame-Options, no-store en auth)
    @fastapi_app.middleware("http")
    async def security_headers_middleware(request: Request, call_next) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Content-Security-Policy"] = (
            _CSP_POLICY_EVALUACION
            if request.url.path == "/evaluacion"
            else _CSP_POLICY
        )
        response.headers["Permissions-Policy"] = (
            "camera=(self), microphone=(), geolocation=()"
        )
        if request.url.path.startswith("/api/auth"):
            response.headers["Cache-Control"] = "no-store"
        return response

    # Manejador de errores de validación: sanitiza la respuesta 422 sin exponer detalles internos
    @fastapi_app.exception_handler(RequestValidationError)
    async def sanitized_validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        sanitized_errors = [
            {
                "loc": list(err.get("loc", ())),
                "msg": str(err.get("msg", "Entrada inválida.")),
                "type": str(err.get("type", "value_error")),
            }
            for err in exc.errors()
        ]
        return JSONResponse(status_code=422, content={"detail": sanitized_errors})

    # Registro de routers de la API (autenticación, alertas y WebSocket de monitoreo)
    fastapi_app.include_router(auth_router)
    fastapi_app.include_router(alertas_router)
    fastapi_app.include_router(evaluacion_router)
    fastapi_app.include_router(reportes_router)
    fastapi_app.include_router(monitoreo_router)

    # Endpoint de salud y rutas de vistas HTML + archivos estáticos del frontend
    @fastapi_app.get("/api/health", response_model=HealthResponse, tags=["Sistema"])
    def health_check() -> HealthResponse:
        return HealthResponse(status="ok")

    @fastapi_app.get("/", include_in_schema=False)
    def page_root() -> Response:
        return _serve_html_page("login.html")

    @fastapi_app.get("/login", include_in_schema=False)
    def page_login() -> Response:
        return _serve_html_page("login.html")

    @fastapi_app.get("/recuperar", include_in_schema=False)
    def page_recuperar() -> Response:
        return _serve_html_page("recuperar.html")

    @fastapi_app.get("/registro", include_in_schema=False)
    def page_registro() -> Response:
        return _serve_html_page("registro.html")

    @fastapi_app.get("/monitoreo", include_in_schema=False)
    def page_monitoreo() -> Response:
        return _serve_html_page("monitoreo.html")

    @fastapi_app.get("/evaluacion", include_in_schema=False)
    def page_evaluacion() -> Response:
        return _serve_html_page("evaluacion.html")

    @fastapi_app.get("/historial", include_in_schema=False)
    def page_historial() -> Response:
        return _serve_html_page("historial.html")

    fastapi_app.mount(
        "/static",
        StaticFiles(directory=str(FRONTEND_DIR), check_dir=False),
        name="static",
    )

    return fastapi_app


app = create_app()
