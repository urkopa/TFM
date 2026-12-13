"""Lectura y escritura de tablas y JSONL, con hashes estables."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Iterable, Iterator

import pandas as pd

EXTENSIONES_TABLA = {".parquet", ".csv", ".json", ".jsonl", ".xlsx"}


def hash_texto(texto: str, longitud: int = 16) -> str:
    """SHA-256 truncado y estable de un texto (para claves de caché y prompts)."""
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()[:longitud]


def hash_fichero(ruta: str | Path, longitud: int = 16) -> str:
    """SHA-256 truncado del contenido de un fichero."""
    digest = hashlib.sha256()
    with Path(ruta).open("rb") as fichero:
        for bloque in iter(lambda: fichero.read(1 << 20), b""):
            digest.update(bloque)
    return digest.hexdigest()[:longitud]


def leer_tabla(ruta: str | Path, **kwargs: Any) -> pd.DataFrame:
    """Lee parquet, csv, json, jsonl o xlsx según la extensión."""
    destino = Path(ruta)
    if not destino.exists():
        raise FileNotFoundError(f"No existe la tabla: {destino}")
    sufijo = destino.suffix.lower()
    if sufijo == ".parquet":
        return pd.read_parquet(destino, **kwargs)
    if sufijo == ".csv":
        kwargs.setdefault("encoding", "utf-8")
        return pd.read_csv(destino, **kwargs)
    if sufijo == ".jsonl":
        return pd.read_json(destino, lines=True, **kwargs)
    if sufijo == ".json":
        return pd.read_json(destino, **kwargs)
    if sufijo == ".xlsx":
        return pd.read_excel(destino, **kwargs)
    raise ValueError(f"Extensión no soportada: {sufijo} ({destino})")


def escribir_tabla(df: pd.DataFrame, ruta: str | Path, **kwargs: Any) -> Path:
    """Escribe una tabla creando el directorio padre. Parquet por defecto."""
    destino = Path(ruta)
    destino.parent.mkdir(parents=True, exist_ok=True)
    sufijo = destino.suffix.lower()
    if sufijo == ".parquet":
        df.to_parquet(destino, index=False, **kwargs)
    elif sufijo == ".csv":
        df.to_csv(destino, index=False, encoding="utf-8", **kwargs)
    elif sufijo == ".jsonl":
        df.to_json(destino, orient="records", lines=True, force_ascii=False, **kwargs)
    elif sufijo == ".json":
        df.to_json(destino, orient="records", force_ascii=False, indent=2, **kwargs)
    elif sufijo == ".xlsx":
        df.to_excel(destino, index=False, **kwargs)
    else:
        raise ValueError(f"Extensión no soportada: {sufijo} ({destino})")
    return destino


def leer_jsonl(ruta: str | Path) -> Iterator[dict[str, Any]]:
    """Itera un JSONL línea a línea, ignorando líneas vacías o corruptas."""
    destino = Path(ruta)
    if not destino.exists():
        return
    with destino.open("r", encoding="utf-8") as fichero:
        for numero, linea in enumerate(fichero, start=1):
            linea = linea.strip()
            if not linea:
                continue
            try:
                yield json.loads(linea)
            except json.JSONDecodeError:
                continue


def escribir_jsonl(ruta: str | Path, registros: Iterable[dict[str, Any]], append: bool = True) -> Path:
    """Añade (o reescribe) registros en un JSONL UTF-8."""
    destino = Path(ruta)
    destino.parent.mkdir(parents=True, exist_ok=True)
    modo = "a" if append else "w"
    with destino.open(modo, encoding="utf-8") as fichero:
        for registro in registros:
            fichero.write(json.dumps(registro, ensure_ascii=False) + "\n")
    return destino
