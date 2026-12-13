"""Prueba de conexión real con la API de OpenAI sobre una muestra mínima.

Anota solo `--n` tuits (10 por defecto) de la muestra estratificada, repartidos
entre las legislaturas XIV y XV, y escribe el resultado en un parquet de prueba
distinto del de producción para no mezclar. La caché en disco sí se reutiliza.

La clave se lee de la variable de entorno indicada en config.yaml
(`OPENAI_API_KEY`) y nunca se imprime su valor.

Uso
---
    python scripts/probar_openai.py --solo-conexion
    python scripts/probar_openai.py --n 10
    python scripts/probar_openai.py --n 10 --modelo openai_gpt4o_mini --tarea tema
"""

from __future__ import annotations

import argparse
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
ANCHO_TEXTO = 80


def _argumentos(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Prueba la conexión real con la API de OpenAI.")
    parser.add_argument("--n", type=int, default=10, help="número de tuits a anotar (defecto: 10)")
    parser.add_argument("--modelo", default="openai_gpt4o_mini", help="id del modelo en config.yaml")
    parser.add_argument("--tarea", default="tema", help="id de la tarea de anotación")
    parser.add_argument(
        "--solo-conexion",
        action="store_true",
        help="hace una única llamada mínima ('Responde OK') sin tocar la muestra",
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


def _muestrear(df: pd.DataFrame, n: int, semilla: int) -> pd.DataFrame:
    """Reparte n tuits entre las legislaturas presentes, con semilla fija."""
    legislaturas = sorted(str(v) for v in df["legislatura"].dropna().unique())
    if not legislaturas or n <= 0:
        return df.head(0)
    base, resto = divmod(n, len(legislaturas))
    partes: list[pd.DataFrame] = []
    for posicion, legislatura in enumerate(legislaturas):
        cuota = base + (1 if posicion < resto else 0)
        if cuota <= 0:
            continue
        grupo = df[df["legislatura"].astype(str) == legislatura]
        partes.append(grupo.sample(n=min(cuota, len(grupo)), random_state=semilla, replace=False))
    return pd.concat(partes, ignore_index=True)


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


def _recortar(texto: str) -> str:
    limpio = " ".join(texto.split())
    return limpio if len(limpio) <= ANCHO_TEXTO else limpio[:ANCHO_TEXTO] + "…"


def main(argv: list[str] | None = None) -> int:
    args = _argumentos(argv)
    _cargar_entorno()
    cfg = cargar_config()
    modelo_cfg = _resolver_modelo(args.modelo, cfg)
    api_key_env = str(modelo_cfg.get("api_key_env") or "OPENAI_API_KEY")
    semilla = int(cfg.obtener("llm.semilla", cfg.semilla))
    timeout = float(cfg.obtener("llm.timeout_segundos", 90))
    max_reintentos = int(cfg.obtener("llm.max_reintentos", 5))

    print("=" * 78)
    print("PRUEBA DE CONEXIÓN CON OPENAI")
    print("=" * 78)
    print(f"  Modelo          : {args.modelo} ({modelo_cfg.get('modelo')})")
    print(f"  Tarea           : {args.tarea}")
    print(f"  Clave           : {api_key_env} {_estado_clave(api_key_env)}")
    print(f"  Semilla         : {semilla}")

    if modo_offline():
        print("\nERROR: PROJECT_OFFLINE está activo; desactívalo para llamar a la API real.")
        return 2

    try:
        cliente = crear_cliente(modelo_cfg, timeout=timeout, max_reintentos=max_reintentos)
    except Exception as exc:  # noqa: BLE001 - se informa sin volcar credenciales
        print(f"\nERROR: {_traducir_error(str(exc), type(exc).__name__)}")
        return 1

    if args.solo_conexion:
        try:
            respuesta = cliente.completar(
                "Eres un asistente breve.",
                "Responde OK",
                temperatura=0.0,
                max_tokens=16,
                semilla=semilla,
            )
        except Exception as exc:  # noqa: BLE001 - se informa sin volcar credenciales
            print(f"\nERROR: {_traducir_error(str(exc), type(exc).__name__)}")
            return 1
        print("\nConexión correcta.")
        print(f"  Respuesta : {respuesta.texto.strip()!r}")
        print(f"  Modelo    : {respuesta.crudo.get('model') or respuesta.modelo}")
        print(f"  Latencia  : {respuesta.latencia_ms} ms")
        print(f"  Tokens    : {respuesta.tokens_entrada} entrada / {respuesta.tokens_salida} salida")
        return 0

    ruta_muestra = cfg.ruta_directa(
        str(cfg.obtener("analisis.muestreo.fichero_salida", "data/interim/muestra_estratificada.parquet"))
    )
    df = leer_tabla(ruta_muestra)
    muestra = _muestrear(df, args.n, semilla).rename(columns={"id": "tweet_id", "text": "texto"})
    print(f"  Muestra         : {ruta_muestra.name} ({len(df)} filas) -> {len(muestra)} tuits")

    salida = cfg.ruta("datos_interim") / "anotaciones" / f"prueba_openai__{args.modelo}.parquet"
    try:
        resultado = anotar(
            muestra,
            args.tarea,
            args.modelo,
            cfg=cfg,
            cliente=cliente,
            limite=args.n,
            presupuesto=args.n,
            salida=salida,
        )
    except PresupuestoAgotado as exc:
        print(f"\nERROR: {exc}")
        return 1
    except Exception as exc:  # noqa: BLE001 - se informa sin volcar credenciales
        print(f"\nERROR: {_traducir_error(str(exc), type(exc).__name__)}")
        return 1

    print("\n" + "=" * 78)
    print(f"RESULTADOS ({len(resultado.df)} tuits)")
    print("=" * 78)
    contexto = {
        str(fila["tweet_id"]): (str(fila.get("username", "")), str(fila.get("texto", "")))
        for _, fila in muestra.iterrows()
    }
    for _, fila in resultado.df.iterrows():
        tweet_id = str(fila["tweet_id"])
        usuario, texto = contexto.get(tweet_id, ("", ""))
        print(f"- {tweet_id} | @{usuario} | {_recortar(texto)}")
        if fila.get("error"):
            print(f"    ERROR: {_traducir_error(str(fila['error']))}")
            continue
        confianza = fila.get("confianza")
        valor = f"{float(confianza):.2f}" if pd.notna(confianza) else "n/d"
        print(f"    etiqueta={fila.get('etiqueta')} confianza={valor} origen={fila.get('origen')}")

    tokens_entrada, tokens_salida = _tokens_cache(
        cfg, args.modelo, [str(t) for t in muestra["texto"].tolist()]
    )
    coste = tokens_entrada / 1e6 * PRECIO_ENTRADA_USD_M + tokens_salida / 1e6 * PRECIO_SALIDA_USD_M

    print("\n" + "=" * 78)
    print("RESUMEN")
    print("=" * 78)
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
    print(f"  Salida          : {resultado.ruta}")
    return 0 if resultado.errores == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
