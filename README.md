# Análisis de los tuits de los ministros del Gobierno de España (XIV y XV legislatura)

Proyecto de fin de máster (TFM) sobre el discurso en X (antes Twitter) de los
ministros y ministras del Gobierno de España durante la **XIV legislatura**
(2020-2023) y la **XV legislatura** (2023-2026 ). El corpus se analiza con técnicas
de procesamiento de lenguaje natural y con la anotación de varios modelos de
lenguaje (LLM), comparando sus resultados entre sí y con una muestra codificada
manualmente.

El proyecto está diseñado para ser **reproducible de principio a fin**: la
configuración vive en YAML, las credenciales en `.env`, las respuestas de los
LLM se cachean en disco y los informes se generan con **Quarto** (el equivalente
en Python a R Markdown).

---

## Estado

| Fase | Contenido | Estado |
|---|---|---|
| 0 | Estructura, configuración, prompts, caché, informes | ✅ completada |
| 1 | Extracción y limpieza del corpus | ⬜ pendiente |
| 2 | Clientes de LLM y anotación | ⬜ pendiente |
| 3 | Análisis, fiabilidad y visualizaciones | ⬜ pendiente |
| 4 | Redacción y defensa del TFM | ⬜ pendiente |

---

## Estructura

```
TFM/
├── README.md                  # este fichero
├── BITACORA.md                # diario de decisiones y ejecuciones
├── _quarto.yml                # proyecto Quarto (informes reproducibles)
├── pyproject.toml             # paquete instalable (pip install -e .)
├── requirements.txt           # dependencias directas
├── requirements.lock.txt      # entorno exacto (pip freeze, se genera al cerrar la fase)
├── pytest.ini                 # configuración de tests
├── .env.example               # plantilla de credenciales
├── .gitignore / .gitattributes
├── config/
│   └── config.yaml            # única fuente de verdad de parámetros y rutas
├── data/
│   ├── raw/                   # volcado original de X, sin tocar
│   ├── interim/               # datos intermedios
│   │   └── llm_responses/     # caché JSONL de respuestas de los LLM
│   └── processed/             # tuits_maestro.parquet (analítico)
├── docs/
│   ├── libro_de_codigos.md    # definición de variables y esquema de anotación
│   └── prompts/               # prompts versionados + esquemas JSON de salida
├── src/tuits_ia/              # paquete Python del proyecto
│   ├── config.py              # carga de YAML/.env, rutas, semilla
│   ├── io.py                  # lectura/escritura de tablas y JSONL
│   ├── prompts.py             # registro y hash de prompts
│   ├── logging_utils.py       # logging a consola y fichero rotado
│   ├── cli.py                 # `python -m tuits_ia check|prompts|modelos|anotar`
│   └── llm/                   # contrato de cliente, caché, anotación y simulado
├── scripts/
│   └── corpus_demo.py         # corpus ficticio para probar el pipeline
├── notebooks/                 # exploración (se versiona el .qmd, no el .ipynb)
├── reports/                   # informes Quarto (.qmd) y _build/ generado
├── tests/                     # tests de humo con pytest
├── logs/                      # proyecto.log y llamadas_llm.jsonl
└── outputs/
    ├── figures/               # figuras exportadas
    └── tables/                # tablas exportadas
```

### Por qué así

- **`config/config.yaml` como única fuente de verdad.** El código no contiene
  rutas ni nombres de modelo; cambiar de modelo o de carpeta no toca el código.
- **`data/` en tres capas (`raw` → `interim` → `processed`).** `raw` es
  inmutable: si algo se rompe, se reprocesa desde ahí sin volver a llamar a la
  API de X.
- **Caché de LLM en `data/interim/llm_responses/`.** Cada respuesta se guarda
  con la clave `modelo + hash(prompt) + hash(texto) + parámetros`. Repetir un
  análisis no cuesta dinero ni cambia resultados.
- **Prompts como artefactos versionados** en `docs/prompts/`, con cabecera YAML
  y hash SHA-256 que se registra en cada llamada.
- **Quarto en la raíz** con `freeze: auto`: los informes se regeneran solos y
  los resultados se congelan para que el PDF/HTML sea estable.
- **`src/tuits_ia/`** en lugar de scripts sueltos: se puede importar desde
  notebooks, tests y Quarto sin duplicar código.

---

## Requisitos

