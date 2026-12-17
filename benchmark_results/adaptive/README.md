# Kern adaptativo y vocabularios nativos

El selector prueba varias representaciones por archivo, mide el mensaje completo
con el tokenizador de destino y devuelve la más corta que pasa las comprobaciones.
Es experimental y se ejecuta por separado de `transpile(..., packed=True)`.

**Para una API que recibe texto**, mide con el tokenizador de esa API. Si el
decodificador ya tiene la tabla, el CRUD de empleados baja de 694 a **520 tokens**
de `o200k_base`. Sin diccionario instalado, el selector local consigue **553**.
Estas cifras miden el transporte de código entre un codificador y un decodificador.
Falta evaluar cuánto entiende y edita un modelo directamente en este formato.

**Para entrenar un modelo propio**, el vocabulario Kern de 128K obtuvo el menor
conteo en las dos muestras de funciones. En los módulos completos de este
proyecto y en el CRUD, ganó `o200k_base` con el diccionario instalado. Cambiar
el contador local no cambia los tokens que procesa una API de texto.

## Qué se midió

Los ahorros se calculan sobre la suma de tokens de todos los archivos.
El Python original incluye comentarios, cadenas de documentación y formato.
El Python generado se obtiene al compilar el Kern estándar y añadir un salto
de línea final por archivo. En el CRUD, la referencia es [api.py](../../examples/empleados/api.py)
generado desde el archivo [editable](../../examples/empleados/api.kern).

| Muestra y tokenizador | Python original | Python generado | Adaptativo con opción compacta | Ahorro vs. original | Ahorro vs. generado |
|---|---:|---:|---:|---:|---:|
| 538 HumanEval + MBPP · o200k | 51.677 | 28.612 | 16.699 | 67,69 % | 41,64 % |
| 538 HumanEval + MBPP · Kern 128K | 52.274 | 25.584 | 12.974 | 75,18 % | 49,29 % |
| 1.593 de CodeSearchNet · o200k | 308.632 | 175.352 | 107.924 | 65,03 % | 38,45 % |
| 1.593 de CodeSearchNet · Kern 128K | 321.526 | 160.492 | 91.793 | 71,45 % | 42,81 % |
| 48 módulos de Kern · o200k | 162.754 | 136.772 | 89.855 | 44,79 % | 34,30 % |
| 48 módulos de Kern · Kern 128K | 181.087 | 132.474 | 91.840 | 49,28 % | 30,67 % |
| CRUD · o200k | 694 | 694 | 520 | 25,07 % | 25,07 % |
| CRUD · Kern 128K | 870 | 870 | 609 | 30,00 % | 30,00 % |

El porcentaje de ahorro depende del costo de Python en cada vocabulario. El
CRUD ilustra por qué también importa el conteo absoluto. En Kern 128K el ahorro
es mayor en porcentaje, pero el mensaje ocupa 89 tokens más que en o200k.

Los [resultados completos](results.json) comparan 11 tokenizadores. Para el
texto ordinario de estas pruebas, `o200k_harmony` y `o200k_base` dieron los
mismos conteos. Los [48 módulos](project.json) se usaron para diagnosticar
errores durante el desarrollo. Son una prueba de integración del proyecto.

| Vocabulario nativo | 538 programas | 1.593 programas | CRUD |
|---|---:|---:|---:|
| 16K | 15.934 | 111.713 | 709 |
| 32K | 14.718 | 103.236 | 656 |
| 64K | 13.671 | 96.512 | 635 |
| 128K | 12.974 | 91.793 | 609 |

Los cuatro vocabularios se entrenaron desde cero sobre los mismos 17.133
programas compactos de 718 repositorios. El vocabulario de 16K publicado
anteriormente figura aparte en el JSON porque usó otro conjunto de entrenamiento.
Se entrenaron tokenizadores BPE a nivel de bytes, con frecuencia mínima de dos,
longitud máxima de 64 y sin segmentación previa por expresión regular.
Ninguno de estos entrenamientos ajustó los pesos de un modelo de lenguaje.

## Probar el selector

