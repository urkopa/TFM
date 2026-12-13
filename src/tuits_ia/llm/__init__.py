"""Clientes LLM y caché de respuestas."""

from __future__ import annotations

from .annotate import ErrorAnotacion, PresupuestoAgotado, ResultadoAnotacion, anotar, anotar_fichero
from .cache import CacheLLM, ClaveCache
from .client import (
    ClienteLLM,
    ClienteOpenAI,
    ClienteSimulado,
    ErrorCredenciales,
    ModoOfflineError,
    RespuestaLLM,
    crear_cliente,
    modo_offline,
)

__all__ = [
    "CacheLLM",
    "ClaveCache",
    "ClienteLLM",
    "ClienteOpenAI",
    "ClienteSimulado",
    "ErrorAnotacion",
    "ErrorCredenciales",
    "ModoOfflineError",
    "PresupuestoAgotado",
    "RespuestaLLM",
    "ResultadoAnotacion",
    "anotar",
    "anotar_fichero",
    "crear_cliente",
    "modo_offline",
]
