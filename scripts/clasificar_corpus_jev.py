"""Clasifica el corpus completo de ministros con typesafe/jev-1.13 (OpenRouter Decisions API).

Lee data/raw/Ministros_XIV_XV.csv (128 607 tuits), clasifica cada uno usando
el endpoint /api/alpha/decisions de OpenRouter y escribe los resultados en
data/processed/corpus_tema__openrouter_jev.csv y .json.

Columnas del CSV de salida:
  tweet_id, date, username, legislatura, texto, etiqueta, confianza, origen, error

Caracteristicas:
  - Cache en disco: si se interrumpe, al volver a ejecutar retoma donde lo dejo.
  - Guardado periodico: escribe un checkpoint cada N tuits para no perder trabajo.
  - Piloto: --limite 100 para probar con los primeros 100 tuits.

La clave se lee de .env (variable [REDACTED_SECRET:intentionally-withheld;reference-via-env-var-at-runtime]).

Uso
---
    python scripts/clasificar_corpus_jev.py --limite 100       # prueba piloto
    python scripts/clasificar_corpus_jev.py                    # corpus completo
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

COLUMNAS_ENTRADA = ["id", "date", "username", "text", "legislatura"]

COLUMNAS_CSV = [
    "tweet_id",
    "date",
    "username",
    "legislatura",
    "texto",
    "etiqueta",
    "confianza",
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
        description="Clasifica el corpus completo con jev-1.13 (OpenRouter Decisions API)."
    )
    parser.add_argument(
        "--entrada",
        default="data/raw/Ministros_XIV_XV.csv",
        help="CSV de entrada (defecto: data/raw/Ministros_XIV_XV.csv)",
    )
    parser.add_argument(
        "--salida-dir",
        default="data/processed",
        help="Directorio de salida (defecto: data/processed)",
    )
    parser.add_argument(
        "--limite",
        type=int,
        default=None,
        help="Numero maximo de tuits a procesar (para pruebas piloto)",
    )
    parser.add_argument(
        "--espera",
        type=float,
        default=0.3,
        help="Segundos de espera entre llamadas (defecto: 0.3)",
    )
    parser.add_argument(
        "--max-reintentos",
        type=int,
        default=3,
        help="Reintentos en caso de error temporal (defecto: 3)",
    )
    parser.add_argument(
        "--checkpoint",
        type=int,
        default=500,
        help="Guardar CSV parcial cada N tuits (defecto: 500)",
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
    espera: float = 0.3,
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
    return cache_dir / "openrouter_jev_corpus.jsonl"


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


def _nulo(valor: Any) -> Any:
    if valor is None:
        return None
    if isinstance(valor, float) and pd.isna(valor):
        return None
    return valor


def _escribir_csv(registros: list[dict[str, Any]], ruta_csv: Path) -> None:
    df = pd.DataFrame(registros)
    df["tweet_id"] = df["tweet_id"].astype(str)
    for col in COLUMNAS_CSV:
        if col not in df.columns:
            df[col] = None
    df[COLUMNAS_CSV].to_csv(ruta_csv, index=False, encoding="utf-8-sig", sep=",")


def _escribir_json(registros: list[dict[str, Any]], ruta_json: Path) -> None:
    objetos = [
        {
            "tweet_id": str(r.get("tweet_id", "")),
            "date": _nulo(r.get("date")),
            "username": _nulo(r.get("username")),
            "legislatura": _nulo(r.get("legislatura")),
            "texto": _nulo(r.get("texto")),
            "anotacion": {
                "tema": _nulo(r.get("etiqueta")),
                "confianza": _nulo(r.get("confianza")),
                "evidencia": None,
                "razonamiento": None,
            },
            "origen": _nulo(r.get("origen")),
            "error": _nulo(r.get("error")),
            "modelo": MODELO_JEV,
        }
        for r in registros
    ]
    ruta_json.write_text(json.dumps(objetos, ensure_ascii=False, indent=2), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    args = _argumentos(argv)
    clave = _cargar_entorno()

    ruta_entrada = RAIZ / args.entrada
    salida_dir = RAIZ / args.salida_dir
    ruta_cache = _ruta_cache()

    sufijo = f"_piloto{args.limite}" if args.limite else ""
    base = f"corpus_tema__openrouter_jev{sufijo}"
    ruta_csv = salida_dir / f"{base}.csv"
    ruta_json = salida_dir / f"{base}.json"

    print("=" * 78)
    print("CLASIFICACION DEL CORPUS COMPLETO CON jev-1.13 (OpenRouter Decisions API)")
    print("=" * 78)
    print(f"  Modelo          : {MODELO_JEV}")
    print(f"  Clave           : {API_KEY_ENV} {_estado_clave(clave)}")
    print(f"  Entrada         : {ruta_entrada}")
    print(f"  Salida CSV      : {ruta_csv}")
    print(f"  Salida JSON     : {ruta_json}")
    print(f"  Cache           : {ruta_cache}")
    if args.limite:
        print(f"  MODO PILOTO     : primeros {args.limite} tuits")
    print()
    print("  NOTA: 'evidencia' y 'razonamiento' no disponibles en jev-1.13.")

    if not clave:
        print(f"\nERROR: falta la variable '{API_KEY_ENV}' en .env")
        return 2

    if not ruta_entrada.exists():
        print(f"\nERROR: no se encuentra el fichero de entrada: {ruta_entrada}")
        return 2

    print("\nCargando CSV...")
    df = pd.read_csv(
        ruta_entrada,
        usecols=COLUMNAS_ENTRADA,
        dtype={"id": str},
        encoding="utf-8",
    )
    df = df.rename(columns={"id": "tweet_id", "text": "texto"})
    df["tweet_id"] = df["tweet_id"].astype(str)

    if args.limite:
        df = df.head(args.limite)

    total = len(df)
    print(f"  Tuits a procesar: {total:,}")

    cache = _leer_cache(ruta_cache)
    ya_en_cache = sum(1 for tid in df["tweet_id"].astype(str) if tid in cache)
    pendientes = total - ya_en_cache
    print(f"  En cache        : {ya_en_cache:,}")
    print(f"  Pendientes API  : {pendientes:,}")

    if pendientes > 0:
        mins = pendientes * args.espera / 60
        print(f"  Tiempo estimado : ~{mins:.0f} min (a {args.espera}s/tuit)")

    salida_dir.mkdir(parents=True, exist_ok=True)

    registros: list[dict[str, Any]] = []
    llamadas_reales = 0
    aciertos_cache = 0
    errores = 0
    errores_detalle: list[str] = []

    print(f"\nProcesando {total:,} tuits...")
    print("-" * 78)
    t_inicio = time.time()

    for i, (_, fila) in enumerate(df.iterrows(), start=1):
        tweet_id = str(fila["tweet_id"])
        texto = str(fila.get("texto") or "").strip()

        registro_base = {
            "tweet_id": tweet_id,
            "date": _nulo(fila.get("date")),
            "username": _nulo(fila.get("username")),
            "legislatura": _nulo(fila.get("legislatura")),
            "texto": texto,
        }

        if tweet_id in cache:
            entrada_cache = cache[tweet_id]
            registros.append({
                **registro_base,
                "etiqueta": entrada_cache.get("etiqueta"),
                "confianza": entrada_cache.get("confianza"),
                "origen": "cache",
                "error": None,
            })
            aciertos_cache += 1

        elif not texto:
            registros.append({
                **registro_base,
                "etiqueta": "otro",
                "confianza": 0.0,
                "origen": "vacio",
                "error": None,
            })

        else:
            try:
                respuesta_json = _llamar_decisions(
                    texto, clave,
                    max_reintentos=args.max_reintentos,
                    espera=args.espera,
                )
                etiqueta, confianza = _parsear_respuesta(respuesta_json)
                llamadas_reales += 1

                _guardar_cache(ruta_cache, tweet_id, {
                    "etiqueta": etiqueta,
                    "confianza": confianza,
                    "respuesta_cruda": respuesta_json,
                })
                cache[tweet_id] = {"etiqueta": etiqueta, "confianza": confianza}

                registros.append({
                    **registro_base,
                    "etiqueta": etiqueta,
                    "confianza": confianza,
                    "origen": "api",
                    "error": None,
                })
                time.sleep(args.espera)

            except Exception as exc:  # noqa: BLE001
                errores += 1
                msg = str(exc)
                errores_detalle.append(f"{tweet_id}: {msg}")
                print(f"  ERROR [{tweet_id}]: {msg[:100]}")
                registros.append({
                    **registro_base,
                    "etiqueta": None,
                    "confianza": None,
                    "origen": "error",
                    "error": msg,
                })
                time.sleep(args.espera)

        if i % args.checkpoint == 0 or i == total:
            _escribir_csv(registros, ruta_csv)
            _escribir_json(registros, ruta_json)
            elapsed = time.time() - t_inicio
            rate = i / elapsed if elapsed > 0 else 0
            restantes = total - i
            eta_min = (restantes / rate / 60) if rate > 0 else 0
            print(
                f"  [{i:>6}/{total}] cache={aciertos_cache} api={llamadas_reales} "
                f"err={errores} | {rate:.1f} tuits/s | ETA ~{eta_min:.0f} min"
            )

    print(f"  [{total:>6}/{total}] Completado.")
    print("-" * 78)

    _escribir_csv(registros, ruta_csv)
    _escribir_json(registros, ruta_json)

    print("\n" + "=" * 78)
    print("RESUMEN")
    print("=" * 78)
    print(f"  Tuits totales   : {total:,}")
    print(f"  Llamadas reales : {llamadas_reales:,}")
    print(f"  Aciertos cache  : {aciertos_cache:,}")
    print(f"  Errores         : {errores:,}")

    df_res = pd.DataFrame(registros)
    if "etiqueta" in df_res.columns:
        print("\n  Distribucion de etiquetas:")
        for etiqueta, conteo in df_res["etiqueta"].value_counts(dropna=False).items():
            print(f"    {str(etiqueta):<15} {conteo:>6}")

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
