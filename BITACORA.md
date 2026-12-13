# Bitácora del proyecto

Diario de decisiones, ejecuciones y cambios metodológicos. Se escribe **en el
momento**, no al final: es la prueba de trazabilidad del TFM.

## Cómo usar esta bitácora

- Una entrada por sesión de trabajo, con fecha ISO (`AAAA-MM-DD`).
- Cada entrada responde a: qué se hizo, por qué, qué se decidió y qué queda
  pendiente.
- Los cambios de prompt o de modelo se anotan con su hash y su versión.
- Las ejecuciones largas se anotan con comando, duración y resultado.
- No se borran entradas antiguas: si una decisión se revierte, se añade una
  entrada nueva que la sustituye.

Plantilla:

```markdown
## AAAA-MM-DD — Título breve

**Objetivo.** ...
**Hecho.** ...
**Decisiones.** ...
**Incidencias.** ...
**Pendiente.** ...
```

---

## 2026-12-06 — Fase 0: estructura y reproducibilidad

**Objetivo.** Crear el esqueleto del proyecto y dejar operativa la cadena
configuración → datos → LLM → informe.

**Hecho.**

- Estructura de carpetas `config/`, `data/{raw,interim,processed}`, `docs/`,
  `src/`, `notebooks/`, `reports/`, `logs/`, `outputs/{figures,tables}`,
  `tests/`.
- `config/config.yaml` con rutas, corpus, modelos, tareas de anotación,
  fiabilidad, logging y Quarto.
- Paquete `src/tuits_ia/`: carga de configuración y semilla, E/S de tablas y
  JSONL, registro de prompts con hash, logging rotado, CLI `check`.
- Caché de respuestas de LLM en JSONL (`data/interim/llm_responses/`) y cliente
  `simulado` para trabajar sin API.
- Prompts `tema_v1.md` y `tono_v1.md` con sus esquemas JSON.
- Proyecto Quarto (`_quarto.yml`, `reports/index.qmd`) y tests de humo.

**Decisiones.**

1. **Raíz del proyecto = `C:\Users\urkop\src\TFM`**, en lugar de anidar una
   carpeta `proyecto_tuits_ia/`. Motivo: el `.venv` ya existe en esa raíz y
   moverlo rompería el entorno. El nombre del proyecto se conserva en
   `project.nombre` y en el paquete `tuits_ia`.
2. **Quarto en la raíz** con `output-dir: reports/_build` y `freeze: auto`.
   Motivo: un único `quarto render` genera todos los informes y los resultados
   quedan congelados.
3. **Caché por `modelo + hash(prompt) + hash(texto) + parámetros`.** Motivo:
   reproducibilidad y control de coste; cambiar el prompt invalida solo lo
   necesario.
4. **Prompts en `docs/prompts/` con front-matter YAML y hash.** Motivo: el hash
   identifica la versión exacta usada en cada llamada.
5. **`data/` fuera de git** (solo `.gitkeep`). Motivo: tamaño, licencias de X y
   protección de datos.
6. **Formato HTML por defecto en Quarto**; el PDF queda comentado hasta instalar
   TinyTeX.
7. **`pyproject.toml` con instalación editable** (`pip install -e .`) para que
   `python -m tuits_ia` y el entry point `tuits-ia` funcionen desde cualquier
   carpeta, sin depender de `PYTHONPATH`.

**Incidencias.** `quarto` no está en el `PATH` de la terminal; se invoca desde
`%LOCALAPPDATA%\Programs\Quarto\bin\quarto.exe`. Pendiente: añadirlo al `PATH`
del usuario.

**Pendiente.**

- Confirmar la lista de ministros y carteras por legislatura.
- Decidir si se eliminan las respuestas (`corpus.limpieza.eliminar_respuestas`).
- Implementar los clientes reales de LLM (fase 2).

---

## 2026-12-06 — Separación anotación / informe y control de coste

**Objetivo.** Garantizar que renderizar el informe no vuelva a llamar a ningún
LLM y no consuma tokens.

**Hecho.**

