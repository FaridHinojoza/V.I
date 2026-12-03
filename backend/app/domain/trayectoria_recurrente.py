"""Analizador de trayectorias recurrentes por track_id (US-06 / RF-09 / CP-05).

Implementa la detección de trayectorias recurrentes dentro del cerco virtual conforme
a Requisitos_Sistema_VI V 1.2 (Tabla 1 y Tabla 2):
- Definición oficial: desplazamiento continuo de una persona que camina repetidamente
  dentro de una misma zona sin avanzar hacia una salida.
- Restricción de alcance (Tabla 2): se prohíbe expresamente el conteo de giros bruscos;
  en su lugar se combinan tres etapas geométricas robustas sobre CPU y RAM:
  1. Filtrado espacial (deadband) para eliminar micro-oscilaciones (jitter) de cajas YOLO
     en peatones estáticos.
  2. Índice de rectitud (Straightness Index = desplazamiento_neto / recorrido_acumulado):
     distingue tránsito lineal normal (~1.0) de deambulación en bucle o ida y vuelta (<< 1.0).
  3. Conteo de revisitas espaciales sobre una grilla discreta normalizada: cuantifica cuántas
     veces el peatón abandona una celda espacial y regresa a una celda visitada previamente.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from enum import Enum
import math
from typing import Any, Deque, Dict, Mapping, Optional, Sequence, Set, Tuple, Union


# --- Niveles de sensibilidad y perfiles geométricos precalibrados (Baja / Media / Alta) ---
class NivelSensibilidadTrayectoria(str, Enum):
    """Niveles de sensibilidad configurables para trayectoria recurrente (US-06 / RF-09).

    Corresponde directamente al deslizador de la interfaz web (`1 = Baja`, `2 = Media`, `3 = Alta`).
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
    """Hiperparámetros geométricos en coordenadas normalizadas [0.0, 1.0].

    Attributes:
        dist_min_paso: Distancia euclidiana mínima para aceptar un nuevo punto (supresión de jitter).
        recorrido_minimo: Longitud mínima acumulada (L) requerida para evaluar recurrencia.
        indice_rectitud_max: Umbral superior del índice de rectitud (D / L) considerado recurrente.
        revisitas_minimas: Cantidad mínima de retornos no consecutivos a celdas ya visitadas.
        tamano_celda_grilla: Lado de cada celda de cuantización espacial en [0.0, 1.0].
        puntos_minimos: Mínimo de muestras filtradas requeridas antes de emitir recurrencia.
        max_puntos_ventana: Capacidad máxima de la cola circular por pista para acotar RAM.
    """

    dist_min_paso: float = 0.008
    recorrido_minimo: float = 0.32
    indice_rectitud_max: float = 0.42
    revisitas_minimas: int = 3
    tamano_celda_grilla: float = 0.06
    puntos_minimos: int = 4
    max_puntos_ventana: int = 180


# Por qué se parametrizan tres perfiles fijos:
# Permite calibrar el compromiso entre detección temprana de deambulación (ALTA) y
# rechazo estricto de falsas alarmas en pasillos concurridos (BAJA) sin exponer
# ecuaciones internas al operador ni emplear conteos ruidosos de giros bruscos.
PERFILES_SENSIBILIDAD_TRAYECTORIA: Mapping[
    NivelSensibilidadTrayectoria, ParametrosTrayectoriaRecurrente
] = {
    NivelSensibilidadTrayectoria.ALTA: ParametrosTrayectoriaRecurrente(
        dist_min_paso=0.008,
        recorrido_minimo=0.22,
        indice_rectitud_max=0.50,
        revisitas_minimas=2,
        tamano_celda_grilla=0.06,
        puntos_minimos=4,
    ),
    NivelSensibilidadTrayectoria.MEDIA: ParametrosTrayectoriaRecurrente(
        dist_min_paso=0.008,
        recorrido_minimo=0.32,
        indice_rectitud_max=0.42,
        revisitas_minimas=3,
        tamano_celda_grilla=0.06,
        puntos_minimos=4,
    ),
    NivelSensibilidadTrayectoria.BAJA: ParametrosTrayectoriaRecurrente(
        dist_min_paso=0.010,
        recorrido_minimo=0.45,
        indice_rectitud_max=0.32,
        revisitas_minimas=4,
        tamano_celda_grilla=0.06,
        puntos_minimos=5,
    ),
}