- Python 3.11 o superior (probado con 3.14).
- [Quarto](https://quarto.org/docs/get-started/) 1.4 o superior.
- Una clave de API del proveedor de LLM que se vaya a usar (opcional en la
  fase 0: el cliente `simulado` funciona sin red).

En Windows, Quarto suele instalarse en
`%LOCALAPPDATA%\Programs\Quarto\bin`. Si `quarto` no responde en la terminal,
añade esa carpeta al `PATH`.

---

## Puesta en marcha

En **PowerShell** (Windows):

```powershell
# 1. Entorno virtual
python -m venv .venv
.\.venv\Scripts\Activate.ps1
# Si da error de "ejecución de scripts deshabilitada", una sola vez:
#   Set-ExecutionPolicy -Scope CurrentUser RemoteSigned

# 2. Dependencias
pip install -r requirements.txt
pip install -e .                # instala el paquete tuits_ia en modo editable

# 3. Credenciales
Copy-Item .env.example .env     # y rellena las claves que uses

# 4. Comprobar que todo está en su sitio
python -m tuits_ia check

# 5. Tests
pytest

# 6. Informe (con el entorno activado)
& "$env:LOCALAPPDATA\Programs\Quarto\bin\quarto.exe" render
```

En PowerShell, `%LOCALAPPDATA%` no se expande (es sintaxis de cmd.exe) y para
ejecutar una ruta entre comillas hace falta el operador `&`. Si añades la
carpeta de Quarto al `PATH`, basta con `quarto render`.

En macOS / Linux: `source .venv/bin/activate` y `cp .env.example .env`.

Los avisos en rojo `NativeCommandError` que muestra PowerShell al usar pip no
son errores: es texto que pip envía por stderr (por ejemplo, el aviso de nueva
versión de pip). El resultado real es la línea `Successfully installed ...`.

El informe se genera en `reports/_build/reports/index.html`.

`pip install -e .` es lo que permite `python -m tuits_ia` y `tuits-ia` desde
cualquier carpeta. Sin él, los tests siguen funcionando (`pytest.ini` añade
`src` al `PYTHONPATH`) y Quarto también (el `.qmd` inserta `src` en `sys.path`),
pero la CLI no se resuelve.

`python -m tuits_ia check` valida la configuración, crea las carpetas que
falten, comprueba que los prompts de las tareas activas existen y avisa de las
variables de entorno que faltan (sin imprimir su valor).

---

## Cómo evitar gastar tokens al renderizar

El informe **nunca** llama a un LLM. La anotación es un paso aparte que escribe
resultados en disco, y Quarto solo los lee. Hay cuatro barreras:

| Barrera | Qué hace | Dónde |
|---|---|---|
| Separación de fases | `anotar` es el único comando que habla con un proveedor | `src/tuits_ia/llm/annotate.py` |
| Caché en disco | una respuesta por `modelo + prompt + texto + parámetros` | `data/interim/llm_responses/` |
| Presupuesto | aborta al superar N llamadas reales | `--presupuesto` |
| Modo offline | bloquea cualquier proveedor real y falla en vez de gastar | `PROJECT_OFFLINE=1` |

Además, Quarto usa `freeze: auto`: si el `.qmd` no cambia, no ejecuta nada y
sirve el resultado congelado de `_freeze/`.

Flujo de trabajo:

```powershell
# 1. Anotar una muestra piloto (gasta tokens una sola vez)
python -m tuits_ia anotar --entrada data\processed\tuits_maestro.parquet `
    --tarea tema --modelo openai_gpt4o_mini --limite 200 --presupuesto 200

# 2. Repetir sin coste: todo sale de caché
python -m tuits_ia anotar --entrada data\processed\tuits_maestro.parquet `
    --tarea tema --modelo openai_gpt4o_mini --presupuesto 0

# 3. Renderizar el informe (no hay ninguna llamada a la API)
quarto render
```

El `.qmd` fija `PROJECT_OFFLINE=1` al arrancar, así que si algún chunk intentara
una llamada real, el render fallaría con un error claro en vez de consumir
crédito.

Para el corpus de demostración, sin datos reales ni claves:

```powershell
python scripts\corpus_demo.py
python -m tuits_ia anotar --entrada data\interim\corpus_demo.parquet --tarea tema --modelo simulado
quarto render
```

---

## Reproducibilidad

1. **Semilla única** (`project.semilla`) fijada en `random`, `numpy` y
   `PYTHONHASHSEED` mediante `Config.fijar_semilla()`.
2. **Temperatura 0** y `semilla` enviada al proveedor cuando lo soporta.
3. **Caché obligatoria** de respuestas: `llm.cache: true`.
4. **Registro de llamadas** en `logs/llamadas_llm.jsonl` (modelo, versión,
   hash del prompt, tokens, latencia, coste estimado).
5. **Entorno congelado** en `requirements.lock.txt`, generado con
   `pip freeze > requirements.lock.txt` cuando se cierre la fase de dependencias.
6. **Informes con `freeze: auto`** en Quarto: el HTML no cambia si no cambia
   el código, y la carpeta `_freeze/` se versiona.
7. **Bitácora** con cada decisión metodológica y cada ejecución relevante.

Para regenerar el entorno exacto:

```bash
pip install -r requirements.lock.txt
```

---

## Datos, ética y aspectos legales

- Los tuits son **contenido público**, pero se tratan como datos personales:
  se analizan solo cuentas de cargos públicos en ejercicio de su función y no se
  publican perfiles individuales más allá de lo necesario para el análisis.
- Se respetan las **condiciones de uso de la API de X** y el **RGPD**: no se
  redistribuyen los textos completos en el repositorio; `data/` está ignorado
  por git y solo se versionan agregados y metadatos.
- Los identificadores (`tweet_id`) permiten reconstruir el corpus sin
  redistribuirlo.
- El uso de LLM se declara en el informe, junto con la versión exacta del modelo
  y el hash del prompt empleado.

---

## Hoja de ruta

- [ ] Cerrar la lista de ministros y carteras por legislatura.
- [ ] Extraer el corpus y guardarlo en `data/raw/` con un manifiesto
      (`fecha`, `fuente`, `n_tuits`, `hash`).
- [ ] Construir `data/processed/tuits_maestro.parquet` según el contrato de
      columnas del libro de códigos.
- [ ] Implementar los clientes reales de LLM sobre el `Protocol ClienteLLM`.
- [ ] Anotar una muestra piloto (200 tuits) y medir fiabilidad
      (Krippendorff α, Cohen κ).
- [ ] Análisis descriptivo, comparación entre modelos y análisis temático.
- [ ] Redactar el informe final en `reports/`.

---

## Autoría

Urko Peña Alonso — proyecto de fin de máster.
