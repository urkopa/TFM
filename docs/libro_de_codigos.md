# Libro de códigos

Definición del corpus, de las variables y del esquema de anotación. Es el
contrato entre la fase de datos, la anotación con LLM y el análisis. Si cambia
una variable o un código, se actualiza este documento **y** se anota en
`BITACORA.md`.

- **Versión:** 1.0
- **Fecha:** 2026-12-06
- **Unidad de análisis:** un tuit publicado por un ministro o ministra del
  Gobierno de España en su cuenta personal o institucional.

---

## 1. Población y marco

| Elemento | Definición |
|---|---|
| Universo | Tuits publicados por miembros del Consejo de Ministros de España |
| Legislaturas | XIV (2020-01-13 a 2023-05-29) y XV (desde 2023-11-16) |
| Cuentas | Cuenta personal verificada del ministro/a y, si existe, cuenta institucional del ministerio |
| Ventana temporal | `corpus.fecha_inicio` a `corpus.fecha_fin` en `config/config.yaml` |
| Idiomas | Español (se conservan citas en otras lenguas y se marcan) |

Criterios de inclusión:

1. El autor es miembro del Consejo de Ministros en el momento de la publicación.
2. El tuit es texto propio (se excluyen retuits sin comentario).
3. El tuit está disponible públicamente en la fecha de extracción.

Criterios de exclusión:

1. Tuits borrados o protegidos antes de la extracción (se registra el recuento).
2. Contenido duplicado exacto (mismo `tweet_id` o mismo texto y fecha).
3. Mensajes automatizados de terceros (bots, campañas).

---

## 2. Variables del fichero maestro

`data/processed/tuits_maestro.parquet` debe contener, como mínimo, estas
columnas (contrato en `corpus.columnas_minimas`):

| Variable | Tipo | Descripción | Obligatoria |
|---|---|---|---|
| `tweet_id` | string | Identificador único del tuit en X | sí |
| `usuario` | string | Handle sin `@` | sí |
| `nombre` | string | Nombre público del ministro/a | sí |
| `cargo` | string | Cargo exacto (p. ej. «Ministra de Sanidad») | sí |
| `ministerio` | string | Denominación oficial del ministerio | sí |
| `legislatura` | int | 14 o 15 | sí |
| `fecha` | datetime | Fecha y hora de publicación en UTC | sí |
| `texto` | string | Texto limpio del tuit | sí |
| `url` | string | Enlace permanente | sí |

Variables derivadas (se añaden en `data/interim/` y se documentan aquí):

| Variable | Tipo | Descripción |
|---|---|---|
| `fecha_local` | datetime | `fecha` convertida a `Europe/Madrid` |
| `es_retuit` | bool | El tuit es un retuit |
| `es_respuesta` | bool | El tuit responde a otra cuenta |
| `n_hashtags` | int | Número de hashtags |
| `n_menciones` | int | Número de menciones `@` |
| `n_urls` | int | Número de enlaces |
| `n_caracteres` | int | Longitud del texto |
| `n_palabras` | int | Número de palabras |
| `idioma_detectado` | string | Código ISO detectado |
| `hash_texto` | string | SHA-256 truncado del texto normalizado |

Reglas de normalización:

- Se eliminan espacios múltiples y saltos de línea redundantes.
- Los hashtags y menciones se conservan en el texto; se cuentan aparte.
- Los enlaces se conservan y se cuentan; no se sustituyen por marcadores.
- No se corrige la ortografía ni se eliminan emojis (son señal de tono).

---

## 3. Esquema de anotación

Cada tarea de anotación tiene un prompt versionado en `docs/prompts/` y un
esquema JSON de salida. La salida del LLM se valida contra el esquema antes de
incorporarse al corpus.

### 3.1. Tema (`tema_v1`)

Una sola etiqueta principal por tuit.

| Código | Etiqueta | Descripción |
|---|---|---|
| `economia` | Economía y empleo | presupuestos, inflación, salarios, pensiones, mercado laboral |
| `sanidad` | Sanidad | sistema sanitario, salud pública, profesionales, medicamentos |
| `educacion` | Educación | escuelas, universidades, becas, currículo |
| `vivienda` | Vivienda | alquiler, compra, suelo, política habitacional |
| `igualdad` | Igualdad y derechos | género, LGTBI, discapacidad, derechos civiles |
| `territorio` | Territorio y Estado | autonomías, financiación territorial, amnistía, Constitución |
| `exterior` | Política exterior | UE, diplomacia, cooperación, conflictos internacionales |
| `defensa` | Defensa y seguridad | fuerzas armadas, interior, emergencias, terrorismo |
| `medioambiente` | Medio ambiente y energía | clima, transición energética, agua, biodiversidad |
| `cultura` | Cultura y deporte | patrimonio, industria cultural, deporte |
| `institucional` | Institucional y protocolo | actos oficiales, nombramientos, homenajes, condolencias |
| `partidista` | Política partidista | crítica a la oposición, campaña, estrategia de partido |
| `personal` | Personal | vida privada, opiniones ajenas a la cartera |
| `otro` | Otro | no encaja en ninguna categoría anterior |