# --- Resultado inmutable del análisis geométrico de una trayectoria ---
@dataclass(frozen=True)
class ResultadoTrayectoria:
    """Resumen geométrico inmutable del recorrido de un peatón dentro del cerco.

    Attributes:
        puntos_filtrados: Total de muestras espacialmente significativas retenidas.
        recorrido_acumulado: Distancia euclidiana total caminada (L) en escala normalizada.
        desplazamiento_neto: Distancia en línea recta entre inicio y posición actual (D).
        indice_rectitud: Cociente D / L en [0.0, 1.0] (1.0 = recta perfecta; ~0.0 = retorno).
        revisitas_zona: Número de retornos no consecutivos a celdas de grilla ya visitadas.
        es_recurrente: True si el patrón cumple los criterios de trayectoria recurrente activos.
    """

    puntos_filtrados: int = 0
    recorrido_acumulado: float = 0.0
    desplazamiento_neto: float = 0.0
    indice_rectitud: float = 1.0
    revisitas_zona: int = 0
    es_recurrente: bool = False

    def to_dict(self) -> dict[str, Any]:
        """Serializa las métricas de trayectoria al contrato JSON de telemetría."""
        return {
            "puntos_filtrados": int(self.puntos_filtrados),
            "recorrido_acumulado": round(float(self.recorrido_acumulado), 4),
            "desplazamiento_neto": round(float(self.desplazamiento_neto), 4),
            "indice_rectitud": round(float(self.indice_rectitud), 4),
            "revisitas_zona": int(self.revisitas_zona),
            "es_recurrente": bool(self.es_recurrente),
        }


# --- Funciones geométricas puras: distancia, grilla de revisitas e índice de rectitud ---
def _distancia_euclidiana(p1: Tuple[float, float], p2: Tuple[float, float]) -> float:
    """Calcula la distancia euclidiana 2D entre dos puntos normalizados."""
    return math.hypot(p2[0] - p1[0], p2[1] - p1[1])


def _cuantizar_celda(punto: Tuple[float, float], tamano_celda: float) -> Tuple[int, int]:
    """Asigna un punto normalizado [0.0, 1.0] a su celda discreta de grilla espacial."""
    delta = max(1e-3, float(tamano_celda))
    return (int(math.floor(punto[0] / delta)), int(math.floor(punto[1] / delta)))


def contar_revisitas_grilla(
    puntos: Sequence[Tuple[float, float]],
    tamano_celda: float,
) -> int:
    """Cuenta cuántas veces una trayectoria retorna a celdas espaciales previas.

    Por qué se comprimen celdas consecutivas iguales:
    Un peatón que se detiene dentro de una misma celda durante varios fotogramas no
    está recorriendo una trayectoria repetitiva; solo se contabiliza una revisita cuando
    abandona una celda hacia otra distinta y regresa posteriormente a una celda ya visitada.

    Args:
        puntos: Secuencia ordenada de puntos (x, y) normalizados ya filtrados.
        tamano_celda: Resolución espacial de cada celda en coordenadas normalizadas.

    Returns:
        Número entero de revisitas espaciales (>= 0).
    """
    if len(puntos) < 3:
        return 0

    celdas_visitadas: Set[Tuple[int, int]] = set()
    celda_anterior: Optional[Tuple[int, int]] = None
    revisitas = 0

    for punto in puntos:
        celda_actual = _cuantizar_celda(punto, tamano_celda)
        if celda_actual == celda_anterior:
            continue
        if celda_actual in celdas_visitadas:
            revisitas += 1
        else:
            celdas_visitadas.add(celda_actual)
        celda_anterior = celda_actual

    return revisitas


def evaluar_puntos_trayectoria(
    puntos_filtrados: Sequence[Tuple[float, float]],
    parametros: ParametrosTrayectoriaRecurrente,
) -> ResultadoTrayectoria:
    """Evalúa índice de rectitud y revisitas en grilla sobre puntos espacialmente filtrados.

    Por qué se exige `recorrido_acumulado >= recorrido_minimo` antes de evaluar rectitud:
    Un movimiento diminuto seguido de un pequeño retroceso arrojaría un índice de rectitud
    cercano a cero pese a que el peatón apenas cambió de postura. Exigir una longitud mínima
    de caminata elimina falsas alarmas por movimientos posturales sin desplazamiento real.

    Args:
        puntos_filtrados: Puntos (x, y) normalizados tras aplicar supresión de jitter.
        parametros: Perfil de umbrales correspondiente a la sensibilidad activa.

    Returns:
        Instancia inmutable `ResultadoTrayectoria` con el veredicto de recurrencia.
    """
    total = len(puntos_filtrados)
    if total == 0:
        return ResultadoTrayectoria()
    if total == 1:
        return ResultadoTrayectoria(puntos_filtrados=1)

    recorrido = 0.0
    for idx in range(1, total):
        recorrido += _distancia_euclidiana(puntos_filtrados[idx - 1], puntos_filtrados[idx])

    desplazamiento = _distancia_euclidiana(puntos_filtrados[0], puntos_filtrados[-1])
    rectitud = min(1.0, max(0.0, desplazamiento / recorrido)) if recorrido > 1e-6 else 1.0
    revisitas = contar_revisitas_grilla(puntos_filtrados, parametros.tamano_celda_grilla)

    suficiente_movimiento = (
        total >= parametros.puntos_minimos
        and recorrido >= parametros.recorrido_minimo
    )
    es_recurrente = bool(
        suficiente_movimiento
        and (
            rectitud <= parametros.indice_rectitud_max
            or revisitas >= parametros.revisitas_minimas
        )
    )

    return ResultadoTrayectoria(
        puntos_filtrados=total,
        recorrido_acumulado=round(recorrido, 6),
        desplazamiento_neto=round(desplazamiento, 6),
        indice_rectitud=round(rectitud, 6),
        revisitas_zona=revisitas,
        es_recurrente=es_recurrente,
    )


