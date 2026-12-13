"""Une el corpus original con la clasificación temática del LLM en un único dataset.

Toma las 34 columnas de `data/raw/Ministros_XIV_XV.csv` y les añade la salida
del modelo (`etiqueta`, `confianza`, `origen`, `error`, `modelo`) uniendo por
el identificador `id`, conservado como texto para no perder precisión en los
19 dígitos.

Escribe el resultado en dos formatos:

  - CSV  : `data/processed/corpus_completo_clasificado.csv`
  - JSON : `data/processed/corpus_completo_clasificado.json`

El JSON se escribe en streaming, fila a fila, para no cargar en memoria una
lista de 128.607 objetos.

Uso
---
    python scripts/unir_corpus_clasificacion.py
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]

COLUMNAS_CLASIFICACION = ["tweet_id", "etiqueta", "confianza", "origen", "error"]

COLUMNAS_NUEVAS = ["etiqueta", "confianza", "origen_anotacion", "error_anotacion", "modelo"]

COLUMNAS_TEXTO = [
    "id",
    "in_reply_to_user_id_str",
    "in_reply_to_tweet_id_str",
    "conversation_id_str",
    "user_id",
]


def _argumentos(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Une el corpus original con la clasificación del LLM y exporta CSV y JSON."
    )
    parser.add_argument(
        "--corpus",
        default="data/raw/Ministros_XIV_XV.csv",
        help="CSV original del corpus",
    )
    parser.add_argument(
        "--clasificacion",
        default="data/processed/corpus_tema__openrouter_jev.csv",
        help="CSV con la clasificación del corpus",
    )
    parser.add_argument(
        "--salida-dir",
        default="data/processed",
        help="Directorio de salida (defecto: data/processed)",
    )
    parser.add_argument(
        "--modelo",
        default="typesafe/jev-1.13",
        help="Identificador del modelo anotador",
    )
    return parser.parse_args(argv)


def _nulo(valor: Any) -> Any:
    if valor is None:
        return None
    if isinstance(valor, float) and pd.isna(valor):
        return None
    if isinstance(valor, (pd.Timestamp,)):
        return valor.isoformat()
    return valor


def main(argv: list[str] | None = None) -> int:
    args = _argumentos(argv)

    ruta_corpus = RAIZ / args.corpus
    ruta_clasif = RAIZ / args.clasificacion
    salida_dir = RAIZ / args.salida_dir

    print("=" * 78)
    print("UNION DEL CORPUS ORIGINAL CON LA CLASIFICACION DEL LLM")
    print("=" * 78)
    print(f"  Corpus        : {ruta_corpus}")
    print(f"  Clasificacion : {ruta_clasif}")
    print(f"  Salida        : {salida_dir}")

    if not ruta_corpus.exists():
        print(f"\nERROR: no existe el corpus original: {ruta_corpus}")
        return 2
    if not ruta_clasif.exists():
        print(f"\nERROR: no existe el CSV de clasificación: {ruta_clasif}")
        return 2

    print("\nCargando corpus original...")
    corpus = pd.read_csv(
        ruta_corpus,
        dtype={c: str for c in COLUMNAS_TEXTO},
        encoding="utf-8",
        low_memory=False,
    )
    corpus = corpus.rename(columns={"id": "tweet_id"})
    corpus["tweet_id"] = corpus["tweet_id"].astype(str)
    print(f"  Filas    : {len(corpus):,}")
    print(f"  Columnas : {len(corpus.columns)}")

    print("\nCargando clasificación...")
    clasif = pd.read_csv(
        ruta_clasif, usecols=COLUMNAS_CLASIFICACION, dtype={"tweet_id": str}
    )
    clasif = clasif.rename(columns={"origen": "origen_anotacion", "error": "error_anotacion"})
    clasif["modelo"] = args.modelo
    print(f"  Filas    : {len(clasif):,}")

    print("\nUniendo por tweet_id...")
    unido = corpus.merge(clasif, on="tweet_id", how="left", validate="one_to_one")
    print(f"  Filas unidas        : {len(unido):,}")
    print(f"  Sin clasificación   : {int(unido['etiqueta'].isna().sum()):,}")

    if len(unido) != len(corpus):
        print(f"\nERROR: la unión devolvió {len(unido):,} filas en vez de {len(corpus):,}.")
        return 1

    salida_dir.mkdir(parents=True, exist_ok=True)
    ruta_csv = salida_dir / "corpus_completo_clasificado.csv"
    ruta_json = salida_dir / "corpus_completo_clasificado.json"

    print("\nEscribiendo CSV...")
    unido.to_csv(ruta_csv, index=False, encoding="utf-8-sig", sep=",")
    print(f"  {ruta_csv}")

    print("Escribiendo JSON (streaming)...")
    columnas = list(unido.columns)
    with ruta_json.open("w", encoding="utf-8") as f:
        f.write("[\n")
        primera = True
        for fila in unido.itertuples(index=False, name=None):
            objeto = {col: _nulo(val) for col, val in zip(columnas, fila)}
            if not primera:
                f.write(",\n")
            f.write(json.dumps(objeto, ensure_ascii=False))
            primera = False
        f.write("\n]\n")
    print(f"  {ruta_json}")

    print("\n" + "=" * 78)
    print("RESUMEN")
    print("=" * 78)
    print(f"  Filas totales       : {len(unido):,}")
    print(f"  Columnas totales    : {len(unido.columns)}")
    print(f"  Columnas originales : {len(corpus.columns)}")
    print(f"  Columnas añadidas   : {len(COLUMNAS_NUEVAS)} ({', '.join(COLUMNAS_NUEVAS)})")
    print(f"  Ids únicos          : {unido['tweet_id'].nunique():,}")
    print(f"  Errores de anotación: {int(unido['error_anotacion'].notna().sum()):,}")

    print("\n  Distribución de etiquetas:")
    for etiqueta, n in unido["etiqueta"].value_counts(dropna=False).items():
        print(f"    {str(etiqueta):<15} {n:>7,}  ({100 * n / len(unido):>5.1f} %)")

    print(f"\n  CSV  : {ruta_csv}")
    print(f"  JSON : {ruta_json}")
    print(
        "\n  Nota: Excel puede truncar los identificadores largos al abrir el CSV; "
        "importalo con la columna tweet_id como Texto."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
