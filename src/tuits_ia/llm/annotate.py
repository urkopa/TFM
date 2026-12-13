"""Anotación del corpus con LLM, separada del informe.

Regla de oro del proyecto: **el informe nunca llama a un LLM**. La anotación es
un paso previo, explícito y con presupuesto, que escribe resultados en disco.
Quarto solo lee esos resultados.

Tres barreras contra el gasto accidental de tokens:

1. `anotar()` es la única función que habla con un proveedor, y vive fuera de
   los `.qmd`.
2. La caché en disco evita repetir cualquier llamada ya hecha.
3. `presupuesto` aborta la ejecución al superar un número de llamadas reales
   (las que no vienen de caché).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from ..config import Config, cargar_config
from ..io import escribir_jsonl, escribir_tabla, hash_texto
from ..logging_utils import obtener_logger
from ..prompts import Prompt, cargar_prompt
from .cache import CacheLLM, ClaveCache
from .client import ClienteLLM, ClienteSimulado, RespuestaLLM, crear_cliente, modo_offline

logger = obtener_logger(__name__)

_PATRON_BLOQUE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL)


class PresupuestoAgotado(RuntimeError):
    """Se alcanzó el máximo de llamadas reales permitidas."""


class ErrorAnotacion(RuntimeError):
    """La respuesta del modelo no se pudo interpretar o validar."""


@dataclass
class ResultadoAnotacion:
    df: pd.DataFrame
    llamadas_reales: int = 0
    aciertos_cache: int = 0
    errores: int = 0
    ruta: Path | None = None
    detalle_errores: list[str] = field(default_factory=list)

    def resumen(self) -> dict[str, Any]:
        return {
            "filas": len(self.df),
            "llamadas_reales": self.llamadas_reales,
            "aciertos_cache": self.aciertos_cache,
            "errores": self.errores,
        }


def _extraer_json(texto: str) -> dict[str, Any]:
    """Extrae el primer objeto JSON de una respuesta, con o sin bloque markdown."""
    candidatos = [m.group(1) for m in _PATRON_BLOQUE.finditer(texto)]
    candidatos.append(texto)
    for candidato in candidatos:
        candidato = candidato.strip()
        inicio, fin = candidato.find("{"), candidato.rfind("}")
        if inicio == -1 or fin <= inicio:
            continue
        try:
            datos = json.loads(candidato[inicio : fin + 1])
        except json.JSONDecodeError:
            continue
        if isinstance(datos, dict):
            return datos
    raise ErrorAnotacion(f"La respuesta no contiene un objeto JSON válido: {texto[:200]!r}")


def _validar(datos: dict[str, Any], esquema: dict[str, Any] | None) -> None:
    if not esquema:
        return
    try:
        import jsonschema
    except ImportError:  # pragma: no cover
        return
    try:
        jsonschema.validate(datos, esquema)
    except jsonschema.ValidationError as exc:
        raise ErrorAnotacion(f"Salida fuera de esquema: {exc.message}") from exc


def _etiqueta_principal(datos: dict[str, Any], esquema: dict[str, Any] | None) -> str | None:
    """Primera propiedad con `enum` del esquema (tema, valencia...)."""
    if esquema:
        for nombre, definicion in esquema.get("properties", {}).items():
            if "enum" in definicion:
                return str(datos.get(nombre, "")) or None
    for nombre, valor in datos.items():
        if isinstance(valor, str) and nombre not in {"evidencia", "razonamiento"}:
            return valor
    return None


def _cargar_esquema(tarea: dict[str, Any], cfg: Config) -> dict[str, Any] | None:
    nombre = tarea.get("esquema")
    if not nombre:
        return None
    ruta = cfg.ruta("prompts") / nombre
    if not ruta.exists():
        logger.warning("No existe el esquema %s; se anota sin validación", ruta)
        return None
    return json.loads(ruta.read_text(encoding="utf-8"))


def _parametros(cfg: Config) -> dict[str, Any]:
    return {
        "temperatura": cfg.obtener("llm.temperatura", 0.0),
        "max_tokens": cfg.obtener("llm.max_tokens_salida", 1024),
        "semilla": cfg.obtener("llm.semilla", cfg.semilla),
    }


def _resolver_modelo(modelo_id: str, cfg: Config) -> dict[str, Any]:
    for modelo in cfg.obtener("llm.modelos", []):
        if modelo.get("id") == modelo_id:
            return modelo
    disponibles = [m.get("id") for m in cfg.obtener("llm.modelos", [])]
    raise ValueError(f"Modelo '{modelo_id}' no configurado. Disponibles: {disponibles}")


def _resolver_tarea(tarea_id: str, cfg: Config) -> dict[str, Any]:
    for tarea in cfg.obtener("analisis.tareas", []):
        if tarea.get("id") == tarea_id:
            return tarea
    disponibles = [t.get("id") for t in cfg.obtener("analisis.tareas", [])]
    raise ValueError(f"Tarea '{tarea_id}' no configurada. Disponibles: {disponibles}")


def anotar(
    df: pd.DataFrame,
    tarea_id: str,
    modelo_id: str,
    cfg: Config | None = None,
    cliente: ClienteLLM | None = None,
    limite: int | None = None,
    presupuesto: int | None = None,
    salida: str | Path | None = None,
    columna_texto: str = "texto",
    columna_id: str = "tweet_id",
) -> ResultadoAnotacion:
    """Anota un DataFrame y devuelve los resultados sin volver a llamar dos veces.

    Parameters
    ----------
    limite:
        Número máximo de filas a procesar (para muestras piloto).
    presupuesto:
        Número máximo de llamadas **reales** (no cacheadas). Al superarlo se
        detiene la ejecución con `PresupuestoAgotado`.
    salida:
        Ruta del parquet de resultados. Por defecto
        `data/interim/anotaciones/<tarea>__<modelo>.parquet`.
    """
    cfg = cfg or cargar_config()
    tarea = _resolver_tarea(tarea_id, cfg)
    config_modelo = _resolver_modelo(modelo_id, cfg)
    prompt: Prompt = cargar_prompt(tarea["prompt"], cfg)
    esquema = _cargar_esquema(tarea, cfg)
    parametros = _parametros(cfg)

    if columna_texto not in df.columns:
        raise ValueError(f"El DataFrame no tiene la columna de texto '{columna_texto}'")
    if columna_id not in df.columns:
        raise ValueError(f"El DataFrame no tiene la columna de identificador '{columna_id}'")

    trabajo = df.head(limite) if limite else df
    if cliente is None:
        cliente = crear_cliente(config_modelo)

    cache = CacheLLM.desde_config(cfg)
    parametros_hash = hash_texto(json.dumps(parametros, sort_keys=True, ensure_ascii=False), 12)

    filas: list[dict[str, Any]] = []
    resultado = ResultadoAnotacion(df=pd.DataFrame())

    for numero, (_, fila) in enumerate(trabajo.iterrows(), start=1):
        texto = str(fila[columna_texto] or "").strip()
        tweet_id = str(fila[columna_id])
        clave = ClaveCache(
            modelo=modelo_id,
            prompt_hash=prompt.hash,
            texto_hash=hash_texto(texto),
            parametros_hash=parametros_hash,
        )
        base = {
            "tweet_id": tweet_id,
            "tarea": tarea_id,
            "modelo": modelo_id,
            "prompt_hash": prompt.hash,
        }

        guardado = cache.obtener(clave)
        if guardado is not None:
            resultado.aciertos_cache += 1
            datos = guardado["respuesta"].get("datos", {})
            filas.append({**base, **_aplanar(datos, esquema), "error": None, "origen": "cache"})
            continue

        if presupuesto is not None and resultado.llamadas_reales >= presupuesto:
            raise PresupuestoAgotado(
                f"Presupuesto de {presupuesto} llamadas reales agotado en la fila {numero}. "
                "Lo ya anotado está en caché; vuelve a ejecutar para continuar."
            )

        usuario = prompt.texto.replace("{{texto}}", texto)
        sistema = str(prompt.metadatos.get("descripcion", "Anotador de tuits"))
        parametros_llamada = dict(parametros)
        if isinstance(cliente, ClienteSimulado):
            # Solo el cliente simulado necesita el esquema para fabricar una
            # respuesta válida; a los proveedores reales no se les envía.
            parametros_llamada["esquema"] = esquema
        try:
            respuesta: RespuestaLLM = cliente.completar(sistema, usuario, **parametros_llamada)
            resultado.llamadas_reales += 1
            datos = _extraer_json(respuesta.texto)
            _validar(datos, esquema)
        except Exception as exc:  # noqa: BLE001 - se registra y se continúa
            resultado.errores += 1
            resultado.detalle_errores.append(f"{tweet_id}: {exc}")
            logger.warning("Error anotando %s: %s", tweet_id, exc)
            filas.append({**base, "etiqueta": None, "error": str(exc), "origen": "error"})
            continue

        cache.guardar(
            clave,
            {
                "datos": datos,
                "texto_crudo": respuesta.texto,
                "tokens_entrada": respuesta.tokens_entrada,
                "tokens_salida": respuesta.tokens_salida,
                "latencia_ms": respuesta.latencia_ms,
            },
        )
        filas.append({**base, **_aplanar(datos, esquema), "error": None, "origen": "api"})

        if numero % 25 == 0:
            logger.info("Anotados %s/%s (%s llamadas reales)", numero, len(trabajo), resultado.llamadas_reales)

    resultado.df = pd.DataFrame(filas)
    destino = Path(salida) if salida else _ruta_por_defecto(cfg, tarea_id, modelo_id)
    resultado.ruta = escribir_tabla(resultado.df, destino)

    if cfg.obtener("llm.registrar_llamadas", True):
        registro = cfg.ruta_directa(cfg.obtener("llm.fichero_registro", "logs/llamadas_llm.jsonl"))
        escribir_jsonl(
            registro,
            [
                {
                    "tarea": tarea_id,
                    "modelo": modelo_id,
                    "prompt_hash": prompt.hash,
                    "parametros_hash": parametros_hash,
                    **resultado.resumen(),
                }
            ],
            append=True,
        )

    logger.info("Anotación terminada: %s", resultado.resumen())
    return resultado


def _aplanar(datos: dict[str, Any], esquema: dict[str, Any] | None) -> dict[str, Any]:
    return {
        "etiqueta": _etiqueta_principal(datos, esquema),
        "confianza": datos.get("confianza"),
        "evidencia": datos.get("evidencia"),
        "razonamiento": datos.get("razonamiento"),
        "json": json.dumps(datos, ensure_ascii=False),
    }


def _ruta_por_defecto(cfg: Config, tarea_id: str, modelo_id: str) -> Path:
    return cfg.ruta("datos_interim") / "anotaciones" / f"{tarea_id}__{modelo_id}.parquet"


def anotar_fichero(
    entrada: str | Path,
    tarea_id: str,
    modelo_id: str,
    cfg: Config | None = None,
    **kwargs: Any,
) -> ResultadoAnotacion:
    """Igual que `anotar`, leyendo el corpus de un parquet/CSV."""
    from ..io import leer_tabla

    return anotar(leer_tabla(entrada), tarea_id, modelo_id, cfg=cfg, **kwargs)


__all__ = [
    "ErrorAnotacion",
    "PresupuestoAgotado",
    "ResultadoAnotacion",
    "anotar",
    "anotar_fichero",
    "modo_offline",
]
