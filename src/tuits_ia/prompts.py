"""Registro de prompts versionados.

Cada prompt vive en `docs/prompts/<nombre>.md` con una cabecera YAML opcional:

    ---
    id: tema
    version: 1
    descripcion: Clasificación temática de un tuit
    ---
    Clasifica el siguiente tuit...

El hash del texto completo identifica la versión exacta que se usó en cada
llamada al LLM, de modo que un cambio de prompt nunca pasa desapercibido.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from .config import Config, cargar_config
from .io import hash_texto

_PATRON_FRONT_MATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)


class ErrorPrompt(RuntimeError):
    """El prompt no existe o no tiene el formato esperado."""


@dataclass(frozen=True)
class Prompt:
    nombre: str
    ruta: Path
    texto: str
    metadatos: dict
    hash: str

    @property
    def id(self) -> str:
        return str(self.metadatos.get("id", Path(self.nombre).stem))

    @property
    def version(self) -> str:
        return str(self.metadatos.get("version", "0"))

    def __str__(self) -> str:
        return f"{self.id} v{self.version} ({self.hash})"


def _separar_front_matter(contenido: str) -> tuple[dict, str]:
    coincidencia = _PATRON_FRONT_MATTER.match(contenido)
    if not coincidencia:
        return {}, contenido
    metadatos = yaml.safe_load(coincidencia.group(1)) or {}
    if not isinstance(metadatos, dict):
        raise ErrorPrompt("La cabecera YAML del prompt no es un mapeo.")
    return metadatos, contenido[coincidencia.end() :]


def cargar_prompt(nombre: str, cfg: Config | None = None) -> Prompt:
    """Carga un prompt por nombre de fichero desde la carpeta configurada."""
    cfg = cfg or cargar_config()
    directorio = cfg.ruta("prompts")
    ruta = directorio / nombre
    if not ruta.exists():
        disponibles = sorted(p.name for p in directorio.glob("*.md"))
        raise ErrorPrompt(f"No existe el prompt '{nombre}' en {directorio}. Disponibles: {disponibles}")
    contenido = ruta.read_text(encoding="utf-8")
    metadatos, cuerpo = _separar_front_matter(contenido)
    return Prompt(
        nombre=nombre,
        ruta=ruta,
        texto=cuerpo.strip(),
        metadatos=metadatos,
        hash=hash_texto(contenido, longitud=12),
    )


def listar_prompts(cfg: Config | None = None) -> list[Prompt]:
    cfg = cfg or cargar_config()
    directorio = cfg.ruta("prompts")
    return [cargar_prompt(p.name, cfg) for p in sorted(directorio.glob("*.md"))]


def registro_prompts(cfg: Config | None = None) -> dict[str, str]:
    """Mapa {id: hash} para dejar constancia en la bitácora o en un informe."""
    return {prompt.id: prompt.hash for prompt in listar_prompts(cfg)}
