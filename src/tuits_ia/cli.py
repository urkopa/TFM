"""CLI mínima del proyecto.

Uso:
    python -m tuits_ia check          # valida configuración, rutas, prompts y claves
    python -m tuits_ia prompts        # lista prompts y sus hashes
    python -m tuits_ia modelos        # lista modelos configurados
"""

from __future__ import annotations

import argparse
import os
import platform
import sys
from pathlib import Path

from . import __version__
from .config import RAIZ_PROYECTO, Config, cargar_config
from .prompts import ErrorPrompt, cargar_prompt, listar_prompts


def _enmascarar(valor: str | None) -> str:
    if not valor:
        return "AUSENTE"
    if len(valor) <= 8:
        return "***"
    return f"{valor[:4]}…{valor[-4:]}"


def _imprimir_cabecera(titulo: str) -> None:
    print(f"\n{titulo}")
    print("-" * len(titulo))


def cmd_check(cfg: Config) -> int:
    problemas: list[str] = []

    _imprimir_cabecera("Proyecto")
    print(f"  nombre        : {cfg.obtener('project.nombre')}")
    print(f"  versión       : {__version__}")
    print(f"  raíz          : {RAIZ_PROYECTO}")
    print(f"  configuración : {cfg.origen}")
    print(f"  semilla       : {cfg.semilla}")
    print(f"  python        : {platform.python_version()} ({platform.system()})")

    _imprimir_cabecera("Directorios")
    creadas = cfg.asegurar_directorios()
    for nombre, ruta in cfg.directorios().items():
        estado = "creado" if ruta in creadas else "ok"
        print(f"  [{estado:^6}] {nombre:<16} {ruta.relative_to(RAIZ_PROYECTO)}")

    _imprimir_cabecera("Prompts de tareas activas")
    tareas = [t for t in cfg.obtener("analisis.tareas", []) if t.get("activo")]
    for tarea in tareas:
        try:
            prompt = cargar_prompt(tarea["prompt"], cfg)
            print(f"  [ok] {tarea['id']:<18} {prompt.nombre} v{prompt.version} hash={prompt.hash}")
            esquema = tarea.get("esquema")
            if esquema and not (cfg.ruta("prompts") / esquema).exists():
                problemas.append(f"Falta el esquema '{esquema}' de la tarea '{tarea['id']}'")
                print(f"  [falta] esquema {esquema}")
        except ErrorPrompt as exc:
            problemas.append(str(exc))
            print(f"  [error] {tarea['id']}: {exc}")

    _imprimir_cabecera("Modelos activos")
    for modelo in cfg.obtener("llm.modelos", []):
        if not modelo.get("activo"):
            continue
        variable = modelo.get("api_key_env", "")
        valor = os.environ.get(variable) if variable else None
        print(f"  {modelo['id']:<22} {modelo['proveedor']:<10} {variable or '-':<20} {_enmascarar(valor)}")
        if modelo.get("proveedor") != "simulado" and not valor:
            problemas.append(f"Falta la variable de entorno {variable} para '{modelo['id']}'")

    _imprimir_cabecera("Resultado")
    if problemas:
        print(f"  {len(problemas)} problema(s):")
        for problema in problemas:
            print(f"   - {problema}")
        return 1
    print("  Todo correcto.")
    return 0


def cmd_prompts(cfg: Config) -> int:
    prompts = listar_prompts(cfg)
    if not prompts:
        print("No hay prompts en", cfg.ruta("prompts"))
        return 0
    for prompt in prompts:
        print(f"{prompt.id:<20} v{prompt.version:<3} {prompt.hash}  {prompt.ruta.name}")
    return 0


def cmd_modelos(cfg: Config) -> int:
    for modelo in cfg.obtener("llm.modelos", []):
        estado = "activo" if modelo.get("activo") else "inactivo"
        print(f"{modelo['id']:<22} {modelo['proveedor']:<10} {modelo['modelo']:<28} {estado}")
    return 0


def cmd_anotar(cfg: Config, args: argparse.Namespace) -> int:
    """Anota el corpus. Es el único comando que puede gastar tokens."""
    from .io import leer_tabla
    from .llm.annotate import PresupuestoAgotado, anotar
    from .llm.client import ModoOfflineError

    if args.offline:
        os.environ["PROJECT_OFFLINE"] = "1"
        print("Modo offline activo: solo se servirán respuestas de caché.", flush=True)

    df = leer_tabla(args.entrada)
    print(f"Entrada: {args.entrada} ({len(df)} filas)", flush=True)
    print(f"Tarea: {args.tarea} | Modelo: {args.modelo}", flush=True)
    if args.limite:
        print(f"Límite: {args.limite} filas", flush=True)
    if args.presupuesto is not None:
        print(f"Presupuesto: {args.presupuesto} llamadas reales", flush=True)

    try:
        resultado = anotar(
            df,
            tarea_id=args.tarea,
            modelo_id=args.modelo,
            cfg=cfg,
            limite=args.limite,
            presupuesto=args.presupuesto,
            salida=args.salida,
        )
    except PresupuestoAgotado as exc:
        print(f"\nDETENIDO: {exc}", flush=True)
        return 2
    except ModoOfflineError as exc:
        print(f"\nBLOQUEADO: {exc}", flush=True)
        return 3

    resumen = resultado.resumen()
    print("\nResultado")
    print(f"  filas anotadas   : {resumen['filas']}")
    print(f"  de caché         : {resumen['aciertos_cache']}")
    print(f"  llamadas reales  : {resumen['llamadas_reales']}")
    print(f"  errores          : {resumen['errores']}")
    print(f"  salida           : {resultado.ruta}")
    return 0 if resumen["errores"] == 0 else 1


def construir_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tuits_ia",
        description="Herramientas del proyecto de análisis de tuits (XIV y XV legislatura).",
    )
    parser.add_argument("--config", type=Path, default=None, help="Ruta alternativa al YAML de configuración.")
    sub = parser.add_subparsers(dest="comando", required=True)
    sub.add_parser("check", help="Valida configuración, rutas, prompts y claves de API.")
    sub.add_parser("prompts", help="Lista los prompts y sus hashes.")
    sub.add_parser("modelos", help="Lista los modelos configurados.")

    anotar = sub.add_parser("anotar", help="Anota el corpus con un LLM (gasta tokens si no hay caché).")
    anotar.add_argument("--entrada", required=True, help="Parquet/CSV con el corpus.")
    anotar.add_argument("--tarea", required=True, help="id de la tarea en config.yaml (p. ej. tema).")
    anotar.add_argument("--modelo", required=True, help="id del modelo en config.yaml.")
    anotar.add_argument("--limite", type=int, default=None, help="Máximo de filas a procesar.")
    anotar.add_argument(
        "--presupuesto",
        type=int,
        default=None,
        help="Máximo de llamadas reales (no cacheadas). Se detiene al superarlo.",
    )
    anotar.add_argument("--salida", type=Path, default=None, help="Parquet de resultados.")
    anotar.add_argument(
        "--offline",
        action="store_true",
        help="No llama a ningún proveedor: solo sirve respuestas ya cacheadas.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = construir_parser().parse_args(argv)
    cfg = cargar_config(args.config)
    acciones = {"check": cmd_check, "prompts": cmd_prompts, "modelos": cmd_modelos}
    if args.comando == "anotar":
        return cmd_anotar(cfg, args)
    return acciones[args.comando](cfg)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
