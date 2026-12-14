"""Analizador de trayectorias recurrentes por track_id según Zhang et al. (2023) (US-06 / RF-09).

Implementa el criterio discriminante de trayectoria del Algoritmo 2 y Sección 3.5 de
Zhang et al. (2023) ("Research and Application of Loitering Detection Based on Deep Learning",
IEEE DSA, pp. 339-346), adaptado sobre CPU y RAM al interior del cerco virtual dinámico:

1. Filtrado espacial (deadband) de paso mínimo (`dist_min_paso`):
   Elimina micro-oscilaciones (jitter) de cajas YOLO en peatones inmóviles para evitar que el
   ruido subpíxel infle artificialmente la distancia acumulada o el conteo angular.
2. Distancia acumulada por ejes (Ec. 8 y 9 de Zhang et al.):
   Acumula el desplazamiento absoluto horizontal (`D_W`) y vertical (`D_H`) y los compara
   contra umbrales proporcionales a las dimensiones del bounding box del cerco virtual activo
   (`D_th_W = factor_distancia * ancho_cerco`, `D_th_H = factor_distancia * alto_cerco`).
3. Puntuación ponderada de cambios angulares (Ec. 10 y Algoritmo 2 de Zhang et al.):
   Compara mediante producto escalar el vector de dirección actual (`curr_direction`) frente a
   la dirección inicial (`first_direction`):
   - Giro > 160° (`cos(theta) < cos(160°)`): suma +2 a `puntaje_angular` (`N_angle`).
   - Giro > 90°  (`cos(theta) < cos(90°)`):  suma +1 a `puntaje_angular` (`N_angle`).
4. Regla combinada anti-falsos positivos (Zhang et al., pág. 345):
   Una trayectoria se declara recurrente únicamente cuando supera SIMULTÁNEAMENTE el umbral
   de distancia acumulada (`D_W > D_th_W` o `D_H > D_th_H`) Y el umbral de cambios angulares
   (`N_angle > umbral_cambios_angulares`).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import math
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple, Union

# Constantes trigonométricas de Zhang et al. (2023) con tolerancia flotante defensiva.
# Por qué se resta 1e-9: en IEEE-754 `math.cos(math.radians(90.0))` es ~6.12e-17 (> 0),
# por lo que un giro ortogonal exacto de 90° (cos = 0.0) daría falso positivo en `< cos(90°)`.
_TOLERANCIA_COS = 1e-9
_COS_90 = -_TOLERANCIA_COS
_COS_160 = math.cos(math.radians(160.0)) - _TOLERANCIA_COS
_DIM_REF_MIN = 0.05


# --- Niveles de sensibilidad y perfiles de Zhang et al. (2023) (Baja / Media / Alta) ---
class NivelSensibilidadTrayectoria(str, Enum):
    """Niveles de sensibilidad configurables para trayectoria recurrente (US-06 / RF-09).

    Corresponde directamente al deslizador de la interfaz web (`1 = Baja`, `2 = Media`, `3 = Alta`)
    mapeado a presets calibrados del criterio de Zhang et al. (2023).
    """

    BAJA = "baja"
    MEDIA = "media"
    ALTA = "alta"

    @classmethod
    def desde_valor(
        cls,
        valor: Union[str, int, NivelSensibilidadTrayectoria],
    ) -> NivelSensibilidadTrayectoria:
        """Normaliza un valor textual o entero del deslizador al enum oficial.

        Args:
            valor: Instancia del enum, entero (1, 2, 3) o cadena ('baja', 'media', 'alta').

        Returns:
            Instancia válida de `NivelSensibilidadTrayectoria`.

        Raises:
            ValueError: Si el valor suministrado no corresponde a un nivel válido.
        """
        if isinstance(valor, cls):
            return valor
        if isinstance(valor, bool):
            raise ValueError(f"Sensibilidad de trayectoria inválida: {valor!r}")
        if isinstance(valor, int):
            mapa_int = {1: cls.BAJA, 2: cls.MEDIA, 3: cls.ALTA}
            if valor in mapa_int:
                return mapa_int[valor]
            raise ValueError(
                f"El nivel numérico de sensibilidad debe ser 1 (Baja), 2 (Media) o 3 (Alta); se recibió {valor}."
            )
        if isinstance(valor, str):
            limpio = valor.strip().lower()
            mapa_str = {
                "1": cls.BAJA,
                "baja": cls.BAJA,
                "2": cls.MEDIA,
                "media": cls.MEDIA,
                "3": cls.ALTA,
                "alta": cls.ALTA,
            }
            if limpio in mapa_str:
                return mapa_str[limpio]
        raise ValueError(f"Sensibilidad de trayectoria inválida: {valor!r}")

    @property
    def nivel_entero(self) -> int:
        """Retorna el código entero (1, 2 o 3) equivalente para el deslizador web."""
        return {self.BAJA: 1, self.MEDIA: 2, self.ALTA: 3}[self]


@dataclass(frozen=True)
class ParametrosTrayectoriaRecurrente:
    """Hiperparámetros del criterio de Zhang et al. (2023) en coordenadas normalizadas.

    Attributes:
        factor_distancia: Multiplicador sobre el ancho y alto del cerco virtual (`1.5..3.0` en Zhang).
        umbral_cambios_angulares: Umbral `N_threshold_angle` de cambios de dirección (`4` en Zhang).
        dist_min_paso: Distancia euclidiana mínima normalizada para aceptar un paso (anti-jitter).
    """

    factor_distancia: float = 1.5
    umbral_cambios_angulares: int = 4
    dist_min_paso: float = 0.008


# Por qué se mapean tres presets sobre el deslizador Baja / Media / Alta (Figura 12):
# Conserva la simplicidad operativa de 2 deslizadores en el frontend mientras aplica los
# parámetros exactos de Zhang et al. (2023) en MEDIA (1.5x, N_angle > 4), un perfil más
# estricto en BAJA (2.5x, N_angle > 8) y detección temprana en ALTA (1.0x, N_angle > 2).
PERFILES_SENSIBILIDAD_TRAYECTORIA: Mapping[
    NivelSensibilidadTrayectoria, ParametrosTrayectoriaRecurrente
] = {
    NivelSensibilidadTrayectoria.ALTA: ParametrosTrayectoriaRecurrente(
        factor_distancia=1.0,
        umbral_cambios_angulares=2,
        dist_min_paso=0.008,
    ),
    NivelSensibilidadTrayectoria.MEDIA: ParametrosTrayectoriaRecurrente(
        factor_distancia=1.5,
        umbral_cambios_angulares=4,
        dist_min_paso=0.008,
    ),
    NivelSensibilidadTrayectoria.BAJA: ParametrosTrayectoriaRecurrente(
        factor_distancia=2.5,
        umbral_cambios_angulares=8,
        dist_min_paso=0.010,
    ),
}


# --- Resultado inmutable del análisis de trayectoria según Zhang et al. (2023) ---
@dataclass(frozen=True)
class ResultadoTrayectoria:
    """Resumen inmutable de distancia acumulada y cambios angulares de un peatón en el cerco.

    Attributes:
        puntos_filtrados: Total de muestras espacialmente significativas retenidas tras deadband.
        distancia_acumulada_w: Desplazamiento horizontal acumulado (`D_W`) en escala normalizada.
        distancia_acumulada_h: Desplazamiento vertical acumulado (`D_H`) en escala normalizada.
        umbral_distancia_w: Umbral activo `D_threshold_W = factor_distancia * ancho_ref`.
        umbral_distancia_h: Umbral activo `D_threshold_H = factor_distancia * alto_ref`.
        puntaje_angular: Puntuación acumulada `N_angle` (>90°: +1, >160°: +2).
        supera_distancia: True si `D_W > umbral_distancia_w` o `D_H > umbral_distancia_h`.
        supera_angulo: True si `puntaje_angular > umbral_cambios_angulares`.
        es_recurrente: True si cumple simultáneamente `supera_distancia` y `supera_angulo`.
    """

    puntos_filtrados: int = 0
    distancia_acumulada_w: float = 0.0
    distancia_acumulada_h: float = 0.0
    umbral_distancia_w: float = 0.0
    umbral_distancia_h: float = 0.0
    puntaje_angular: int = 0
    supera_distancia: bool = False
    supera_angulo: bool = False
    es_recurrente: bool = False

    def to_dict(self) -> dict[str, Any]:
        """Serializa las métricas de trayectoria de Zhang al contrato JSON de telemetría."""
        return {
            "puntos_filtrados": int(self.puntos_filtrados),
            "distancia_acumulada_w": round(float(self.distancia_acumulada_w), 4),
            "distancia_acumulada_h": round(float(self.distancia_acumulada_h), 4),
            "umbral_distancia_w": round(float(self.umbral_distancia_w), 4),
            "umbral_distancia_h": round(float(self.umbral_distancia_h), 4),
            "puntaje_angular": int(self.puntaje_angular),
            "supera_distancia": bool(self.supera_distancia),
            "supera_angulo": bool(self.supera_angulo),
            "es_recurrente": bool(self.es_recurrente),
        }


# --- Estado interno en RAM por track_id y funciones geométricas puras de Zhang ---
class _EstadoPistaZhang:
    """Acumuladores en memoria RAM para una pista activa bajo el Algoritmo 2 de Zhang."""

    def __init__(self, punto_inicial: Tuple[float, float]) -> None:
        self.ultimo_punto: Tuple[float, float] = punto_inicial
        self.first_direction: Optional[Tuple[float, float]] = None
        self.distancia_w: float = 0.0
        self.distancia_h: float = 0.0
        self.puntaje_angular: int = 0
        self.puntos_filtrados: int = 1


def _normalizar_punto(punto: Tuple[float, float]) -> Tuple[float, float]:
    """Acota y redondea una coordenada normalizada `(x, y)` al intervalo `[0.0, 1.0]`."""
    px = max(0.0, min(1.0, float(punto[0])))
    py = max(0.0, min(1.0, float(punto[1])))
    return (round(px, 6), round(py, 6))


def _calcular_incremento_angular(
    curr_dir: Tuple[float, float],
    first_dir: Tuple[float, float],
) -> int:
    """Calcula el incremento de `N_angle` según las reglas de 90° y 160° de Zhang et al. (2023).

    Args:
        curr_dir: Vector unitario de dirección del desplazamiento actual.
        first_dir: Vector unitario de dirección del primer paso significativo de la pista.

    Returns:
        `2` si el ángulo excede 160°, `1` si excede 90°, o `0` en caso contrario.
    """
    cos_theta = (curr_dir[0] * first_dir[0]) + (curr_dir[1] * first_dir[1])
    cos_theta = max(-1.0, min(1.0, cos_theta))
    if cos_theta < _COS_160:
        return 2
    if cos_theta < _COS_90:
        return 1
    return 0


def _evaluar_estado_zhang(
    estado: _EstadoPistaZhang,
    parametros: ParametrosTrayectoriaRecurrente,
    ancho_ref: float,
    alto_ref: float,
) -> ResultadoTrayectoria:
    """Evalúa los acumuladores de Zhang frente a los umbrales del cerco y sensibilidad activa.

    Por qué se usa la regla combinada `supera_distancia AND supera_angulo`:
    Conforme a Zhang et al. (2023, Sec. 3.5, pág. 345), exigir simultáneamente distancia
    recorrida y cambios angulares elimina falsos positivos tanto en peatones que cruzan
    en línea recta (alta distancia, 0 giros) como en sujetos casi inmóviles con giros
    posturales locales (ángulos altos, distancia insuficiente).

    Args:
        estado: Acumuladores vigentes de la pista en memoria.
        parametros: Perfil de sensibilidad activo (`factor_distancia`, `umbral_cambios_angulares`).
        ancho_ref: Ancho normalizado del bounding box del cerco virtual activo.
        alto_ref: Alto normalizado del bounding box del cerco virtual activo.

    Returns:
        Instancia inmutable `ResultadoTrayectoria` con el veredicto de recurrencia.
    """
    umbral_w = parametros.factor_distancia * max(_DIM_REF_MIN, float(ancho_ref))
    umbral_h = parametros.factor_distancia * max(_DIM_REF_MIN, float(alto_ref))
    supera_distancia = (estado.distancia_w > umbral_w) or (estado.distancia_h > umbral_h)
    supera_angulo = estado.puntaje_angular > parametros.umbral_cambios_angulares
    es_recurrente = bool(supera_distancia and supera_angulo)

    return ResultadoTrayectoria(
        puntos_filtrados=estado.puntos_filtrados,
        distancia_acumulada_w=round(estado.distancia_w, 6),
        distancia_acumulada_h=round(estado.distancia_h, 6),
        umbral_distancia_w=round(umbral_w, 6),
        umbral_distancia_h=round(umbral_h, 6),
        puntaje_angular=estado.puntaje_angular,
        supera_distancia=supera_distancia,
        supera_angulo=supera_angulo,
        es_recurrente=es_recurrente,
    )


def _actualizar_estado_con_punto(
    estado: _EstadoPistaZhang,
    punto_norm: Tuple[float, float],
    dist_min_paso: float,
) -> None:
    """Aplica deadband anti-jitter y actualiza `D_W`, `D_H` y `N_angle` en el estado de pista."""
    dx = punto_norm[0] - estado.ultimo_punto[0]
    dy = punto_norm[1] - estado.ultimo_punto[1]
    norma = math.hypot(dx, dy)
    if norma < dist_min_paso:
        return

    estado.distancia_w += abs(dx)
    estado.distancia_h += abs(dy)
    curr_dir = (dx / norma, dy / norma)

    if estado.first_direction is None:
        estado.first_direction = curr_dir
    else:
        estado.puntaje_angular += _calcular_incremento_angular(curr_dir, estado.first_direction)

    estado.ultimo_punto = punto_norm
    estado.puntos_filtrados += 1


# --- Gestor con estado en RAM de acumuladores de Zhang por track_id ---
class AnalizadorTrayectoriaRecurrente:
    """Gestiona acumuladores de Zhang et al. (2023) en RAM por `track_id` (US-06 / RF-09).

    Opera con complejidad O(1) en tiempo y memoria por peatón (sin colas largas en RAM,
    cumpliendo RNF-01) y permite actualizar la sensibilidad en caliente sin descartar
    la distancia ni el puntaje angular acumulados en la sesión.
    """

    def __init__(
        self,
        sensibilidad: NivelSensibilidadTrayectoria = NivelSensibilidadTrayectoria.MEDIA,
        parametros_personalizados: Optional[ParametrosTrayectoriaRecurrente] = None,
    ) -> None:
        """Inicializa el analizador aislado para una sesión o corrida experimental.

        Args:
            sensibilidad: Nivel inicial ('baja', 'media' o 'alta').
            parametros_personalizados: Perfil opcional para pruebas o calibración fina.
        """
        self._sensibilidad = NivelSensibilidadTrayectoria.desde_valor(sensibilidad)
        self._parametros_custom = parametros_personalizados
        self._estados: Dict[int, _EstadoPistaZhang] = {}

    @property
    def sensibilidad(self) -> NivelSensibilidadTrayectoria:
        """Nivel de sensibilidad actualmente activo en la sesión."""
        return self._sensibilidad

    @property
    def parametros_activos(self) -> ParametrosTrayectoriaRecurrente:
        """Retorna el bloque de hiperparámetros de Zhang vigente."""
        if self._parametros_custom is not None:
            return self._parametros_custom
        return PERFILES_SENSIBILIDAD_TRAYECTORIA[self._sensibilidad]

    @property
    def pistas_registradas(self) -> int:
        """Cantidad de `track_id` con acumuladores retenidos actualmente en memoria."""
        return len(self._estados)

    def actualizar_sensibilidad(
        self,
        nueva_sensibilidad: Union[str, int, NivelSensibilidadTrayectoria],
    ) -> None:
        """Actualiza el perfil de sensibilidad en caliente conservando acumuladores activos.

        Args:
            nueva_sensibilidad: Nuevo nivel ('baja'/'media'/'alta' o 1/2/3).
        """
        self._sensibilidad = NivelSensibilidadTrayectoria.desde_valor(nueva_sensibilidad)
        self._parametros_custom = None

    def registrar_y_evaluar(
        self,
        track_id: int,
        punto: Tuple[float, float],
        *,
        ancho_ref: float = 1.0,
        alto_ref: float = 1.0,
    ) -> ResultadoTrayectoria:
        """Aplica filtrado espacial (deadband), actualiza Zhang y evalúa recurrencia.

        Args:
            track_id: Identificador continuo del peatón asignado por ByteTrack.
            punto: Coordenada normalizada `(x, y)` del punto de apoyo de pies en `[0.0, 1.0]`.
            ancho_ref: Ancho normalizado de referencia (bounding box del cerco virtual).
            alto_ref: Alto normalizado de referencia (bounding box del cerco virtual).

        Returns:
            `ResultadoTrayectoria` calculado con el perfil de sensibilidad vigente.
        """
        params = self.parametros_activos
        punto_norm = _normalizar_punto(punto)

        estado = self._estados.get(track_id)
        if estado is None:
            estado = _EstadoPistaZhang(punto_inicial=punto_norm)
            self._estados[track_id] = estado
        else:
            _actualizar_estado_con_punto(estado, punto_norm, params.dist_min_paso)

        return _evaluar_estado_zhang(estado, params, ancho_ref=ancho_ref, alto_ref=alto_ref)

    def evaluar_secuencia(
        self,
        puntos_crudos: Sequence[Tuple[float, float]],
        *,
        ancho_ref: float = 1.0,
        alto_ref: float = 1.0,
    ) -> ResultadoTrayectoria:
        """Evalúa de forma pura (sin estado) una secuencia completa de puntos normalizados.

        Args:
            puntos_crudos: Lista cronológica de coordenadas `(x, y)` en `[0.0, 1.0]`.
            ancho_ref: Ancho normalizado de referencia (bounding box del cerco virtual).
            alto_ref: Alto normalizado de referencia (bounding box del cerco virtual).

        Returns:
            `ResultadoTrayectoria` tras aplicar deadband, distancia acumulada y ángulos de Zhang.
        """
        if not puntos_crudos:
            return ResultadoTrayectoria()

        params = self.parametros_activos
        estado = _EstadoPistaZhang(punto_inicial=_normalizar_punto(puntos_crudos[0]))
        for pt in puntos_crudos[1:]:
            _actualizar_estado_con_punto(estado, _normalizar_punto(pt), params.dist_min_paso)

        return _evaluar_estado_zhang(estado, params, ancho_ref=ancho_ref, alto_ref=alto_ref)

    def eliminar_pista(self, track_id: int) -> None:
        """Elimina de memoria RAM los acumuladores del peatón indicado."""
        self._estados.pop(track_id, None)

    def reiniciar(self) -> None:
        """Purga todos los acumuladores de trayectorias al limpiar cerco o cerrar sesión."""
        self._estados.clear()
