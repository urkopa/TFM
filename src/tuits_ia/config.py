"""Utilidades de configuración, rutas y reproducibilidad del proyecto."""

from __future__ import annotations

import os
import random
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

# Raíz del proyecto: .../TFM  (este fichero vive en src/tuits_ia/config.py)
RAIZ_PROYECTO = Path(__file__).resolve().parents[2]
RUTA_CONFIG_POR_DEFECTO = RAIZ_PROYECTO / "config" / "config.yaml"


class ErrorConfiguracion(RuntimeError):
    """La configuración no existe, no es válida o le falta una clave."""


@dataclass(frozen=True)
class Config:
    """Acceso de solo lectura al YAML de configuración.

    Ejemplos
    --------
    >>> cfg = cargar_config()
    >>> cfg["llm"]["temperatura"]
    0.0
    >>> cfg.obtener("llm.cache")
    True
    >>> cfg.ruta("datos_raw").is_absolute()
    True
    """

    datos: dict[str, Any]
    origen: Path

    # -- acceso ---------------------------------------------------------
    def __getitem__(self, clave: str) -> Any:
        try:
            return self.datos[clave]
        except KeyError as exc:
            raise ErrorConfiguracion(f"Falta la sección '{clave}' en {self.origen}") from exc

    def obtener(self, ruta: str, por_defecto: Any = None) -> Any:
        """Devuelve un valor anidado con notación de puntos: 'llm.cache'."""
        actual: Any = self.datos
        for parte in ruta.split("."):
            if not isinstance(actual, dict) or parte not in actual:
                return por_defecto
            actual = actual[parte]
        return actual

    def exigir(self, ruta: str) -> Any:
        valor = self.obtener(ruta, None)
        if valor is None:
            raise ErrorConfiguracion(f"Clave obligatoria ausente: '{ruta}' en {self.origen}")
        return valor

    # -- rutas ----------------------------------------------------------
    def ruta(self, nombre: str) -> Path:
        """Ruta absoluta a partir de una clave de la sección `rutas`."""
        relativa = self.exigir(f"rutas.{nombre}")
        return (RAIZ_PROYECTO / relativa).resolve()

    def ruta_directa(self, relativa: str) -> Path:
        return (RAIZ_PROYECTO / relativa).resolve()

    def directorios(self) -> dict[str, Path]:
        return {nombre: self.ruta(nombre) for nombre in self["rutas"]}

    def asegurar_directorios(self) -> list[Path]:
        """Crea las carpetas de trabajo si no existen. Devuelve las creadas."""
        creadas: list[Path] = []
        for destino in self.directorios().values():
            if not destino.exists():
                destino.mkdir(parents=True, exist_ok=True)
                creadas.append(destino)
        return creadas

    # -- reproducibilidad ----------------------------------------------
    @property
    def semilla(self) -> int:
        return int(self.exigir("project.semilla"))

    def fijar_semilla(self) -> int:
        """Fija la semilla en `random` y, si está instalado, en numpy."""
        semilla = self.semilla
        random.seed(semilla)
        os.environ["PYTHONHASHSEED"] = str(semilla)
        try:  # numpy es opcional para esta utilidad
            import numpy as np

            np.random.seed(semilla)
        except ImportError:  # pragma: no cover
            pass
        return semilla


def _leer_yaml(ruta: Path) -> dict[str, Any]:
    if not ruta.exists():
        raise ErrorConfiguracion(
            f"No se encuentra la configuración en {ruta}. "
            "Copia config/config.yaml o define PROJECT_CONFIG."
        )
    with ruta.open("r", encoding="utf-8") as fichero:
        datos = yaml.safe_load(fichero) or {}
    if not isinstance(datos, dict):
        raise ErrorConfiguracion(f"{ruta} no contiene un mapeo YAML válido.")
    return datos


@lru_cache(maxsize=4)
def cargar_config(ruta: str | Path | None = None) -> Config:
    """Carga `.env` y el YAML de configuración (cacheado por proceso)."""
    load_dotenv(RAIZ_PROYECTO / ".env", override=False)
    if ruta is None:
        ruta = os.environ.get("PROJECT_CONFIG", str(RUTA_CONFIG_POR_DEFECTO))
    destino = Path(ruta)
    if not destino.is_absolute():
        destino = RAIZ_PROYECTO / destino
    destino = destino.resolve()
    return Config(datos=_leer_yaml(destino), origen=destino)


def reiniciar_cache_config() -> None:
    """Limpia la caché de configuración (útil en tests)."""
    cargar_config.cache_clear()
