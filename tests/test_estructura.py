"""Tests de humo de la estructura del proyecto (fase 1)."""

from __future__ import annotations

import json

import pytest

from tuits_ia.config import RAIZ_PROYECTO, cargar_config, reiniciar_cache_config
from tuits_ia.io import escribir_jsonl, hash_texto, leer_jsonl
from tuits_ia.llm import CacheLLM, ClaveCache, ClienteSimulado
from tuits_ia.prompts import cargar_prompt, listar_prompts, registro_prompts


@pytest.fixture()
def cfg():
    reiniciar_cache_config()
    return cargar_config()


def test_config_carga_y_tiene_secciones(cfg):
    assert cfg["project"]["nombre"] == "proyecto_tuits_ia"
    assert cfg.obtener("llm.temperatura") == 0.0
    assert cfg.semilla == 20260101


def test_directorios_se_crean(cfg):
    cfg.asegurar_directorios()
    for ruta in cfg.directorios().values():
        assert ruta.is_dir(), ruta


def test_prompts_activos_existen_y_tienen_hash(cfg):
    prompts = listar_prompts(cfg)
    assert prompts, "debe haber al menos un prompt"
    for prompt in prompts:
        assert len(prompt.hash) == 12
        assert prompt.texto
    registro = registro_prompts(cfg)
    assert registro["tema"] == cargar_prompt("tema_v1.md", cfg).hash


def test_esquemas_json_validos(cfg):
    for esquema in cfg.ruta("prompts").glob("*.schema.json"):
        datos = json.loads(esquema.read_text(encoding="utf-8"))
        assert datos["type"] == "object"


def test_cache_roundtrip(tmp_path):
    cache = CacheLLM(directorio=tmp_path, activa=True)
    clave = ClaveCache(modelo="simulado-v1", prompt_hash="abc", texto_hash=hash_texto("hola"))
    assert cache.obtener(clave) is None
    cache.guardar(clave, {"texto": "respuesta"})
    assert cache.obtener(clave)["respuesta"]["texto"] == "respuesta"
    assert cache.tamano("simulado-v1") == 1
    # Guardar dos veces no duplica
    cache.guardar(clave, {"texto": "otra"})
    assert cache.tamano("simulado-v1") == 1


def test_cliente_simulado_es_determinista():
    cliente = ClienteSimulado()
    a = cliente.completar("sistema", "texto de prueba")
    b = cliente.completar("sistema", "texto de prueba")
    assert a.texto == b.texto
    assert a.proveedor == "simulado"


def test_jsonl_append(tmp_path):
    destino = tmp_path / "x.jsonl"
    escribir_jsonl(destino, [{"a": 1}], append=False)
    escribir_jsonl(destino, [{"a": 2}], append=True)
    assert [r["a"] for r in leer_jsonl(destino)] == [1, 2]


def test_raiz_contiene_ficheros_clave():
    for nombre in ["README.md", "BITACORA.md", "requirements.txt", ".gitignore", "_quarto.yml"]:
        assert (RAIZ_PROYECTO / nombre).exists(), nombre
