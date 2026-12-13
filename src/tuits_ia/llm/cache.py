"""Caché en disco de respuestas de LLM.

Objetivo: que repetir un análisis no vuelva a pagar la API y que el resultado
sea idéntico entre ejecuciones. La clave incluye modelo, hash del prompt, hash
del texto y parámetros de generación; si cualquiera cambia, es una entrada nueva.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..config import Config, cargar_config
from ..io import escribir_jsonl, hash_texto, leer_jsonl


@dataclass(frozen=True)
class ClaveCache:
    modelo: str
    prompt_hash: str
    texto_hash: str
    parametros_hash: str = ""

    @property
    def id(self) -> str:
        base = "|".join([self.modelo, self.prompt_hash, self.texto_hash, self.parametros_hash])
        return hash_texto(base, longitud=24)

    def como_dict(self) -> dict[str, str]:
        return {
            "clave": self.id,
            "modelo": self.modelo,
            "prompt_hash": self.prompt_hash,
            "texto_hash": self.texto_hash,
            "parametros_hash": self.parametros_hash,
        }


@dataclass
class CacheLLM:
    """Un JSONL por modelo dentro de `llm.cache_dir`."""

    directorio: Path
    activa: bool = True
    _indice: dict[str, dict[str, Any]] = field(default_factory=dict, repr=False)
    _cargados: set[str] = field(default_factory=set, repr=False)

    @classmethod
    def desde_config(cls, cfg: Config | None = None) -> "CacheLLM":
        cfg = cfg or cargar_config()
        return cls(
            directorio=cfg.ruta("respuestas_llm"),
            activa=bool(cfg.obtener("llm.cache", True)),
        )

    def _fichero(self, modelo: str) -> Path:
        return self.directorio / f"{modelo}.jsonl"

    def _cargar(self, modelo: str) -> None:
        if modelo in self._cargados:
            return
        for registro in leer_jsonl(self._fichero(modelo)):
            clave = registro.get("clave")
            if clave:
                self._indice[str(clave)] = registro
        self._cargados.add(modelo)

    def obtener(self, clave: ClaveCache) -> dict[str, Any] | None:
        if not self.activa:
            return None
        self._cargar(clave.modelo)
        return self._indice.get(clave.id)

    def guardar(self, clave: ClaveCache, respuesta: dict[str, Any]) -> Path | None:
        if not self.activa:
            return None
        self._cargar(clave.modelo)
        if clave.id in self._indice:
            return self._fichero(clave.modelo)
        registro = {**clave.como_dict(), "respuesta": respuesta}
        destino = escribir_jsonl(self._fichero(clave.modelo), [registro], append=True)
        self._indice[clave.id] = registro
        return destino

    def tamano(self, modelo: str) -> int:
        self._cargar(modelo)
        return sum(1 for r in self._indice.values() if r.get("modelo") == modelo)

    def invalidar(self, modelo: str) -> None:
        """Borra la caché de un modelo (útil tras cambiar de versión del modelo)."""
        fichero = self._fichero(modelo)
        if fichero.exists():
            fichero.unlink()
        self._indice = {k: v for k, v in self._indice.items() if v.get("modelo") != modelo}
        self._cargados.discard(modelo)


def serializar_respuesta(respuesta: Any) -> dict[str, Any]:
    """Convierte una respuesta a un dict JSON-serializable."""
    if hasattr(respuesta, "como_dict"):
        return respuesta.como_dict()
    return json.loads(json.dumps(respuesta, ensure_ascii=False, default=str))