Desde la raíz del repositorio, usa Python 3.12.11, `tiktoken==0.14.0` y,
para vocabularios nativos, `tokenizers==0.23.3`. Las pruebas HTTP requieren
también las [dependencias del ejemplo](../../examples/empleados/requirements.txt).

```sh
EXP=benchmark_results/adaptive
TMP=$(mktemp -d)
python3 "$EXP/adaptive.py" --compact examples/empleados/api.py > "$TMP/local.txt"
python3 "$EXP/adaptive.py" --compact --table-size 2304 examples/empleados/api.py > "$TMP/table.txt"
python3 -S "$EXP/adaptive.py" --decode "$TMP/table.txt" > "$TMP/api.py"
python3 "$EXP/check_employees.py"
```

El programa emite el mensaje por la salida estándar y el conteo por la salida
de diagnóstico. Acepta también la entrada estándar. El modo predeterminado
conserva los nombres y recupera el texto Kern estándar exacto. `--compact`
permite transformar el árbol con `compact_tree`, lo que puede renombrar
variables locales. Si se rechaza la variante compacta, queda la estándar.
Si la estándar no se puede verificar, el selector detiene la conversión.

`--shared` permite el diccionario anterior de 512 entradas. `--table-size`
habilita la nueva tabla para o200k, aprendida solo del conjunto de entrenamiento
anterior. Se prueba como máximo un diccionario por mensaje. Las propuestas
incluyen el Kern sin comprimir, el empaquetado público y las referencias
locales del [prototipo previo](../optimization-2026-12-17/README.md). Se
comprueban la decodificación del tokenizador, la recuperación exacta del texto
Kern y el árbol esperado del Python compilado. No hay garantía de un mínimo
global entre todas las posibles representaciones.

## Cuándo conviene enviar la tabla

La [prueba de costo](table_cost.json) mide prefijos de la tabla nueva con
`o200k_base` sin habilitar el diccionario anterior. Se cuenta una copia del
JSON compacto con salto de línea final por lote. Las columnas de los lotes
**ya suman** ese costo. Para el CRUD se muestran ambos escenarios.

| Entradas | Costo del JSON | CRUD con tabla instalada | CRUD + JSON | 538 + JSON | 1.593 + JSON |
|---:|---:|---:|---:|---:|---:|
| 0 | 0 | 553 | **553** | 20.273 | 125.330 |
| 64 | 332 | 544 | 876 | 19.444 | 121.022 |
| 128 | 661 | 541 | 1.202 | **19.300** | 119.205 |
| 256 | 1.331 | 539 | 1.870 | 19.599 | 117.612 |
| 512 | 2.667 | 536 | 3.203 | 20.445 | **116.379** |
| 1.024 | 5.386 | 525 | 5.911 | 22.706 | 116.467 |
| 2.304 | 12.157 | **520** | 12.677 | 28.890 | 120.081 |

La nueva tabla completa ahorra 33 tokens por CRUD frente al selector local.
Si se cobra una sola transmisión de 12.157 tokens, se necesitan 369 mensajes
de ese tamaño y ahorro para amortizarla. El decodificador incluido lee su
[tabla instalada](phrases.json) y comprueba su SHA-256. Esta simulación de
transmisión excluye instrucciones, envolturas y código del decodificador.

## IDs nativos y segmentación mínima

[minimum.py](minimum.py) busca el menor número de IDs que reconstruye cada
cadena UTF-8 con un vocabulario BPE fijo. En cada posición considera todos los
tokens que empiezan allí y suma uno al menor costo del sufijo restante.
Al elegir la representación con ese mismo criterio, Kern 128K necesita
**12.340 IDs** frente a **24.636** del Python generado en los 538 casos y
**87.493** frente a **154.030** en los 1.593. Se optimizan ambos lados de
la comparación. El CRUD usa 584 frente a 804. También se registra por
separado el resultado de cambiar la segmentación manteniendo fijo el mensaje.

La opción `--native-ids` escribe un arreglo JSON para depuración. Los conteos
se refieren a la longitud del arreglo. Enviar su texto JSON a un modelo
que retokeniza la entrada anularía la comparación. Hace falta que el modelo
acepte directamente esos IDs y sea compatible con esa segmentación.

