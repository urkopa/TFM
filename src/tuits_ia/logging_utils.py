"""Configuración de logging homogénea para scripts, notebooks y tests."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .config import Config, cargar_config

FORMATO_POR_DEFECTO = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"


def configurar_logging(cfg: Config | None = None, nivel: str | None = None) -> logging.Logger:
    """Configura consola + fichero rotado y devuelve el logger raíz del proyecto.

    Es idempotente: llamarla varias veces no duplica handlers.
    """
    cfg = cfg or cargar_config()
    logger = logging.getLogger("tuits_ia")
    if getattr(logger, "_configurado", False):
        return logger

    nivel_efectivo = (nivel or cfg.obtener("logging.nivel", "INFO")).upper()
    formato = cfg.obtener("logging.formato", FORMATO_POR_DEFECTO)

    logger.setLevel(nivel_efectivo)
    logger.propagate = False

    consola = logging.StreamHandler()
    consola.setFormatter(logging.Formatter(formato))
    logger.addHandler(consola)

    fichero_rel = cfg.obtener("logging.fichero")
    if fichero_rel:
        destino = cfg.ruta_directa(fichero_rel)
        destino.parent.mkdir(parents=True, exist_ok=True)
        rotado = RotatingFileHandler(
            destino,
            maxBytes=int(cfg.obtener("logging.rotacion_max_bytes", 5_242_880)),
            backupCount=int(cfg.obtener("logging.rotacion_backups", 3)),
            encoding="utf-8",
        )
        rotado.setFormatter(logging.Formatter(formato))
        logger.addHandler(rotado)

    logger._configurado = True  # type: ignore[attr-defined]
    return logger


def obtener_logger(nombre: str) -> logging.Logger:
    """Logger hijo, p. ej. obtener_logger(__name__)."""
    return logging.getLogger(f"tuits_ia.{nombre}")


def ruta_log(cfg: Config | None = None) -> Path | None:
    cfg = cfg or cargar_config()
    rel = cfg.obtener("logging.fichero")
    return cfg.ruta_directa(rel) if rel else None
