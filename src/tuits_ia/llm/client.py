"""Contrato de cliente LLM y cliente simulado para trabajar sin API.

En la fase 2 se añaden los clientes reales (OpenAI, Anthropic, Google, Mistral,
DeepSeek, OpenRouter) implementando el mismo Protocolo `ClienteLLM`, de forma que
el resto del pipeline no cambie.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Protocol, runtime_checkable

from ..io import hash_texto

VALORES_VERDAD = {"1", "true", "yes", "si", "sí", "on"}


class ModoOfflineError(RuntimeError):
    """Se intentó una llamada real a un LLM con PROJECT_OFFLINE activo."""


class ErrorCredenciales(RuntimeError):
    """Falta la variable de entorno con la clave de API del proveedor."""


def modo_offline() -> bool:
    """True si el proceso debe funcionar sin llamadas reales a proveedores."""
    return os.environ.get("PROJECT_OFFLINE", "").strip().lower() in VALORES_VERDAD


@dataclass
class RespuestaLLM:
    texto: str
    modelo: str
    proveedor: str
    tokens_entrada: int | None = None
    tokens_salida: int | None = None
    latencia_ms: int | None = None
    crudo: dict[str, Any] = field(default_factory=dict)

    def como_dict(self) -> dict[str, Any]:
        return asdict(self)


@runtime_checkable
class ClienteLLM(Protocol):
    modelo: str
    proveedor: str

    def completar(self, sistema: str, usuario: str, **parametros: Any) -> RespuestaLLM:
        """Devuelve la respuesta del modelo para un par (sistema, usuario)."""
        ...


class ClienteSimulado:
    """Cliente determinista y offline: útil para tests y para el esqueleto.

    No llama a ninguna API. Si recibe el esquema de salida, devuelve un JSON
    válido con la primera opción de cada campo enumerado, de modo que la cadena
    completa (validación incluida) se pueda probar sin red ni coste.
    """

    proveedor = "simulado"

    def __init__(self, modelo: str = "simulado-v1") -> None:
        self.modelo = modelo

    def completar(
        self,
        sistema: str,
        usuario: str,
        esquema: dict[str, Any] | None = None,
        **parametros: Any,
    ) -> RespuestaLLM:
        inicio = time.perf_counter()
        datos: dict[str, Any] = {}
        for nombre, definicion in (esquema or {}).get("properties", {}).items():
            if "enum" in definicion:
                datos[nombre] = definicion["enum"][0]
            elif definicion.get("type") == "number":
                datos[nombre] = 0.0
            elif definicion.get("type") == "string":
                datos[nombre] = ""
        if not datos:
            datos = {"resultado": "pendiente", "hash_entrada": hash_texto(sistema + usuario)}
        texto = json.dumps(datos, ensure_ascii=False)
        return RespuestaLLM(
            texto=texto,
            modelo=self.modelo,
            proveedor=self.proveedor,
            tokens_entrada=len(usuario.split()),
            tokens_salida=len(texto.split()),
            latencia_ms=int((time.perf_counter() - inicio) * 1000),
            crudo={"parametros": parametros},
        )


class ClienteOpenAI:
    """Cliente real contra la API de OpenAI (chat.completions).

    La clave se lee de la variable de entorno indicada en `api_key_env`; nunca
    se guarda en el objeto ni se muestra en los mensajes de error.
    """

    proveedor = "openai"

    def __init__(
        self,
        modelo: str,
        api_key_env: str = "OPENAI_API_KEY",
        timeout: float = 90.0,
        max_reintentos: int = 5,
    ) -> None:
        import openai  # importación perezosa: solo se paga al usar el proveedor real

        clave = os.environ.get(api_key_env, "").strip()
        if not clave:
            raise ErrorCredenciales(
                f"Falta la variable de entorno '{api_key_env}' con la clave de OpenAI. "
                "Defínela en .env (o en .venv/.env) antes de anotar."
            )
        self.modelo = modelo
        self._openai = openai
        self._cliente = openai.OpenAI(api_key=clave, timeout=timeout, max_retries=max_reintentos)

    def completar(self, sistema: str, usuario: str, **parametros: Any) -> RespuestaLLM:
        argumentos: dict[str, Any] = {
            "model": self.modelo,
            "messages": [
                {"role": "system", "content": sistema},
                {"role": "user", "content": usuario},
            ],
            "temperature": parametros.get("temperatura"),
            "max_tokens": parametros.get("max_tokens"),
            "seed": parametros.get("semilla"),
        }
        if "json" in f"{sistema}\n{usuario}".lower():
            argumentos["response_format"] = {"type": "json_object"}
        argumentos = {k: v for k, v in argumentos.items() if v is not None}

        inicio = time.perf_counter()
        respuesta = self._cliente.chat.completions.create(**argumentos)
        latencia_ms = int((time.perf_counter() - inicio) * 1000)

        uso = getattr(respuesta, "usage", None)
        return RespuestaLLM(
            texto=respuesta.choices[0].message.content or "",
            modelo=self.modelo,
            proveedor=self.proveedor,
            tokens_entrada=getattr(uso, "prompt_tokens", None),
            tokens_salida=getattr(uso, "completion_tokens", None),
            latencia_ms=latencia_ms,
            crudo={"id": getattr(respuesta, "id", None), "model": getattr(respuesta, "model", None)},
        )


class ClienteOpenRouter:
    """Cliente real contra la API de OpenRouter (compatible con OpenAI).

    OpenRouter expone el mismo protocolo que OpenAI pero con una URL base
    distinta. La clave se lee de la variable de entorno indicada en
    `api_key_env`; nunca se guarda en el objeto ni se muestra en los mensajes
    de error.
    """

    proveedor = "openrouter"
    _BASE_URL = "https://openrouter.ai/api/v1"

    def __init__(
        self,
        modelo: str,
        api_key_env: str = "OPENROUTER_API_KEY",
        timeout: float = 90.0,
        max_reintentos: int = 5,
    ) -> None:
        import openai

        clave = os.environ.get(api_key_env, "").strip()
        if not clave:
            raise ErrorCredenciales(
                f"Falta la variable de entorno '{api_key_env}' con la clave de OpenRouter. "
                "Defínela en .env antes de anotar."
            )
        self.modelo = modelo
        self._openai = openai
        self._cliente = openai.OpenAI(
            api_key=clave,
            base_url=self._BASE_URL,
            timeout=timeout,
            max_retries=max_reintentos,
        )

    def completar(self, sistema: str, usuario: str, **parametros: Any) -> RespuestaLLM:
        argumentos: dict[str, Any] = {
            "model": self.modelo,
            "messages": [
                {"role": "system", "content": sistema},
                {"role": "user", "content": usuario},
            ],
            "temperature": parametros.get("temperatura"),
            "max_tokens": parametros.get("max_tokens"),
        }
        if "json" in f"{sistema}\n{usuario}".lower():
            argumentos["response_format"] = {"type": "json_object"}
        argumentos = {k: v for k, v in argumentos.items() if v is not None}

        inicio = time.perf_counter()
        respuesta = self._cliente.chat.completions.create(**argumentos)
        latencia_ms = int((time.perf_counter() - inicio) * 1000)

        uso = getattr(respuesta, "usage", None)
        return RespuestaLLM(
            texto=respuesta.choices[0].message.content or "",
            modelo=self.modelo,
            proveedor=self.proveedor,
            tokens_entrada=getattr(uso, "prompt_tokens", None),
            tokens_salida=getattr(uso, "completion_tokens", None),
            latencia_ms=latencia_ms,
            crudo={"id": getattr(respuesta, "id", None), "model": getattr(respuesta, "model", None)},
        )


def crear_cliente(
    config_modelo: dict[str, Any],
    *,
    timeout: float = 90.0,
    max_reintentos: int = 5,
) -> ClienteLLM:
    """Fábrica de clientes a partir de un bloque de `llm.modelos`.

    Si `PROJECT_OFFLINE=1`, cualquier proveedor real queda bloqueado: es la
    red de seguridad que impide que un `quarto render` gaste tokens por error.
    """
    proveedor = str(config_modelo.get("proveedor", "")).lower()
    if proveedor == "simulado":
        return ClienteSimulado(modelo=str(config_modelo.get("modelo", "simulado-v1")))
    if modo_offline():
        raise ModoOfflineError(
            f"Modo offline activo (PROJECT_OFFLINE=1): se ha bloqueado una llamada real "
            f"al proveedor '{proveedor}'. Desactiva la variable para anotar de verdad."
        )
    if proveedor == "openai":
        return ClienteOpenAI(
            modelo=str(config_modelo.get("modelo", "gpt-4o-mini")),
            api_key_env=str(config_modelo.get("api_key_env") or "OPENAI_API_KEY"),
            timeout=timeout,
            max_reintentos=max_reintentos,
        )
    if proveedor == "openrouter":
        return ClienteOpenRouter(
            modelo=str(config_modelo.get("modelo", "typesafe/jev-1.13")),
            api_key_env=str(config_modelo.get("api_key_env") or "OPENROUTER_API_KEY"),
            timeout=timeout,
            max_reintentos=max_reintentos,
        )
    raise NotImplementedError(
        f"El proveedor '{proveedor}' todavía no está implementado (fase 2). "
        "Usa 'proveedor: simulado' en config/config.yaml para trabajar offline."
    )