- `src/tuits_ia/llm/annotate.py`: función `anotar()` que recorre el corpus, usa
  la caché, valida la salida contra el esquema JSON y escribe un parquet en
  `data/interim/anotaciones/`.
- CLI `python -m tuits_ia anotar` con `--limite`, `--presupuesto`, `--salida` y
  `--offline`.
- `PROJECT_OFFLINE=1`: `crear_cliente()` bloquea cualquier proveedor real con
  `ModoOfflineError`. El `.qmd` lo activa al arrancar.
- `ClienteSimulado` devuelve un JSON válido construido desde el esquema, para
  probar la cadena completa sin red.
- `scripts/corpus_demo.py`: corpus ficticio de 10 tuits.
- `reports/index.qmd`: sección de resultados que solo lee parquet.
- Tests nuevos en `tests/test_anotacion.py` (caché, presupuesto, offline).

**Decisiones.**

1. **El informe no importa clientes de LLM.** Solo lee parquet. Es la garantía
   estructural, no una convención.
2. **`--presupuesto` cuenta llamadas reales, no filas.** Las respuestas de caché
   no consumen presupuesto, así que se puede reprocesar un corpus ya anotado con
   `--presupuesto 0`.
3. **Se descartó `execute.cache: true` de Quarto.** Exige `jupyter-cache` y que
   Quarto encuentre el intérprete correcto; `freeze: auto` ya evita
   re-ejecuciones y no añade dependencias.
4. **En Jupyter, la expresión que se muestra debe estar a nivel de celda.** Una
   expresión dentro de un `if/else` no se renderiza; por eso la tabla de
   anotaciones salía vacía aunque los datos existían. Se corrigió asignando a
   una variable y dejándola como última línea.

**Verificación.**

- `pytest`: 12 tests correctos.
- `anotar` con `simulado`: 10 llamadas reales la primera vez, 0 la segunda
  (10 aciertos de caché).
- `anotar --offline` contra `openai_gpt4o_mini`: bloqueado con código de salida
  3, sin tráfico de red.
- `quarto render`: genera `reports/_build/reports/index.html` con la tabla de
  anotaciones (10 filas, hash `463f8e874fbf`) y la figura de distribución.

**Pendiente.** Implementar los clientes reales sobre el mismo `Protocol`.

---

## 2026-12-06 — Muestreo aleatorio estratificado

**Objetivo.** Obtener un subconjunto manejable del corpus para la fase de
anotación con LLM.

**Hecho.**

- Script `scripts/muestreo_estratificado.py` que aplica muestreo sin reemplazo
  estratificado por `username × legislatura`.
- Salida en `data/interim/muestra_estratificada.parquet` (5,7 MB) y tabla
  resumen en `data/interim/muestra_estratificada_informe.csv`.
- Sección `reports/index.qmd` con tabla y gráfico del muestreo (chunk con
  `eval: false` para el comando de ejecución).

**Decisiones.**

1. **Límite de 500 tuits por estrato.** En los 7 estratos con menos de 500 tuits
   se toman todos (ArcadiSD/XV 266, NadiaCalvino/XV 150, felixbolanosg/XIV 163,
   joseluisescriva/XV 423, milagrostolon/XV 429, mjmonteroc/XIV 405,
   subirats9/XIV 460).
2. **Semilla `20260101`** extraída de `project.semilla` en `config.yaml`.
   No se hardcodea en el script.
3. **Estrato = username × legislatura** (no por año), para mantener la
   comparabilidad entre legislaturas.

**Resultado.**

| Parámetro | Valor |
|---|---|
| Corpus completo | 128.607 tuits |
| Estratos | 46 |
| Estratos íntegros (< 500) | 7 |
| **Total muestra** | **21.796 tuits** |
| Semilla | 20260101 |

**Pendiente.** Definir la tarea de anotación (categorías temáticas) y ejecutar
la llamada a la API del LLM sobre la muestra.

---

## 2026-12-06 — Rediseño del muestreo: asignación igual por estrato

**Objetivo.** Reducir el tamaño de la muestra a un volumen económicamente
viable para la anotación con LLM.

