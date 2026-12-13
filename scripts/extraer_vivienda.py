"""Extrae el subconjunto de tuits clasificados como `vivienda` y lo une con el corpus original.

Toma la clasificación temática del corpus completo
(`data/processed/corpus_tema__openrouter_jev.csv`), filtra la etiqueta
`vivienda` y une cada fila con el tuit original de
`data/raw/Ministros_XIV_XV.csv` mediante el identificador `id`, conservado como
texto para no perder precisión en los 19 dígitos.

El resultado permite estudiar quién habla de vivienda y qué difusión alcanza,
porque incorpora:

  - Perfil de la cuenta: nombre visible, seguidores, seguidos, tuits totales,
    antigüedad de la cuenta, localización y tipo de verificación.
  - Métricas de difusión del tuit: respuestas, retuits, «me gusta», citas y
    visualizaciones.
  - Contexto del tuit: fecha, legislatura, idioma, cliente de publicación,
    si es respuesta, cita o retuit, y el enlace permanente.

Además calcula una columna `engagement` (respuestas + retuits + «me gusta» +
citas) y `tasa_engagement` (engagement / seguidores), útiles para comparar
cuentas de tamaño muy distinto.

Uso
---
    python scripts/extraer_vivienda.py
    python scripts/extraer_vivienda.py --etiqueta vivienda --salida-dir data/processed
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]

COLUMNAS_CLASIFICACION = ["tweet_id", "etiqueta", "confianza", "origen"]

COLUMNAS_CORPUS = [
    "id",
    "date",
    "username",
    "user_displayname",
    "text",
    "lang",
    "source",
    "legislatura",
    "reply_count",
    "retweet_count",
    "like_count",
    "quote_count",
    "views_count",
    "followers_count",
    "friends_count",
    "statuses_count",
    "listed_count",
    "created_at",
    "location",
    "user_verified",
    "is_blue_verified",
    "verified_type",
    "is_quote_status",
    "in_reply_to_tweet_id_str",
    "quoted_tweet_username",
    "conversation_id_str",
    "url",
]

METRICAS = ["reply_count", "retweet_count", "like_count", "quote_count", "views_count"]

COLUMNAS_SALIDA = [
    "tweet_id",
    "date",
    "legislatura",
    "username",
    "user_displayname",
    "verified_type",
    "followers_count",
    "text",
    "etiqueta",
    "confianza",
    "reply_count",
    "retweet_count",
    "like_count",
    "quote_count",
    "views_count",
    "engagement",
    "tasa_engagement",
    "es_retuit",
    "es_respuesta",
    "es_cita",
    "quoted_tweet_username",
    "lang",
    "source",
    "location",
    "created_at",
    "url",
]


def _argumentos(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Extrae los tuits de una etiqueta y los une con el corpus original por id."
    )
    parser.add_argument(
        "--etiqueta",
        default="vivienda",
        help="Etiqueta temática a extraer (defecto: vivienda)",
    )
    parser.add_argument(
        "--clasificacion",
        default="data/processed/corpus_tema__openrouter_jev.csv",
        help="CSV de clasificación del corpus",
    )
    parser.add_argument(
        "--corpus",
        default="data/raw/Ministros_XIV_XV.csv",
        help="CSV original del corpus",
    )
    parser.add_argument(
        "--salida-dir",
        default="data/processed",
        help="Directorio de salida (defecto: data/processed)",
    )
    return parser.parse_args(argv)


def _nulo(valor: Any) -> Any:
    if valor is None:
        return None
    if isinstance(valor, float) and pd.isna(valor):
        return None
    return valor


def main(argv: list[str] | None = None) -> int:
    args = _argumentos(argv)

    ruta_clasif = RAIZ / args.clasificacion
    ruta_corpus = RAIZ / args.corpus
    salida_dir = RAIZ / args.salida_dir

    print("=" * 78)
    print(f"EXTRACCION DE LA ETIQUETA '{args.etiqueta}' UNIDA AL CORPUS ORIGINAL")
    print("=" * 78)
    print(f"  Clasificacion : {ruta_clasif}")
    print(f"  Corpus        : {ruta_corpus}")
    print(f"  Salida        : {salida_dir}")

    if not ruta_clasif.exists():
        print(f"\nERROR: no existe el CSV de clasificación: {ruta_clasif}")
        return 2
    if not ruta_corpus.exists():
        print(f"\nERROR: no existe el corpus original: {ruta_corpus}")
        return 2

    clasif = pd.read_csv(
        ruta_clasif, usecols=COLUMNAS_CLASIFICACION, dtype={"tweet_id": str}
    )
    print(f"\n  Filas de clasificación : {len(clasif):,}")

    seleccion = clasif[clasif["etiqueta"] == args.etiqueta].copy()
    print(f"  Filas con '{args.etiqueta}'{' ' * (10 - len(args.etiqueta))}: {len(seleccion):,}")

    if seleccion.empty:
        print(f"\nERROR: no hay tuits con la etiqueta '{args.etiqueta}'.")
        return 2

    corpus = pd.read_csv(
        ruta_corpus,
        usecols=COLUMNAS_CORPUS,
        dtype={
            "id": str,
            "in_reply_to_tweet_id_str": str,
            "conversation_id_str": str,
        },
    )
    corpus = corpus.rename(columns={"id": "tweet_id"})
    corpus["tweet_id"] = corpus["tweet_id"].astype(str)
    print(f"  Filas del corpus       : {len(corpus):,}")

    unido = seleccion.merge(corpus, on="tweet_id", how="left", validate="one_to_one")

    sin_unir = int(unido["username"].isna().sum())
    print(f"  Filas unidas           : {len(unido):,}")
    print(f"  Sin correspondencia    : {sin_unir:,}")
    if sin_unir:
        print("  AVISO: hay filas sin tuit original; revisa que los ids coincidan.")

    for col in METRICAS:
        unido[col] = pd.to_numeric(unido[col], errors="coerce").fillna(0).astype("int64")

    unido["engagement"] = (
        unido["reply_count"]
        + unido["retweet_count"]
        + unido["like_count"]
        + unido["quote_count"]
    )
    seguidores = pd.to_numeric(unido["followers_count"], errors="coerce")
    unido["tasa_engagement"] = (
        (unido["engagement"] / seguidores.replace(0, pd.NA)).round(6)
    )

    texto = unido["text"].astype(str)
    unido["es_retuit"] = texto.str.startswith("RT @")
    unido["es_respuesta"] = unido["in_reply_to_tweet_id_str"].notna()
    unido["es_cita"] = unido["is_quote_status"].astype(str).str.lower().eq("true")

    for col in COLUMNAS_SALIDA:
        if col not in unido.columns:
            unido[col] = None

    tabla = unido[COLUMNAS_SALIDA].copy()
    tabla["tweet_id"] = tabla["tweet_id"].astype(str)
    tabla = tabla.sort_values("engagement", ascending=False).reset_index(drop=True)

    salida_dir.mkdir(parents=True, exist_ok=True)
    ruta_salida = salida_dir / f"corpus_{args.etiqueta}__openrouter_jev.csv"
    tabla.to_csv(ruta_salida, index=False, encoding="utf-8-sig", sep=",")

    print("\n" + "=" * 78)
    print("RESUMEN")
    print("=" * 78)
    print(f"  Tuits                 : {len(tabla):,}")
    print(f"  Cuentas distintas     : {tabla['username'].nunique():,}")
    print(f"  Retuits               : {int(tabla['es_retuit'].sum()):,}")
    print(f"  Respuestas            : {int(tabla['es_respuesta'].sum()):,}")
    print(f"  Citas                 : {int(tabla['es_cita'].sum()):,}")
    print(f"  Confianza media       : {tabla['confianza'].mean():.4f}")
    print(f"  Engagement total      : {int(tabla['engagement'].sum()):,}")
    print(f"  Engagement medio      : {tabla['engagement'].mean():,.1f}")
    print(f"  Engagement mediano    : {tabla['engagement'].median():,.1f}")
    print(f"  Visualizaciones total : {int(tabla['views_count'].sum()):,}")

    print("\n  Tuits por legislatura:")
    for leg, n in tabla["legislatura"].value_counts().items():
        print(f"    {leg:<6} {n:>6}")

    print("\n  Las 10 cuentas con más tuits sobre vivienda:")
    top_n = (
        tabla.groupby("username")
        .agg(tuits=("tweet_id", "size"), engagement=("engagement", "sum"))
        .sort_values("tuits", ascending=False)
        .head(10)
    )
    for usuario, fila in top_n.iterrows():
        print(f"    {usuario:<22} {int(fila['tuits']):>5} tuits  {int(fila['engagement']):>10,} engagement")

    print("\n  Los 10 tuits con más engagement:")
    top_e = tabla.nlargest(10, "engagement")[["username", "engagement", "like_count", "retweet_count"]]
    for _, fila in top_e.iterrows():
        print(
            f"    {str(fila['username']):<22} eng={int(fila['engagement']):>8,} "
            f"likes={int(fila['like_count']):>7,} rt={int(fila['retweet_count']):>7,}"
        )

    print(f"\n  CSV : {ruta_salida}")
    print(
        "\n  Nota: Excel puede truncar los identificadores largos al abrir el CSV; "
        "importalo con la columna tweet_id como Texto."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
