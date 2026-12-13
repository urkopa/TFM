"""Muestreo aleatorio estratificado del corpus de tuits.

Estrategia
----------
Estrato = cuenta (username) × legislatura.
Se extraen exactamente `N_POR_ESTRATO` tuits por estrato (asignación igual),
con semilla fija para garantizar reproducibilidad.
En los estratos con menos tuits que el límite se toman todos.

Este diseño garantiza que todos los ministros y todas las legislaturas tienen
el mismo peso en la muestra, lo que hace comparables los resultados entre
cuentas independientemente de la actividad de cada cuenta.

Total esperado: 46 estratos × 10 tuits = 460 tuits
(algunos estratos pequeños aportan menos de 10, ver informe).

Salida
------
data/interim/muestra_estratificada.parquet
data/interim/muestra_estratificada_informe.csv   ← tabla resumen legible

Uso
---
    python scripts/muestreo_estratificado.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from tuits_ia.config import cargar_config  # noqa: E402
from tuits_ia.io import escribir_tabla  # noqa: E402
from tuits_ia.logging_utils import configurar_logging  # noqa: E402

# ── Parámetros ────────────────────────────────────────────────────────────────
N_POR_ESTRATO = 10
RUTA_ENTRADA = RAIZ / "data" / "raw" / "Ministros_XIV_XV.csv"
NOMBRE_SALIDA = "muestra_estratificada"
COLUMNAS_ESTRATO = ["username", "legislatura"]
# ─────────────────────────────────────────────────────────────────────────────


def main() -> int:
    cfg = cargar_config()
    logger = configurar_logging(cfg)
    semilla = cfg.semilla

    logger.info("Cargando corpus: %s", RUTA_ENTRADA)
    df = pd.read_csv(RUTA_ENTRADA, dtype={"id": str, "in_reply_to_tweet_id_str": str,
                                           "conversation_id_str": str, "user_id": str,
                                           "in_reply_to_user_id_str": str})
    logger.info("Corpus cargado: %d filas, %d columnas", len(df), df.shape[1])

    # ── Muestreo estratificado ────────────────────────────────────────────────
    partes: list[pd.DataFrame] = []
    resumen: list[dict] = []

    for (usuario, legislatura), grupo in df.groupby(COLUMNAS_ESTRATO, sort=True):
        disponibles = len(grupo)
        n = min(disponibles, N_POR_ESTRATO)
        muestra = grupo.sample(n=n, random_state=semilla, replace=False)
        partes.append(muestra)
        resumen.append(
            {
                "username": usuario,
                "legislatura": legislatura,
                "tuits_disponibles": disponibles,
                "tuits_muestreados": n,
                "muestreo_completo": disponibles <= N_POR_ESTRATO,
            }
        )
        logger.info("  %s / %s : %d/%d tuits", usuario, legislatura, n, disponibles)

    muestra_total = pd.concat(partes, ignore_index=True)
    df_resumen = pd.DataFrame(resumen)

    # ── Guardar ───────────────────────────────────────────────────────────────
    destino_parquet = cfg.ruta("datos_interim") / f"{NOMBRE_SALIDA}.parquet"
    destino_informe = cfg.ruta("datos_interim") / f"{NOMBRE_SALIDA}_informe.csv"

    escribir_tabla(muestra_total, destino_parquet)
    escribir_tabla(df_resumen, destino_informe)

    # ── Resumen en consola ────────────────────────────────────────────────────
    total_estratos = len(df_resumen)
    estratos_completos = df_resumen["muestreo_completo"].sum()
    estratos_muestreados = total_estratos - estratos_completos

    print("\n" + "=" * 60)
    print("MUESTREO ALEATORIO ESTRATIFICADO")
    print("=" * 60)
    print(f"  Corpus de entrada   : {RUTA_ENTRADA.name}")
    print(f"  Total filas corpus  : {len(df):,}")
    print(f"  Estratos            : {total_estratos}  (username × legislatura)")
    print(f"  Límite por estrato  : {N_POR_ESTRATO}")
    print(f"  Estratos íntegros   : {estratos_completos}  (< {N_POR_ESTRATO} tuits)")
    print(f"  Estratos muestreados: {estratos_muestreados}  (≥ {N_POR_ESTRATO} tuits)")
    print(f"  SEMILLA ALEATORIA   : {semilla}")
    print(f"  Total muestra       : {len(muestra_total):,}")
    print(f"  Salida parquet      : {destino_parquet}")
    print(f"  Informe CSV         : {destino_informe}")
    print("=" * 60)

    print("\nResumen por estrato:")
    print(df_resumen.to_string(index=False))

    logger.info(
        "Muestreo completado: %d tuits, %d estratos, semilla=%d",
        len(muestra_total), total_estratos, semilla,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