```sh
MODEL="$EXP/models/bpe-131072.json"
python3 "$EXP/adaptive.py" --tokenizer "$MODEL" --native-ids --compact examples/empleados/api.py > "$TMP/ids.json"
python3 "$EXP/adaptive.py" --tokenizer "$MODEL" --native-ids --decode "$TMP/ids.json" > "$TMP/native-api.py"
```

Para una prueba sin entrenamiento se puede usar `--tokenizer kern-16k`,
el [vocabulario publicado](../native-tokenizer/README.md). Los cuatro
vocabularios del experimento se guardan localmente fuera de Git. Las
instrucciones de reproducción generan los archivos en la caché.

## Corrección y cobertura

La [primera auditoría](audit.json) comparó `ab01fba` con `63deb7c`. La
[segunda auditoría](roundtrip.json) toma `63deb7c` como referencia, usa los
mismos archivos de CodeSearchNet, HumanEval y MBPP y añade las dos variantes
con empaquetado público. Cada perfil se compara con el árbol sintáctico
normalizado que le corresponde. La normalización omite las sentencias
compuestas exclusivamente por una cadena. En compacto se aplica primero
`compact_tree`. El resultado tiene que compilar. Con empaquetado también se
exige que el decodificador recupere el texto Kern exacto.

| Muestra | Perfil | `63deb7c` | Actual | Actual empaquetado |
|---|---|---:|---:|---:|
| 20.000 CodeSearchNet | Estándar | 19.722 | 20.000 | 20.000 |
| 20.000 CodeSearchNet | Compacto | 19.718 | 20.000 | 20.000 |
| 538 HumanEval + MBPP | Estándar y compacto, cada uno | 538 | 538 | 538 |
| 48 módulos de la raíz | Estándar y compacto, cada uno | 48 | 48 | 48 |

En compacto se corrigieron 279 discrepancias del árbol y tres errores de
sintaxis. En 257 programas, la primera diferencia era el prefijo `u` de una
cadena. Python conserva esa marca en el árbol aunque el valor sea el mismo.
Otros casos sí podían alterar la ejecución. Por ejemplo, el compilador podía
interpretar `ret[0].append(x)` como un retorno. El emisor escribe ahora
`(ret)[0].append(x)` para conservar el significado de `ret [x]` en Kern antiguo.
También se corrigieron las constantes infinitas, `...` en métodos, las
expresiones `yield` y `yield from`, las tuplas de una excepción, las sentencias
`pass` y los bloques que solo contienen cadenas.

Se analizaron y compilaron los programas externos sin ejecutarlos. Las
[pruebas de regresión](../../test_optimizations.py) ejecutan ejemplos
controlados en los cuatro perfiles y comparan el árbol completo, incluidas
las cadenas. Para el CRUD pasaron cuatro pruebas HTTP en cada una de las 33
combinaciones de perfil y tokenizador, incluida la persistencia con SQLite
temporal. Se mantuvieron los 520 tokens de `o200k_base` con la tabla instalada.

### Repetir la auditoría de los cuatro perfiles

Desde la raíz del repositorio, con los datos locales en `data`, Python
3.12.11, `tiktoken==0.14.0` y `tokenizers==0.23.3`, ejecuta lo siguiente.

```sh
EXP=benchmark_results/adaptive
REF=$(mktemp -d)
git archive 63deb7c -- kern_compiler.py kern_transpiler.py kern_compact.py | tar -xf - -C "$REF"
python3 "$EXP/audit.py" "$REF" --packed --output "$REF/roundtrip.json"
cmp "$EXP/roundtrip.json" "$REF/roundtrip.json"
python3 -m unittest test_optimizations test_compact test_packing
```

## Reproducir los conteos de tokens

Los conteos, diccionarios y vocabularios de esta página corresponden a
`63deb7c`. Se conserva esa versión para que la mejora de cobertura no cambie
el conjunto de entrenamiento ni la referencia histórica. El siguiente bloque
trabaja con una copia temporal de esa revisión.

