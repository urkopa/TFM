"""Clasifica la muestra estratificada completa con un LLM y publica CSV y JSON.

Anota los 460 tuits de `data/interim/muestra_estratificada.parquet` con la tarea
y el modelo indicados, reutilizando la caché en disco, y escribe dos ficheros en
`data/processed` que conservan el `id` original del tuit (como texto) para poder
unirlos después con el corpus de origen.

La clave se lee de `.env` (variable `OPENAI_API_KEY`) y nunca se imprime su valor.

Uso
---
    python scripts/clasificar_muestra.py
    python scripts/clasificar_muestra.py --tarea tema --modelo openai_gpt4o_mini
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

import pandas as pd
from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from tuits_ia.config import Config, cargar_config  # noqa: E402
from tuits_ia.io import hash_texto, leer_jsonl, leer_tabla  # noqa: E402
from tuits_ia.llm.annotate import PresupuestoAgotado, anotar  # noqa: E402
from tuits_ia.llm.client import crear_cliente, modo_offline  # noqa: E402

# Tarifas de gpt-4o-mini en USD por millón de tokens (estimación).
PRECIO_ENTRADA_USD_M = 0.15
PRECIO_SALIDA_USD_M = 0.60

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


def _argumentos(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Clasifica la muestra estratificada y escribe CSV y JSON en data/processed."
    )
    parser.add_argument("--tarea", default="tema", help="id de la tarea de anotación (defecto: tema)")
    parser.add_argument(
        "--modelo", default="openai_gpt4o_mini", help="id del modelo en config.yaml"
    )
    parser.add_argument(
        "--entrada",
        default="data/interim/muestra_estratificada.parquet",
        help="parquet de entrada (defecto: data/interim/muestra_estratificada.parquet)",
    )
    parser.add_argument(
        "--salida-dir", default="data/processed", help="directorio de salida (defecto: data/processed)"
    )
    return parser.parse_args(argv)


def _cargar_entorno() -> None:
    load_dotenv(RAIZ / ".env", override=False)
    if not os.environ.get("OPENAI_API_KEY", "").strip():
        load_dotenv(RAIZ / ".venv" / ".env", override=False)


def _estado_clave(nombre: str) -> str:
    valor = os.environ.get(nombre, "").strip()
    if not valor:
        return "no definida"
    return f"definida ({len(valor)} caracteres)"


def _resolver_modelo(modelo_id: str, cfg: Config) -> dict[str, Any]:
    for modelo in cfg.obtener("llm.modelos", []):
        if modelo.get("id") == modelo_id:
            return modelo
    disponibles = [m.get("id") for m in cfg.obtener("llm.modelos", [])]
    raise ValueError(f"Modelo '{modelo_id}' no configurado. Disponibles: {disponibles}")


def _traducir_error(texto: str, nombre: str = "") -> str:
    """Traduce un error de OpenAI a un mensaje comprensible en español."""
    minusculas = texto.lower()
    if nombre == "AuthenticationError" or "401" in texto or "invalid_api_key" in minusculas:
        return "Clave de API inválida o revocada (401). Revisa OPENAI_API_KEY."
    if "insufficient_quota" in minusculas:
        return "Sin saldo o cuota agotada en la cuenta de OpenAI (429 insufficient_quota)."
    if nombre == "RateLimitError" or "429" in texto:
        return "Límite de peticiones alcanzado (429). Espera un momento y reintenta."
    if nombre == "NotFoundError" or "model_not_found" in minusculas or "does not exist" in minusculas:
        return "Modelo no disponible para esta clave (404). Revisa 'modelo' en config/config.yaml."
    if nombre == "APIConnectionError" or "connection" in minusculas or "timed out" in minusculas:
        return "No se pudo conectar con la API de OpenAI (red o timeout)."
    return f"{nombre + ': ' if nombre else ''}{texto}"


def _verificar_integridad(df: pd.DataFrame) -> bool:
    """Comprueba ids únicos y textos no vacíos antes de gastar tokens."""
    ids = df["tweet_id"].astype(str)
    duplicados = int(ids.duplicated().sum())
    vacios = int((df["texto"].astype(str).str.strip() == "").sum())
    print(f"  Filas           : {len(df)}")
    print(f"  Ids únicos      : {ids.nunique()} (duplicados: {duplicados})")
    print(f"  Textos vacíos   : {vacios}")
    if duplicados:
        print("\nERROR: hay identificadores repetidos en la muestra; no se puede unir sin ambigüedad.")
        return False
    if vacios:
        print("  AVISO: hay textos vacíos; el prompt los clasificará como 'otro' con confianza 0.")
    return True


def _tokens_cache(cfg: Config, modelo_id: str, textos: list[str]) -> tuple[int, int]:
    """Suma los tokens registrados en caché para los textos de la muestra."""
    hashes = {hash_texto(texto.strip()) for texto in textos}
    entrada = salida = 0
    for registro in leer_jsonl(cfg.ruta("respuestas_llm") / f"{modelo_id}.jsonl"):
        if registro.get("texto_hash") not in hashes:
            continue
        respuesta = registro.get("respuesta", {})
        entrada += int(respuesta.get("tokens_entrada") or 0)
        salida += int(respuesta.get("tokens_salida") or 0)
    return entrada, salida


def _nulo(valor: Any) -> Any:
    if valor is None:
        return None
    if isinstance(valor, float) and pd.isna(valor):
        return None
    return valor


def _escribir_salidas(
    unido: pd.DataFrame, salida_dir: Path, tarea: str, modelo: str
) -> tuple[Path, Path]:
    salida_dir.mkdir(parents=True, exist_ok=True)
    base = f"muestra_estratificada_{tarea}__{modelo}"
    ruta_csv = salida_dir / f"{base}.csv"
    ruta_json = salida_dir / f"{base}.json"

    tabla = unido[COLUMNAS_CSV].copy()
    tabla["tweet_id"] = tabla["tweet_id"].astype(str)
    tabla.to_csv(ruta_csv, index=False, encoding="utf-8-sig", sep=",")

    objetos: list[dict[str, Any]] = []
    for _, fila in unido.iterrows():
        crudo = fila.get("json")
        anotacion = json.loads(crudo) if isinstance(crudo, str) and crudo.strip() else None
        objetos.append(
            {
                "tweet_id": str(fila["tweet_id"]),
                "username": _nulo(fila.get("username")),
                "legislatura": _nulo(fila.get("legislatura")),
                "date": _nulo(fila.get("date")),
                "texto": _nulo(fila.get("texto")),
                "anotacion": anotacion,
                "origen": _nulo(fila.get("origen")),
                "error": _nulo(fila.get("error")),
                "modelo": _nulo(fila.get("modelo")),
                "prompt_hash": _nulo(fila.get("prompt_hash")),
            }
        )
    ruta_json.write_text(json.dumps(objetos, ensure_ascii=False, indent=2), encoding="utf-8")
    return ruta_csv, ruta_json


def main(argv: list[str] | None = None) -> int:
    args = _argumentos(argv)
    _cargar_entorno()
    cfg = cargar_config()
    modelo_cfg = _resolver_modelo(args.modelo, cfg)
    api_key_env = str(modelo_cfg.get("api_key_env") or "OPENAI_API_KEY")
    semilla = int(cfg.obtener("llm.semilla", cfg.semilla))
    timeout = float(cfg.obtener("llm.timeout_segundos", 90))
    max_reintentos = int(cfg.obtener("llm.max_reintentos", 5))

    ruta_entrada = cfg.ruta_directa(args.entrada)
    salida_dir = cfg.ruta_directa(args.salida_dir)

    print("=" * 78)
    print("CLASIFICACIÓN DE LA MUESTRA ESTRATIFICADA")
    print("=" * 78)
    print(f"  Modelo          : {args.modelo} ({modelo_cfg.get('modelo')})")
    print(f"  Tarea           : {args.tarea}")
    print(f"  Clave           : {api_key_env} {_estado_clave(api_key_env)}")
    print(f"  Entrada         : {ruta_entrada}")
    print(f"  Salida          : {salida_dir}")
    print(f"  Semilla         : {semilla}")

    if modo_offline():
        print("\nERROR: PROJECT_OFFLINE está activo; desactívalo para llamar a la API real.")
        return 2

    if not os.environ.get(api_key_env, "").strip():
        print(f"\nERROR: falta la variable de entorno '{api_key_env}' con la clave de API.")
        return 2

    df = leer_tabla(ruta_entrada).rename(columns={"id": "tweet_id", "text": "texto"})
    df["tweet_id"] = df["tweet_id"].astype(str)

    print("\nVERIFICACIÓN DE INTEGRIDAD")
    if not _verificar_integridad(df):
        return 2

    try:
        cliente = crear_cliente(modelo_cfg, timeout=timeout, max_reintentos=max_reintentos)
    except Exception as exc:  # noqa: BLE001 - se informa sin volcar credenciales
        print(f"\nERROR: {_traducir_error(str(exc), type(exc).__name__)}")
        return 1

    salida_parquet = (
        cfg.ruta("datos_interim")
        / "anotaciones"
        / f"muestra_estratificada__{args.tarea}__{args.modelo}.parquet"
    )
    print(f"\nAnotando {len(df)} tuits (presupuesto: {len(df)} llamadas reales)...")
    try:
        resultado = anotar(
            df,
            args.tarea,
            args.modelo,
            cfg=cfg,
            cliente=cliente,
            presupuesto=len(df),
            salida=salida_parquet,
        )
    except PresupuestoAgotado as exc:
        print(f"\nERROR: {exc}")
        return 1
    except Exception as exc:  # noqa: BLE001 - se informa sin volcar credenciales
        print(f"\nERROR: {_traducir_error(str(exc), type(exc).__name__)}")
        return 1

    unido = df.merge(resultado.df, on="tweet_id", how="left")
    if len(unido) != len(df):
        print(f"\nERROR: la unión devolvió {len(unido)} filas en vez de {len(df)}.")
        return 1

    ruta_csv, ruta_json = _escribir_salidas(unido, salida_dir, args.tarea, args.modelo)

    tokens_entrada, tokens_salida = _tokens_cache(
        cfg, args.modelo, [str(t) for t in df["texto"].tolist()]
    )
    coste = tokens_entrada / 1e6 * PRECIO_ENTRADA_USD_M + tokens_salida / 1e6 * PRECIO_SALIDA_USD_M

    print("\n" + "=" * 78)
    print("RESUMEN")
    print("=" * 78)
    print(f"  Filas           : {len(unido)}")
    print(f"  Llamadas reales : {resultado.llamadas_reales}")
    print(f"  Aciertos caché  : {resultado.aciertos_cache}")
    print(f"  Errores         : {resultado.errores}")
    print(f"  Tokens entrada  : {tokens_entrada:,}")
    print(f"  Tokens salida   : {tokens_salida:,}")
    print(
        f"  Coste estimado  : {coste:.6f} USD "
        f"(estimación con gpt-4o-mini: {PRECIO_ENTRADA_USD_M} USD/M entrada, "
        f"{PRECIO_SALIDA_USD_M} USD/M salida)"
    )
    print("\n  Distribución de etiquetas:")
    for etiqueta, conteo in resultado.df["etiqueta"].value_counts(dropna=False).items():
        print(f"    {str(etiqueta):<15} {conteo}")
    if resultado.detalle_errores:
        print("\n  Errores por fila:")
        for detalle in resultado.detalle_errores:
            print(f"    {detalle}")
    print(f"\n  CSV             : {ruta_csv}")
    print(f"  JSON            : {ruta_json}")
    print(f"  Parquet         : {resultado.ruta}")
    print(
        "\n  Nota: Excel puede truncar los identificadores largos al abrir el CSV; "
        "impórtalo con la columna tweet_id como Texto."
    )
    return 0 if resultado.errores == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
