# Diseño y características de la muestra estratificada

**Proyecto.** Análisis de los tuits de los ministros del Gobierno de España
(XIV y XV legislatura)
**Autor.** Urko Peña Alonso
**Fecha.** 8 de diciembre de 2026

---

## 1. Objetivo del muestreo

El corpus de origen reúne **128.607 tuits** publicados por **34 cuentas** de
ministros y ministras a lo largo de dos legislaturas. Anotar ese volumen
completo con un modelo de lenguaje es innecesario para una primera fase de
análisis y dificulta la validación manual de las etiquetas.

Por ese motivo se extrae una **muestra aleatoria estratificada** que permita
estimar la distribución temática del corpus con un coste asumible y, sobre todo,
con un diseño que no esté dominado por las cuentas más activas.

## 2. Diseño muestral

| Elemento | Definición |
|---|---|
| Población | 128.607 tuits de 34 cuentas (XIV y XV legislatura) |
| Estrato | cuenta (`username`) × legislatura |
| Número de estratos | 46 |
| Asignación | igual: 10 tuits por estrato |
| Selección dentro del estrato | aleatoria simple sin reemplazo |
| Semilla | `20260101` (fijada en `config/config.yaml`) |
| Tamaño de la muestra | 460 tuits |
| Fracción de muestreo global | 0,358 % |

La asignación es **igual y no proporcional**. Con asignación proporcional, las
dos cuentas más activas —`miqueliceta` (XIV, 20.112 tuits) y `oscar_puente_`
(XV, 19.788 tuits)— aportarían cada una en torno al 15,5 % de la muestra, y sus
temas dominarían cualquier estimación agregada. Con asignación igual cada
estrato pesa exactamente lo mismo (2,17 %), de modo que la comparación entre
ministros y entre legislaturas no queda sesgada por el volumen de publicación.

El muestreo se implementó en `scripts/muestreo_estratificado.py` y se ejecutó
una sola vez:

```bash
python scripts/muestreo_estratificado.py
```

## 3. Composición de la muestra

| Legislatura | Cuentas | Estratos | Tuits disponibles | Tuits muestreados |
|---|---:|---:|---:|---:|
| XIV | 22 | 22 | 66.430 | 220 |
| XV | 24 | 24 | 62.177 | 240 |
| **Total** | **34** | **46** | **128.607** | **460** |

Las 34 cuentas se reparten en 46 estratos porque 12 ministros publicaron en
ambas legislaturas y aportan un estrato por cada una.

Ningún estrato quedó por debajo de los 10 tuits disponibles: el mínimo son 150
tuits (`NadiaCalvino`, XV) y el máximo 20.112 (`miqueliceta`, XIV). Por tanto,
**los 46 estratos aportan exactamente 10 tuits** y la muestra está equilibrada
por diseño, sin estratos incompletos.

### Distribución del volumen por estrato

| Estadístico | Tuits disponibles |
|---|---:|
| Mínimo | 150 |
| Primer cuartil | 924 |
| Mediana | 1.993 |
| Media | 2.796 |
| Tercer cuartil | 3.045 |
| Máximo | 20.112 |

La fuerte asimetría —desviación típica de 3.951 sobre una media de 2.796— es
precisamente el motivo del diseño: tres estratos superan los 5.000 tuits
mientras la mediana ronda los 2.000. La fracción de muestreo por estrato oscila
entre el 0,05 % (cuentas muy activas) y el 6,67 % (cuentas con 150 tuits), con
una mediana del 0,50 %.

## 4. Características del contenido muestreado

| Característica | Valor |
|---|---|
| Tuits | 460 |
| Identificadores únicos | 460 (sin duplicados) |
| Textos nulos o vacíos | 0 |
| Rango temporal | 21/01/2020 – 01/10/2026 |
| Longitud media del texto | 253 caracteres |
| Longitud mediana | 269 caracteres |
| Longitud mínima / máxima | 1 / 1.287 caracteres |
| Retuits (`RT @`) | 79 (17,2 %) |
| Tuits con enlace | 319 (69,3 %) |
| Tuits de menos de 20 caracteres | 3 |

### Distribución por año

| Año | Tuits |
|---|---:|
| 2020 | 28 |
| 2021 | 49 |
| 2022 | 52 |
| 2023 | 107 |
| 2024 | 97 |
| 2025 | 61 |
| 2026 | 66 |

### Distribución por idioma

| Idioma | Tuits |
|---|---:|
| Español (`es`) | 433 |
| Inglés (`en`) | 11 |
| Catalán (`ca`) | 5 |
| Otros / no determinado | 11 |

El español es claramente dominante (94,1 %), lo que es coherente con el objeto
de estudio. Los 11 tuits en otras lenguas o sin idioma determinado se conservan
en la muestra y se anotan con el mismo catálogo temático.

## 5. Limitaciones que conviene declarar

1. **La muestra no es proporcional al volumen.** Es una decisión de diseño, no
   un defecto: permite comparar cuentas, pero impide leer los porcentajes
   agregados como estimaciones directas de la distribución del corpus. Para
   estimar esa distribución habría que reponderar cada estrato por su peso real
   (`tuits_disponibles / 128.607`).
2. **Los estratos pequeños están sobrerrepresentados.** Una cuenta con 150 tuits
   aporta la misma información que otra con 20.112, de modo que su peso relativo
   en la muestra es 134 veces mayor que en la población.
3. **El 17,2 % de retuits** introduce contenido que no es producción propia del
   ministro. Conviene decidir si se mantienen, se marcan como categoría aparte o
   se excluyen del análisis temático.
4. **La muestra se extrajo con una semilla fija**, por lo que es reproducible
   pero no es una muestra distinta en cada ejecución. Para estimar variabilidad
   muestral habría que repetir el proceso con otras semillas.

## 6. Reproducibilidad

| Elemento | Ruta |
|---|---|
| Script de muestreo | `scripts/muestreo_estratificado.py` |
| Semilla | `config/config.yaml` → `project.semilla` = `20260101` |
| Muestra | `data/interim/muestra_estratificada.parquet` |
| Tabla resumen por estrato | `data/interim/muestra_estratificada_informe.csv` |

La muestra conserva las 34 columnas originales del corpus, incluido el
identificador `id` como texto, de modo que cualquier etiqueta posterior puede
volver a unirse con el tuit de origen sin ambigüedad.