**Decisiones.**

1. **Cambio de estrategia**: de "hasta 500 por estrato" (21.796 tuits) a
   **asignación igual de 10 tuits por estrato** (460 tuits).
2. **Justificación metodológica**: la asignación igual garantiza que todos los
   ministros y legislaturas tienen el mismo peso, haciendo comparables los
   resultados entre cuentas con independencia de su actividad.
3. Con ~0,002 € por tuit en GPT-4o-mini, la anotación cuesta ≈ 1 €.

**Resultado.**

| Parámetro | Valor anterior | Valor nuevo |
|---|---|---|
| Tuits por estrato | hasta 500 | 10 (fijo) |
| Total muestra | 21.796 | **460** |
| Estratos | 46 | 46 |
| Semilla | 20260101 | 20260101 |

**Ficheros actualizados**: `scripts/muestreo_estratificado.py`,
`config/config.yaml`, `reports/index.qmd`.

---

## 2026-12-07 — Cliente OpenAI y clasificación temática de la muestra (460 tuits)

**Objetivo.** Conectar con la API de OpenAI, probarla con pocos tuits y
clasificar la muestra estratificada completa con la tarea `tema`.

**Hecho.**

- `src/tuits_ia/llm/client.py`: `ClienteOpenAI` (import perezoso de `openai`,
  clave leída de la variable `OPENAI_API_KEY`, `temperature`, `max_tokens`,
  `seed` y `response_format=json_object` si el prompt menciona JSON).
  `crear_cliente()` lo devuelve para `proveedor: openai` y sigue bloqueando con
  `PROJECT_OFFLINE=1`. `openai>=1.40` añadido a `requirements.txt`.
- `scripts/probar_openai.py`: prueba de conexión (`--solo-conexion`) y de
  `--n` tuits (por defecto 10), repartidos entre XIV y XV con la semilla del
  proyecto.
- `scripts/clasificar_muestra.py`: clasifica los 460 tuits y exporta CSV y JSON
  conservando el `id` original (`tweet_id`, como texto) para volver a unirlo con
  el tuit.
- La clave se movió de `.venv/.env` a `.env` en la raíz del proyecto, que es
  donde `config.py` la busca (`.env` está en `.gitignore`).

**Prompt.** `docs/prompts/tema_v1.md` (esquema `tema_v1.schema.json`): rol de
analista de comunicación política, una sola categoría de un catálogo de 14
(`economia`, `sanidad`, `educacion`, `vivienda`, `igualdad`, `territorio`,
`exterior`, `defensa`, `medioambiente`, `cultura`, `institucional`,
`partidista`, `personal`, `otro`), y salida JSON con `tema`, `confianza`,
`evidencia` y `razonamiento`. Modelo `gpt-4o-mini`, temperatura 0, semilla
20260101.

**Verificación.**

- Prueba con 10 tuits: 10 llamadas reales, 0 errores.
- Muestra completa: 460 filas, 460 ids únicos, 0 textos vacíos; 450 llamadas
  reales y 10 de caché, 0 errores. Una repetición posterior no hizo llamadas
  (460 aciertos de caché).
- Los ids de CSV y JSON coinciden con los de `muestra_estratificada.parquet`;
  todas las etiquetas pertenecen al catálogo.
- `pytest`: 12 tests correctos.
- Tokens: 308.990 de entrada y 28.236 de salida; coste **estimado** 0,063 USD
  (tarifas de gpt-4o-mini; no es una cifra facturada).

**Resultado.**

| Tema | Tuits |
|---|---|
| economia | 84 |
| igualdad | 68 |
| otro | 54 |
| partidista | 46 |
| cultura | 39 |
| sanidad | 30 |
| exterior | 28 |
| medioambiente | 28 |
| territorio | 21 |
| institucional | 18 |
| vivienda | 17 |
| educacion | 14 |
| defensa | 8 |
| personal | 5 |