Regla de desempate: si hay varios temas, se elige el que ocupe la mayor parte
del texto; si están equilibrados, el primero que aparezca.

### 3.2. Tono (`tono_v1`)

Dos dimensiones independientes:

| Dimensión | Códigos | Criterio |
|---|---|---|
| `valencia` | `positivo`, `neutro`, `negativo` | carga afectiva del mensaje |
| `intensidad` | `baja`, `media`, `alta` | fuerza retórica (adjetivos, mayúsculas, exclamaciones, imperativos) |

La intensidad **no** depende de la longitud del tuit ni del tema.

### 3.3. Tareas previstas (inactivas)

| Tarea | Prompt | Descripción |
|---|---|---|
| `funcion_politica` | `funcion_politica_v1.md` | informar, persuadir, movilizar, rendir cuentas, atacar |
| `marco` | `marco_v1.md` | marco dominante: económico, social, institucional, identitario, emocional |

Se activan en `config/config.yaml` (`analisis.tareas[].activo`) cuando el prompt
y el esquema estén cerrados.

---

## 4. Protocolo de anotación con LLM

1. **Versión fija.** Se anota siempre con un modelo y una versión concretos,
   registrados en `llm.modelos[].modelo`.
2. **Temperatura 0** y semilla fija cuando el proveedor la acepte.
3. **Prompt íntegro** enviado como mensaje de sistema; el tuit va en el mensaje
   de usuario con la plantilla `{{texto}}`.
4. **Salida JSON** validada contra el esquema; si falla, se reintenta con
   `llm.max_reintentos` y, si persiste, se marca `error_validacion`.
5. **Caché** obligatoria: una respuesta por `(modelo, prompt_hash, texto_hash,
   parámetros)`.
6. **Registro** de cada llamada en `logs/llamadas_llm.jsonl`.
7. **Sin preprocesado destructivo**: el modelo recibe el texto tal cual, con
   hashtags, menciones y emojis.

Columnas de anotación resultantes:

| Variable | Tipo | Descripción |
|---|---|---|
| `tema` | string | etiqueta de `tema_v1` |
| `tema_confianza` | float | confianza declarada por el modelo |
| `tema_evidencia` | string | cita literal usada como justificación |
| `tono_valencia` | string | etiqueta de `tono_v1` |
| `tono_intensidad` | string | etiqueta de `tono_v1` |
| `tono_confianza` | float | confianza declarada |
| `modelo_anotador` | string | `id` del modelo en la configuración |
| `prompt_hash` | string | hash del prompt usado |
| `fecha_anotacion` | datetime | momento de la llamada |

---

## 5. Fiabilidad

- **Muestra de auditoría humana:** `analisis.fiabilidad.muestra_auditoria_humana`
  tuits (200 por defecto), estratificada por legislatura y ministerio.
- **Métricas:** Krippendorff α (nivel ordinal para intensidad, nominal para
  tema y valencia) y Cohen κ por pares de anotadores.
- **Umbral:** α ≥ 0,67 se considera aceptable para análisis exploratorio;
  α ≥ 0,80, bueno. Por debajo de 0,67 se revisa el prompt y se repite.
- **Comparaciones:** humano-humano, humano-LLM y LLM-LLM.

---

## 6. Versionado

| Artefacto | Identificador |
|---|---|
| Prompt | `docs/prompts/<nombre>_v<n>.md` + hash SHA-256 |
| Esquema | `docs/prompts/<nombre>_v<n>.schema.json` |
| Modelo | `llm.modelos[].modelo` (versión exacta del proveedor) |
| Corpus | `tweet_id` + hash del fichero maestro |
| Entorno | `requirements.lock.txt` |

Un cambio en cualquiera de estos artefactos obliga a anotar en `BITACORA.md`
qué se cambió, por qué y qué resultados quedan invalidados.
