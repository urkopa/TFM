"""Genera un corpus de demostración para probar el pipeline sin datos reales.

Uso:
    python scripts/corpus_demo.py
    python -m tuits_ia anotar --entrada data/interim/corpus_demo.parquet \
        --tarea tema --modelo simulado

No sustituye al corpus real: sirve para verificar que la cadena
anotación → caché → informe funciona de extremo a extremo.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from tuits_ia.config import cargar_config  # noqa: E402
from tuits_ia.io import escribir_tabla  # noqa: E402

TUITS = [
    ("Ministra de Sanidad", "sanidad", "Hoy hemos reforzado la atención primaria con 1.200 nuevas plazas."),
    ("Ministro de Economía", "economia", "Los datos de empleo de este trimestre confirman la tendencia positiva."),
    ("Ministra de Educación", "educacion", "Ningún estudiante debe quedarse atrás por su código postal."),
    ("Ministro de Transportes", "institucional", "Inauguramos la nueva conexión ferroviaria entre las dos capitales."),
    ("Ministra de Igualdad", "igualdad", "El machismo no es una opinión: es una violencia que se combate con derechos."),
    ("Ministro de Agricultura", "medioambiente", "La sequía exige una política de agua seria y coordinada."),
    ("Ministra de Vivienda", "vivienda", "El alquiler no puede ser un lujo para quienes trabajan en nuestra ciudad."),
    ("Ministro de Exteriores", "exterior", "España defenderá en Bruselas una respuesta común a la crisis energética."),
    ("Ministra de Defensa", "defensa", "Nuestras fuerzas armadas han participado en el operativo de emergencias."),
    ("Ministro de Cultura", "cultura", "El patrimonio es memoria colectiva y también motor económico."),
]


def main() -> int:
    cfg = cargar_config()
    filas = [
        {
            "tweet_id": f"demo_{i:03d}",
            "usuario": f"ministro_{i:03d}",
            "nombre": f"Ministro/a {i:03d}",
            "cargo": cargo,
            "ministerio": cargo.replace("Ministro de ", "").replace("Ministra de ", ""),
            "legislatura": 15,
            "fecha": pd.Timestamp("2024-01-01", tz="UTC") + pd.Timedelta(days=i),
            "texto": texto,
            "url": f"https://x.com/ejemplo/status/{i}",
            "tema_esperado": tema,
        }
        for i, (cargo, tema, texto) in enumerate(TUITS)
    ]
    destino = cfg.ruta("datos_interim") / "corpus_demo.parquet"
    escribir_tabla(pd.DataFrame(filas), destino)
    print(f"Corpus de demostración: {destino} ({len(filas)} filas)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