**Ficheros.** `data/processed/muestra_estratificada_tema__openai_gpt4o_mini.csv`
y `.json`; parquet intermedio en
`data/interim/anotaciones/muestra_estratificada__tema__openai_gpt4o_mini.parquet`.

**Avisos.**

- Excel puede truncar los ids de 19 dígitos: importar `tweet_id` como Texto.
- `otro` reúne 54 tuits (12 %), en buena parte retuits y tuits con solo
  menciones; hay que decidir cómo tratarlos.
- No se ha evaluado la calidad de las etiquetas frente a una referencia humana.

**Pendiente.** Revisión manual de una submuestra, decidir el tratamiento de los
retuits, y comparar con otro modelo o con la tarea `tono`.

---

## 2026-12-07 — OpenRouter y clasificación del corpus completo con jev-1.13

**Objetivo.** Añadir OpenRouter como proveedor y clasificar la tarea `tema`
sobre el corpus completo (128.607 tuits), no solo sobre la muestra de 460.

**Hecho.**

- `config/config.yaml`: nuevo bloque de modelo `openrouter_jev`
  (`proveedor: openrouter`, `modelo: typesafe/jev-1.13`,
  `api_key_env: OPENROUTER_API_KEY`, `activo: true`). El bloque `openrouter`
  preexistente (qwen) se mantiene inactivo.
- `src/tuits_ia/llm/client.py`: clase `ClienteOpenRouter`, que reutiliza el SDK
  de OpenAI apuntando a `https://openrouter.ai/api/v1`, y su caso en
  `crear_cliente()`.
- `scripts/clasificar_muestra_openrouter.py`: variante del script de la muestra
  con `--modelo openrouter_jev` por defecto y la clave `OPENROUTER_API_KEY`.
- `scripts/clasificar_muestra_jev.py`: clasificación de los 460 tuits de la
  muestra contra el endpoint de decisiones.
- `scripts/clasificar_corpus_jev.py`: clasificación del corpus completo, con
  caché en disco, checkpoints periódicos y salida **CSV y JSON**.

**Decisiones.**

1. **`typesafe/jev-1.13` no es un modelo de chat.** Es un modelo de decisiones
   ("System One") de TypeSafe que solo responde en
   `POST https://openrouter.ai/api/alpha/decisions`. Una petición a
   `/chat/completions` devuelve `400`: *"is a decisions model and cannot be used
   with the chat/completions endpoint"*. Por eso el flujo de jev no pasa por
   `anotar()` ni por el `Protocol ClienteLLM`, sino por un cliente HTTP propio
   en los scripts.
2. **Preguntas tipadas en lugar de prompt libre.** El catálogo de 14 temas se
   envía como una pregunta `choice` (una opción por categoría, con su
   descripción) y la claridad del tema como una pregunta `score` de 4 niveles.
   La `confianza` publicada es la media entre la `confidence` del `choice` y el
   `score` normalizado a [0, 1].
3. **`evidencia` y `razonamiento` quedan vacíos.** jev-1.13 no genera texto
   libre; el tipo `box` que permitiría devolver una cita literal solo existe
   desde jev-1.14. Se mantienen las columnas por compatibilidad con la salida de
   gpt-4o-mini, pero con valor nulo.
4. **Caché separada por ámbito.** `openrouter_jev.jsonl` para la muestra y
   `openrouter_jev_corpus.jsonl` para el corpus, ambas en
   `data/interim/llm_responses/`. Motivo: no mezclar claves de dos universos de
   textos distintos.
5. **Reanudación por caché, no por lotes manuales.** Cada respuesta se escribe
   en el JSONL en el momento en que llega, y el CSV/JSON se reescriben cada
   `--checkpoint` tuits (500 por defecto). Relanzar el script salta todo lo ya
   anotado, así que una parada no pierde trabajo y no hace falta trocear el
   corpus a mano.
6. **`--limite` para pilotos.** El mismo script sirve para pruebas cortas
   (`--limite 100`) y para el corpus completo, sin duplicar código.

**Verificación.**

- Llamada directa al endpoint de decisiones: `200` con `choice` y `confidence`
  para un tuit de prueba.