# --- Gestor con estado en RAM de historiales filtrados por track_id ---
class AnalizadorTrayectoriaRecurrente:
    """Gestiona historiales filtrados en RAM y evalúa recurrencia por `track_id` (US-06).

    Mantiene una cola circular acotada por cada peatón activo dentro del cerco para
    operar con consumo de memoria estable (RNF-01) y permite ajustar la sensibilidad
    en caliente sin descartar el historial recorrido en la sesión.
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
        self._historiales: Dict[int, Deque[Tuple[float, float]]] = {}

    @property
    def sensibilidad(self) -> NivelSensibilidadTrayectoria:
        """Nivel de sensibilidad actualmente activo en la sesión."""
        return self._sensibilidad

    @property
    def parametros_activos(self) -> ParametrosTrayectoriaRecurrente:
        """Retorna el bloque de hiperparámetros geométricos vigente."""
        if self._parametros_custom is not None:
            return self._parametros_custom
        return PERFILES_SENSIBILIDAD_TRAYECTORIA[self._sensibilidad]

    @property
    def pistas_registradas(self) -> int:
        """Cantidad de `track_id` con historial espacial retenido actualmente en memoria."""
        return len(self._historiales)

    def actualizar_sensibilidad(
        self,
        nueva_sensibilidad: Union[str, int, NivelSensibilidadTrayectoria],
    ) -> None:
        """Actualiza el perfil de sensibilidad en caliente conservando historiales activos.

        Args:
            nueva_sensibilidad: Nuevo nivel ('baja'/'media'/'alta' o 1/2/3).
        """
        self._sensibilidad = NivelSensibilidadTrayectoria.desde_valor(nueva_sensibilidad)
        self._parametros_custom = None

    def registrar_y_evaluar(
        self,
        track_id: int,
        punto: Tuple[float, float],
    ) -> ResultadoTrayectoria:
        """Aplica filtrado espacial (deadband) al nuevo punto y evalúa recurrencia.

        Args:
            track_id: Identificador continuo del peatón asignado por ByteTrack.
            punto: Coordenada normalizada `(x, y)` del punto de apoyo de pies en `[0.0, 1.0]`.

        Returns:
            `ResultadoTrayectoria` calculado con el perfil de sensibilidad vigente.
        """
        params = self.parametros_activos
        px = max(0.0, min(1.0, float(punto[0])))
        py = max(0.0, min(1.0, float(punto[1])))
        punto_norm = (round(px, 6), round(py, 6))

        historial = self._historiales.get(track_id)
        if historial is None:
            historial = deque(maxlen=params.max_puntos_ventana)
            historial.append(punto_norm)
            self._historiales[track_id] = historial
        else:
            # Supresión de jitter: solo incorporar el punto si supera el radio mínimo de paso
            if _distancia_euclidiana(historial[-1], punto_norm) >= params.dist_min_paso:
                historial.append(punto_norm)

        return evaluar_puntos_trayectoria(tuple(historial), params)

    def evaluar_secuencia(
        self,
        puntos_crudos: Sequence[Tuple[float, float]],
    ) -> ResultadoTrayectoria:
        """Evalúa de forma pura (sin estado) una secuencia completa de puntos normalizados.

        Args:
            puntos_crudos: Lista cronológica de coordenadas `(x, y)` en `[0.0, 1.0]`.

        Returns:
            `ResultadoTrayectoria` tras aplicar filtrado espacial, rectitud y revisitas.
        """
        params = self.parametros_activos
        filtrados: Deque[Tuple[float, float]] = deque(maxlen=params.max_puntos_ventana)
        for pt in puntos_crudos:
            p_norm = (
                round(max(0.0, min(1.0, float(pt[0]))), 6),
                round(max(0.0, min(1.0, float(pt[1]))), 6),
            )
            if not filtrados or _distancia_euclidiana(filtrados[-1], p_norm) >= params.dist_min_paso:
                filtrados.append(p_norm)
        return evaluar_puntos_trayectoria(tuple(filtrados), params)

    def eliminar_pista(self, track_id: int) -> None:
        """Elimina de memoria RAM el historial espacial del peatón indicado."""
        self._historiales.pop(track_id, None)

    def reiniciar(self) -> None:
        """Purga todos los historiales de trayectorias al limpiar cerco o cerrar sesión."""
        self._historiales.clear()
