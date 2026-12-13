"""Clasifica la muestra estratificada con typesafe/jev-1.13 (OpenRouter Decisions API).

jev-1.13 es un modelo de decisiones estructuradas, NO un modelo de chat. Llama al
endpoint /api/alpha/decisions en lugar de /chat/completions. Devuelve respuestas
tipadas (choice, score) con probabilidades, sin texto libre.

Consecuencias para las columnas de salida:
  - `etiqueta`    : categoria tematica elegida por el modelo  (si disponible)
  - `confianza`   : probabilidad de la opcion ganadora        (si disponible)
  - `evidencia`   : VACIO -- jev-1.13 no genera texto         (box requiere jev-1.14+)
  - `razonamiento`: VACIO -- jev-1.13 no genera texto

La clave se lee de `.env` (variable OPENROUTER_API_KEY).

Uso
---
    python scripts/clasificar_muestra_jev.py
    python scripts/clasificar_muestra_jev.py --entrada data/interim/muestra_estratificada.parquet
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import pandas as pd
import requests
from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parents[1]

MODELO_JEV = "typesafe/jev-1.13"
ENDPOINT = "https://openrouter.ai/api/alpha/decisions"
API_KEY_ENV = "OPENROUTER_API_KEY"

COLUMNAS_CSV = [
    "tweet_id",
    "username",
    "legislatura",
    "date",
    "texto",
    "etiqueta",
    "confianza",
    "evidencia",
    "razonamiento",
    "origen",
    "error",
]

TEMAS_CRITERIOS: dict[str, str] = {
    "economia":      "Presupuestos, inflacion, salarios, pensiones, mercado laboral, crecimiento economico.",
    "sanidad":       "Sistema sanitario, salud publica, profesionales sanitarios, medicamentos, hospitales.",
    "educacion":     "Escuelas, universidades, becas, curriculo, formacion profesional.",
    "vivienda":      "Alquiler, compraventa de vivienda, suelo, politica habitacional, acceso a la vivienda.",
    "igualdad":      "Genero, LGTBI, discapacidad, derechos civiles, feminismo, violencia machista.",
    "territorio":    "Autonomias, financiacion territorial, amnistia, Constitucion, competencias regionales.",
    "exterior":      "Union Europea, diplomacia, cooperacion internacional, conflictos exteriores.",
    "defensa":       "Fuerzas armadas, seguridad interior, emergencias, terrorismo, policia.",
    "medioambiente": "Clima, transicion energetica, agua, biodiversidad, sostenibilidad ambiental.",
    "cultura":       "Patrimonio cultural, industria cultural, deporte, turismo, lengua.",
    "institucional": "Actos oficiales, nombramientos, homenajes, condolencias, protocolo de Estado.",
    "partidista":    "Critica a la oposicion, campana electoral, estrategia de partido, debate politico interno.",
    "personal":      "Vida privada del ministro, opiniones personales ajenas a su cartera ministerial.",
    "otro":          "El tuit no encaja claramente en ninguna de las categorias anteriores.",
}

CONFIANZA_CRITERIOS: list[str] = [
    "El tema es muy ambiguo o imposible de determinar con el texto disponible.",
    "El tema es posible pero existen dudas importantes.",
    "El tema es bastante claro aunque hay alguna ambiguedad menor.",
    "El tema es completamente inequivoco y no admite otra interpretacion.",
]


def _argumentos(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Clasifica la muestra con jev-1.13 (OpenRouter Decisions API)."
    )
    parser.add_argument(
        "--entrada",
        default="data/interim/muestra_estratificada.parquet",
        help="Parquet de entrada (defecto: data/interim/muestra_estratificada.parquet)",
    )
    parser.add_argument(
        "--salida-dir",
        default="data/processed",
        help="Directorio de salida (defecto: data/processed)",
    )
    parser.add_argument(
        "--espera",
        type=float,
        default=0.5,
        help="Segundos de espera entre llamadas (defecto: 0.5)",
    )
    parser.add_argument(
        "--max-reintentos",
        type=int,
        default=3,
        help="Reintentos en caso de error temporal (defecto: 3)",
    )
    return parser.parse_args(argv)


def _cargar_entorno() -> str:
    load_dotenv(RAIZ / ".env", override=False)
    clave = os.environ.get(API_KEY_ENV, "").strip()
    if not clave:
        load_dotenv(RAIZ / ".venv" / ".env", override=False)
        clave = os.environ.get(API_KEY_ENV, "").strip()
    return clave


def _estado_clave(clave: str) -> str:
    if not clave:
        return "no definida"
    return f"definida ({len(clave)} caracteres)"


def _llamar_decisions(
    texto: str,
    clave: str,
    timeout: float = 90.0,
    max_reintentos: int = 3,
    espera: float = 0.5,
) -> dict[str, Any]:
    payload = {
        "model": MODELO_JEV,
        "state": texto,
        "questions": {
            "tema": {
                "type": "choice",
                "instructions": (
                    "Cual es el tema principal de este tuit publicado por un ministro "
                    "o ministra del Gobierno de Espana? Elige una unica categoria."
                ),
                "criteria": TEMAS_CRITERIOS,
            },
            "confianza": {
                "type": "score",
                "instructions": "Con que claridad queda determinado el tema principal del tuit?",
                "criteria": CONFIANZA_CRITERIOS,
            },
        },
    }
    headers = {
        "Authorization": f"Bearer {clave}",
        "Content-Type": "application/json",
    }

    ultimo_error: Exception | None = None
    for intento in range(1, max_reintentos + 1):
        try:
            r = requests.post(ENDPOINT, headers=headers, json=payload, timeout=timeout)
            if r.status_code == 429:
                time.sleep(espera * (2 ** intento))
                continue
            r.raise_for_status()
            return r.json()
        except requests.RequestException as exc:
            ultimo_error = exc
            if intento < max_reintentos:
                time.sleep(espera * intento)

    raise RuntimeError(f"Fallo tras {max_reintentos} intentos: {ultimo_error}")


def _parsear_respuesta(datos: dict[str, Any]) -> tuple[str | None, float | None]:
    answers = datos.get("answers", {})

    tema_ans = answers.get("tema", {})
    etiqueta = tema_ans.get("choice")
    confianza_tema = tema_ans.get("confidence")

    conf_ans = answers.get("confianza", {})
    score_raw = conf_ans.get("score")
    max_nivel = len(CONFIANZA_CRITERIOS) - 1
    confianza_score = round(score_raw / max_nivel, 4) if score_raw is not None else None

    if confianza_tema is not None and confianza_score is not None:
        confianza: float | None = round((confianza_tema + confianza_score) / 2, 4)
    elif confianza_tema is not None:
        confianza = round(confianza_tema, 4)
    elif confianza_score is not None:
        confianza = confianza_score
    else:
        confianza = None

    return etiqueta, confianza


def _ruta_cache() -> Path:
    cache_dir = RAIZ / "data" / "interim" / "llm_responses"
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir / "openrouter_jev.jsonl"


def _leer_cache(ruta: Path) -> dict[str, dict[str, Any]]:
    cache: dict[str, dict[str, Any]] = {}
    if not ruta.exists():
        return cache
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea:
            continue
        try:
            entrada = json.loads(linea)
            tid = entrada.get("tweet_id")
            if tid:
                cache[str(tid)] = entrada
        except json.JSONDecodeError:
            continue
    return cache


def _guardar_cache(ruta: Path, tweet_id: str, registro: dict[str, Any]) -> None:
    with ruta.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"tweet_id": tweet_id, **registro}, ensure_ascii=False) + "\n")


def _verificar_integridad(df: pd.DataFrame) -> bool:
    ids = df["tweet_id"].astype(str)
    duplicados = int(ids.duplicated().sum())
    vacios = int((df["texto"].astype(str).str.strip() == "").sum())
    print(f"  Filas           : {len(df)}")
    print(f"  Ids unicos      : {ids.nunique()} (duplicados: {duplicados})")
    print(f"  Textos vacios   : {vacios}")
    if duplicados:
        print("\nERROR: hay identificadores repetidos en la muestra.")
        return False
    if vacios:
        print("  AVISO: textos vacios se clasificaran como 'otro' con confianza 0.")
    return True


def _nulo(valor: Any) -> Any:
    if valor is None:
        return None
    if isinstance(valor, float) and pd.isna(valor):
        return None
    return valor


def _escribir_salidas(
    registros: list[dict[str, Any]], df_orig: pd.DataFrame, salida_dir: Path
) -> tuple[Path, Path]:
    salida_dir.mkdir(parents=True, exist_ok=True)
    base = "muestra_estratificada_tema__openrouter_jev"
    ruta_csv = salida_dir / f"{base}.csv"
    ruta_json = salida_dir / f"{base}.json"

    df_res = pd.DataFrame(registros)
    df_res["tweet_id"] = df_res["tweet_id"].astype(str)
    df_orig = df_orig.copy()
    df_orig["tweet_id"] = df_orig["tweet_id"].astype(str)

    unido = df_orig.merge(df_res, on="tweet_id", how="left")

    for col in COLUMNAS_CSV:
        if col not in unido.columns:
            unido[col] = None

    tabla = unido[COLUMNAS_CSV].copy()
    tabla["tweet_id"] = tabla["tweet_id"].astype(str)
    tabla.to_csv(ruta_csv, index=False, encoding="utf-8-sig", sep=",")

    objetos: list[dict[str, Any]] = []
    for _, fila in unido.iterrows():
        objetos.append(
            {
                "tweet_id": str(fila["tweet_id"]),
                "username": _nulo(fila.get("username")),
                "legislatura": _nulo(fila.get("legislatura")),
                "date": _nulo(fila.get("date")),
                "texto": _nulo(fila.get("texto")),
                "anotacion": {
                    "tema": _nulo(fila.get("etiqueta")),
                    "confianza": _nulo(fila.get("confianza")),
                    "evidencia": None,
                    "razonamiento": None,
                },
                "origen": _nulo(fila.get("origen")),
                "error": _nulo(fila.get("error")),
                "modelo": MODELO_JEV,
            }
        )
    ruta_json.write_text(json.dumps(objetos, ensure_ascii=False, indent=2), encoding="utf-8")
    return ruta_csv, ruta_json


def main(argv: list[str] | None = None) -> int:
    args = _argumentos(argv)
    clave = _cargar_entorno()

    ruta_entrada = RAIZ / args.entrada
    salida_dir = RAIZ / args.salida_dir
    ruta_cache = _ruta_cache()

    print("=" * 78)
    print("CLASIFICACION CON jev-1.13 (OpenRouter Decisions API)")
    print("=" * 78)
    print(f"  Modelo          : {MODELO_JEV}")
    print(f"  Endpoint        : {ENDPOINT}")
    print(f"  Clave           : {API_KEY_ENV} {_estado_clave(clave)}")
    print(f"  Entrada         : {ruta_entrada}")
    print(f"  Salida          : {salida_dir}")
    print(f"  Cache           : {ruta_cache}")
    print()
    print("  NOTA: jev-1.13 no genera texto libre.")
    print("        'evidencia' y 'razonamiento' estaran vacios en el CSV.")

    if not clave:
        print(f"\nERROR: falta la variable '{API_KEY_ENV}' en .env")
        return 2

    if not ruta_entrada.exists():
        print(f"\nERROR: no se encuentra el fichero de entrada: {ruta_entrada}")
        return 2

    df = pd.read_parquet(ruta_entrada)
    if "id" in df.columns and "tweet_id" not in df.columns:
        df = df.rename(columns={"id": "tweet_id"})
    if "text" in df.columns and "texto" not in df.columns:
        df = df.rename(columns={"text": "texto"})
    df["tweet_id"] = df["tweet_id"].astype(str)

    print("\nVERIFICACION DE INTEGRIDAD")
    if not _verificar_integridad(df):
        return 2

    cache = _leer_cache(ruta_cache)
    print(f"\n  Entradas en cache: {len(cache)}")

    registros: list[dict[str, Any]] = []
    llamadas_reales = 0
    aciertos_cache = 0
    errores = 0
    errores_detalle: list[str] = []

    total = len(df)
    print(f"\nAnotando {total} tuits...")
    print("-" * 78)

    for i, (_, fila) in enumerate(df.iterrows(), start=1):
        tweet_id = str(fila["tweet_id"])
        texto = str(fila.get("texto") or "").strip()

        if tweet_id in cache:
            entrada_cache = cache[tweet_id]
            registros.append(
                {
                    "tweet_id": tweet_id,
                    "etiqueta": entrada_cache.get("etiqueta"),
                    "confianza": entrada_cache.get("confianza"),
                    "evidencia": None,
                    "razonamiento": None,
                    "origen": "cache",
                    "error": None,
                }
            )
            aciertos_cache += 1
            if i % 50 == 0:
                print(f"  [{i}/{total}] {aciertos_cache} cache / {llamadas_reales} API / {errores} errores")
            continue

        if not texto:
            registros.append(
                {
                    "tweet_id": tweet_id,
                    "etiqueta": "otro",
                    "confianza": 0.0,
                    "evidencia": None,
                    "razonamiento": None,
                    "origen": "vacio",
                    "error": None,
                }
            )
            continue

        try:
            respuesta_json = _llamar_decisions(
                texto,
                clave,
                max_reintentos=args.max_reintentos,
                espera=args.espera,
            )
            etiqueta, confianza = _parsear_respuesta(respuesta_json)
            llamadas_reales += 1

            registro_cache = {
                "etiqueta": etiqueta,
                "confianza": confianza,
                "respuesta_cruda": respuesta_json,
            }
            _guardar_cache(ruta_cache, tweet_id, registro_cache)
            cache[tweet_id] = registro_cache

            registros.append(
                {
                    "tweet_id": tweet_id,
                    "etiqueta": etiqueta,
                    "confianza": confianza,
                    "evidencia": None,
                    "razonamiento": None,
                    "origen": "api",
                    "error": None,
                }
            )
        except Exception as exc:  # noqa: BLE001
            errores += 1
            msg = str(exc)
            errores_detalle.append(f"{tweet_id}: {msg}")
            print(f"  ERROR [{tweet_id}]: {msg[:120]}")
            registros.append(
                {
                    "tweet_id": tweet_id,
                    "etiqueta": None,
                    "confianza": None,
                    "evidencia": None,
                    "razonamiento": None,
                    "origen": "error",
                    "error": msg,
                }
            )

        if i % 50 == 0:
            print(f"  [{i}/{total}] {aciertos_cache} cache / {llamadas_reales} API / {errores} errores")

        time.sleep(args.espera)

    print(f"  [{total}/{total}] Completado.")
    print("-" * 78)

    ruta_csv, ruta_json = _escribir_salidas(registros, df, salida_dir)

    print("\n" + "=" * 78)
    print("RESUMEN")
    print("=" * 78)
    print(f"  Filas totales   : {total}")
    print(f"  Llamadas reales : {llamadas_reales}")
    print(f"  Aciertos cache  : {aciertos_cache}")
    print(f"  Errores         : {errores}")

    df_res = pd.DataFrame(registros)
    if "etiqueta" in df_res.columns:
        print("\n  Distribucion de etiquetas:")
        for etiqueta, conteo in df_res["etiqueta"].value_counts(dropna=False).items():
            print(f"    {str(etiqueta):<15} {conteo}")

    if errores_detalle:
        print(f"\n  Primeros {min(5, len(errores_detalle))} errores:")
        for detalle in errores_detalle[:5]:
            print(f"    {detalle[:120]}")

    print(f"\n  CSV             : {ruta_csv}")
    print(f"  JSON            : {ruta_json}")
    print(f"  Cache           : {ruta_cache}")
    print(
        "\n  Nota: Excel puede truncar los identificadores largos al abrir el CSV; "
        "importalo con la columna tweet_id como Texto."
    )
    return 0 if errores == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