Los insumos locales de `data/finetune_csn20k_v2` y `data/finetune_v1` se
identifican con los hashes de la auditoría. La separación toma los 19.000
registros del primer conjunto de entrenamiento y reserva repositorios con
`int(sha256(repo), 16) % 10 == 0`. Se excluyen coincidencias exactas de árbol
normalizado o Kern compacto con los casos externos y el CRUD. Se eliminan
273 casos que no pasan ambos perfiles y un duplicado, con prioridad para
los repositorios reservados. Quedan 17.133 de entrenamiento y 1.593 de
evaluación en 83 repositorios separados. El diccionario antiguo se desactiva
para esta evaluación debido al solapamiento de su entrenamiento. HumanEval y
MBPP son ejemplos conocidos del proyecto. Estas pruebas miden longitud y
reconstrucción, sin evaluar calidad de generación del modelo.

```sh
ORIGIN=$PWD
CACHE=$(mktemp -d)
mkdir "$CACHE/snapshot"
git archive 63deb7c | tar -xf - -C "$CACHE/snapshot"
ln -s "$ORIGIN/data" "$CACHE/snapshot/data"
cd "$CACHE/snapshot"
EXP=benchmark_results/adaptive
OLD=benchmark_results/optimization-2026-12-17
export PYTHONPATH=".:$OLD:$EXP"
export RAYON_NUM_THREADS=4
mkdir "$CACHE/base"
git -C "$ORIGIN" archive ab01fba -- kern_compiler.py kern_transpiler.py kern_compact.py | tar -xf - -C "$CACHE/base"
python3 "$EXP/audit.py" "$CACHE/base"
python3 "$EXP/train.py" "$CACHE"
python3 "$EXP/phrases_o200k.py" "$CACHE" "$CACHE/phrases.json"
cmp "$EXP/phrases.json" "$CACHE/phrases.json"
python3 "$EXP/measure.py" "$CACHE" --output "$CACHE/results.json"
python3 "$EXP/table_cost.py" "$CACHE"
python3 "$EXP/project.py" "$CACHE"
python3 "$EXP/check_employees.py" --models "$CACHE"
python3 -m unittest test_adaptive test_dense test_optimizations test_compact test_empleados
mkdir -p "$EXP/models"
cp "$CACHE"/bpe-*.json "$EXP/models/"
```

Para repetir la comparación opcional con los otros tres tokenizadores, añade
`--extra DIRECTORIO` a `measure.py` y `check_employees.py`. El directorio
debe contener únicamente los archivos de [Qwen2.5-Coder](https://huggingface.co/Qwen/Qwen2.5-Coder-3B-Instruct/blob/main/tokenizer.json)
como `Qwen25.json`, [Qwen3-Coder](https://huggingface.co/Qwen/Qwen3-Coder-30B-A3B-Instruct/blob/main/tokenizer.json)
como `Qwen3.json` y [DeepSeek](https://huggingface.co/deepseek-ai/DeepSeek-V3.2/blob/main/tokenizer.json)
como `DeepSeek.json`. Contrasta los hashes con [results.json](results.json).

### Historial del README

[history.py](history.py) parte de los archivos `train.jsonl` y `valid.jsonl`
que produce la [preparación histórica](../optimization-2026-12-17/README.md#uso-y-reproducción)
en **otra caché**. Comprueba los cuatro totales de referencia por partición
antes de escribir [history.json](history.json). Se conservan los 18.384
mensajes Kern del historial y se miden las propuestas reversibles. También se
prueba compactar el Python generado de cada mensaje. Se rechazaron siete
variantes compactas y se mantuvo la propuesta reversible para esos programas.
Se comprobaron 584.761 candidatas. Este conjunto incluye datos de entrenamiento
de los diccionarios y sirve para comparar revisiones sobre entradas fijas.

```sh
python3 benchmark_results/adaptive/history.py "$HISTORY_CACHE"
python3 benchmark_results/plot_kern_token_savings.py
```

La preparación histórica se hizo con Python 3.14.6. Para la puntuación adaptativa
se utilizó Python 3.12.11 y para la gráfica se necesita Matplotlib.