- Piloto de 100 tuits: 100 llamadas reales, 0 errores, 0 nulos en `etiqueta` y
  `confianza`; CSV y JSON con 100 filas y las 9 columnas previstas.
- Repetición del piloto: 0 llamadas reales y 100 aciertos de caché, lo que
  confirma que la reanudación funciona.
- El CSV conserva `tweet_id` como texto y las columnas `date`, `username`,
  `legislatura` y `texto` del corpus de origen.

**Ejecución del corpus completo (finalizada).**

| Parámetro | Valor |
|---|---|
| Comando | `python scripts/clasificar_corpus_jev.py` |
| Entrada | `data/raw/Ministros_XIV_XV.csv` (128.607 tuits) |
| Modelo | `typesafe/jev-1.13` |
| Endpoint | `POST /api/alpha/decisions` |
| Espera entre llamadas | 0,3 s |
| Checkpoint | cada 500 tuits |
| Duración estimada | ~643 min (≈ 10,7 h) |
| Salida | `data/processed/corpus_tema__openrouter_jev.csv` y `.json` |
| Caché | `data/interim/llm_responses/openrouter_jev_corpus.jsonl` |

**Resultado.**

| Comprobación | Valor |
|---|---:|
| Tuits anotados | 128.607 |
| Filas en el CSV | 128.607 |
| Entradas en el JSON | 128.607 |
| Identificadores únicos | 128.607 |
| Errores | 0 |
| Sin etiqueta | 0 |
| Sin confianza | 0 |
| Llamadas reales a la API | 84.809 |
| Aciertos de caché | 43.798 |
| XIV / XV | 66.430 / 62.177 |
| Confianza media | 0,821 |
| Confianza mediana | 0,873 |

Distribución temática del corpus completo:

| Tema | Tuits | % |
|---|---:|---:|
| economia | 20.403 | 15,9 |
| partidista | 19.699 | 15,3 |
| exterior | 14.847 | 11,5 |
| cultura | 13.687 | 10,6 |
| otro | 12.003 | 9,3 |
| igualdad | 10.287 | 8,0 |
| institucional | 8.488 | 6,6 |
| sanidad | 7.407 | 5,8 |
| medioambiente | 5.862 | 4,6 |
| territorio | 4.901 | 3,8 |
| defensa | 3.058 | 2,4 |
| educacion | 2.725 | 2,1 |
| vivienda | 2.627 | 2,0 |
| personal | 2.613 | 2,0 |
| **Total** | **128.607** | **100,0** |

La suma de las 14 categorías cuadra con las 128.607 filas; los porcentajes
suman 99,9 por redondeo a un decimal. La distribución del
corpus completo difiere de la de la muestra de 460 tuits: en el corpus
`economia` y `partidista` encabezan con holgura (15,9 % y 15,3 %), mientras que
en la muestra la primera categoría era `economia` con 84 tuits (18,3 %) seguida
de `igualdad` con 68 (14,8 %). La diferencia es esperable, porque la muestra usa
asignación igual por estrato y el corpus está dominado por las cuentas más
activas.

**Incidencias.**

- El primer intento con `ClienteOpenRouter` falló con `400` por usar el
  endpoint de chat; de ahí el cliente de decisiones.
- El script de la muestra abortaba al escribir el CSV con
  `KeyError: ['confianza', 'evidencia', 'razonamiento'] not in index` cuando
  todas las filas eran errores y el DataFrame no tenía esas columnas. Se
  corrigió creando las columnas ausentes antes de seleccionar.
- El nombre de la variable de entorno se corrompió al generar
  `clasificar_corpus_jev.py` por sustitución automática; se corrigió a
  `OPENROUTER_API_KEY`.

**Pendiente.**

- Decidir si se repite con jev-1.14 para recuperar `evidencia` mediante `box`.
- Reponderar por estrato (`tuits_disponibles / 128.607`) si se quieren
  estimaciones poblacionales a partir de la muestra de 460 tuits.
- Revisar manualmente una submuestra de las etiquetas del corpus para estimar la
  calidad de la anotación.
