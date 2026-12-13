"""Tests del flujo de anotación: caché, presupuesto y modo offline."""

from __future__ import annotations

import pandas as pd
import pytest

from tuits_ia.config import cargar_config, reiniciar_cache_config
from tuits_ia.llm.annotate import PresupuestoAgotado, anotar
from tuits_ia.llm.client import ModoOfflineError, crear_cliente


@pytest.fixture()
def cfg(tmp_path, monkeypatch):
    """Configuración real, pero con caché y salidas en un directorio temporal."""
    reiniciar_cache_config()
    base = cargar_config()
    datos = {**base.datos}
    datos["rutas"] = {**datos["rutas"], "respuestas_llm": str(tmp_path / "cache")}
    datos["llm"] = {**datos["llm"], "registrar_llamadas": False}
    from tuits_ia.config import Config

    return Config(datos=datos, origen=base.origen)


@pytest.fixture()
def corpus():
    return pd.DataFrame(
        {
            "tweet_id": ["t1", "t2", "t3"],
            "texto": ["Sanidad pública para todos.", "Bajamos el paro.", "Nueva línea de tren."],
        }
    )


def test_anotar_usa_cache_en_la_segunda_pasada(cfg, corpus, tmp_path):
    salida = tmp_path / "anotaciones.parquet"
    primera = anotar(corpus, "tema", "simulado", cfg=cfg, salida=salida)
    assert primera.llamadas_reales == 3
    assert primera.aciertos_cache == 0
    assert primera.errores == 0
    assert len(primera.df) == 3
    assert primera.df["etiqueta"].notna().all()

    segunda = anotar(corpus, "tema", "simulado", cfg=cfg, salida=salida)
    assert segunda.llamadas_reales == 0
    assert segunda.aciertos_cache == 3


def test_presupuesto_detiene_antes_de_gastar(cfg, corpus, tmp_path):
    with pytest.raises(PresupuestoAgotado):
        anotar(corpus, "tema", "simulado", cfg=cfg, presupuesto=1, salida=tmp_path / "x.parquet")


def test_modo_offline_bloquea_proveedor_real(monkeypatch):
    monkeypatch.setenv("PROJECT_OFFLINE", "1")
    with pytest.raises(ModoOfflineError):
        crear_cliente({"id": "x", "proveedor": "openai", "modelo": "gpt-4o-mini"})


def test_simulado_no_se_bloquea_en_offline(monkeypatch):
    monkeypatch.setenv("PROJECT_OFFLINE", "1")
    cliente = crear_cliente({"id": "s", "proveedor": "simulado", "modelo": "simulado-v1"})
    assert cliente.proveedor == "simulado"
