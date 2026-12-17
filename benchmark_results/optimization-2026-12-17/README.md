# Compresión experimental de Kern · 17 de diciembre de 2026

En los 18.384 programas del [historial](../../README.md#original-python-as-the-reference), el prototipo local ahorró **127.154 y 129.739 tokens adicionales** frente a `packed=True`. Con un diccionario instalado junto al decodificador, el ahorro adicional llegó a **252.238 y 263.886 tokens**. La herramienta está separada del compilador público.

| Representación | `cl100k_base` | `o200k_base` | Programas que mejoran frente a `packed=True` |
|---|---:|---:|---:|
| Python original | 3.482.433 | 3.495.977 | — |
| Python generado | 1.959.248 | 1.981.150 | — |
| Kern sin empaquetar | 1.696.189 | 1.727.381 | — |
| [Kern del 11 de diciembre](https://github.com/OscarCode9/kern/tree/de94a9bcafb740af2807c0f2d7df4d0ca7a72ac0) con `packed=True` | 1.572.542 | 1.598.276 | — |
| Solo alias | 1.523.457 | 1.549.223 | 11.174 |
| Solo copias exactas | 1.505.324 | 1.529.012 | 8.702 |
| Alias y copias exactas | 1.448.903 | 1.472.137 | 13.975 |
| **Local** con opción de sustituir una unidad al copiar | **1.445.388** | **1.468.537** | **14.003** |
| Solo diccionario compartido | 1.496.636 | 1.514.727 | 13.724 |
| Diccionario, alias y copias exactas | 1.323.287 | 1.337.378 | 17.879 |
| **Compartido** con todas las opciones | **1.320.304** | **1.334.390** | **17.881** |

Cada fila experimental conserva la salida pública como alternativa. El selector cuenta cada mensaje completo, con cabecera, referencias y escapes. Exige que al menos un conteo baje y que ninguno suba frente al público. Entre los candidatos que cumplen esa condición elige la menor suma de ambos conteos. En el modo compartido, 503 programas conservaron la salida pública. No hubo aumentos con ninguno de los dos tokenizadores.

## Dos referencias para los mismos 18.384 programas

El Python original conserva comentarios, cadenas de documentación y formato.
Para la segunda referencia se compiló el Kern sin empaquetar con el compilador
del 11 de diciembre. El conteo incluye el salto de línea final que imprime la
interfaz de consola por archivo. Ambas referencias se mantienen fijas en la
[gráfica del historial](../kern-token-savings-history.png).

| Modo | Ahorro frente a Python original, cl100k / o200k | Ahorro frente a Python generado, cl100k / o200k |
|---|---:|---:|
| Kern sin empaquetar | 51,29 % / 50,59 % | 13,43 % / 12,81 % |
| `packed=True` | 54,84 % / 54,28 % | 19,74 % / 19,33 % |
| Prototipo local | 58,49 % / 57,99 % | 26,23 % / 25,87 % |
| Prototipo compartido | 62,09 % / 61,83 % | 32,61 % / 32,65 % |

El [CRUD de empleados](../../examples/empleados/README.md#tokens-del-ejemplo)
usa la segunda referencia. Es un caso independiente de esta muestra. Con el
diccionario instalado, el ejemplo pasó de 702 a 535 tokens con `cl100k_base` y
de 694 a 540 con `o200k_base`. [employees.py](employees.py) reproduce el conteo
y ejecuta las pruebas HTTP de cada representación.

## Qué cambió

1. **Alias sin tabla explícita.** Ambos extremos asignan de A a Z a las primeras 26 palabras o rutas distintas que superan un umbral de longitud. Se ensayan palabras desde cuatro o siete caracteres y rutas desde cuatro. Si una mayúscula literal se confundiría con un alias, se descarta la variante.
2. **Copias y sustituciones.** Una unidad es una secuencia de caracteres de palabra de Python (`\w+`) o un carácter suelto. Se buscan coincidencias entre las ocho apariciones anteriores del mismo par inicial. Las referencias cortas empaquetan distancia y longitud en tres dígitos. Las largas usan seis. Otra opción guarda una sustitución literal entre dos tramos iguales.
3. **Elección de intervalos.** En cada posición se compara avanzar una unidad con tomar una copia y continuar al final de esa copia. Si `G(i,j)` estima el ahorro de reemplazar el intervalo, se calcula `B(i) = max(B(i+1), max_j(G(i,j) + B(j)))` de derecha a izquierda. Esto resuelve la selección para los intervalos y pesos propuestos. Las fusiones de tokens dependen del contexto, así que se vuelve a medir el mensaje entero. El algoritmo no garantiza la codificación global más corta.
4. **Diccionario compartido.** [learn.py](learn.py) busca frases ASCII de hasta 24 bytes con límites de token comunes a ambos tokenizadores. Exige presencia en al menos 50 programas de entrenamiento y restringe las palabras admitidas. Selecciona frases según el ahorro aún disponible después de descontar los solapamientos. [phrases.json](phrases.json) asigna 512 caracteres de un token a esas frases. El codificador elige sustituciones compatibles por programación dinámica. Si el archivo ya contiene un carácter reservado del diccionario, se limita a las opciones locales.

Como ejemplo, estas dos llamadas solo cambian el argumento `a` por `b`. El modo público usa 28 tokens en cada tokenizador. El local usa 21 y el compartido usa 20.

```text
build(a,b){writer.write(a,format="json",indent=2);writer.write(b,format="json",indent=2)
`:build(a,b){writer.write(a,format="json",indent=2);~171604b
```

La segunda línea representa la primera. La referencia `~171604b` retrocede 17 unidades, copia 16 y cambia la unidad de índice 4 por `b`. La cabecera señala al decodificador qué capas debe deshacer.

Las preguntas sobre solapamientos y diferencias pequeñas surgieron al leer los trabajos sobre [supercadena común más corta](https://github.com/openai/math/blob/main/preprints/A-Polynomial-Time-2-Approximation-for-Shortest-Common-Superstring-September-24-2026/paper.pdf) y [distancia de edición](https://github.com/openai/math/blob/main/preprints/An-Almost-Linear-Approximation-Scheme-for-Edit-Distance-September-24-2026/paper.pdf) del [catálogo de OpenAI](https://github.com/openai/math). El prototipo usa selección de intervalos y búsqueda local de una sustitución. Las garantías de aproximación de esos artículos se refieren a problemas distintos.

## Validación y costo del diccionario

El diccionario se ajustó con los 17.467 casos comunes de entrenamiento. Se usaron los otros 917 para comparar variantes durante el desarrollo. Después de fijar el algoritmo se probó en [otros 538 programas](external.json) de HumanEval y MBPP sin coincidencias exactas de Kern con el conjunto histórico.

| Muestra | Casos | Público → compartido en `cl100k_base` | Ahorro | Público → compartido en `o200k_base` | Ahorro |
|---|---:|---:|---:|---:|---:|
| CodeSearchNet, validación | 917 | 80.802 → 67.835 | 16,05 % | 82.261 → 68.651 | 16,54 % |
| HumanEval | 164 | 7.663 → 6.356 | 17,06 % | 7.775 → 6.384 | 17,89 % |
| MBPP | 374 | 15.071 → 12.531 | 16,85 % | 15.332 → 12.628 | 17,64 % |
| HumanEval + MBPP | 538 | 22.734 → 18.887 | 16,92 % | 23.107 → 19.012 | 17,72 % |

Los conteos suponen que el decodificador ya tiene el diccionario. En JSON compacto cuesta **2.655 / 2.676 tokens**. Si se envía una sola vez para los 18.384 programas, los totales suben a 1.322.959 / 1.337.066, todavía un 62,01 % / 61,75 % menos que Python. Enviarlo de nuevo con cada función corta anularía el ahorro. El modo local evita ese costo. Falta medir si un modelo puede leer, editar o generar directamente esta representación y qué instrucciones necesitaría para hacerlo.

El [protocolo histórico](../benchmark_kern_history.py) incluye los comentarios y docstrings del Python original. Los 18.384 casos proceden de 20.000 entradas. Solo se incluyen los que coincidieron en las cuatro revisiones históricas con un árbol sintáctico normalizado y código que compila. La normalización descarta sentencias formadas únicamente por una cadena. Se verificaron [192.434 variantes](results.json) que recuperaron exactamente el texto Kern sin empaquetar, además de 3.210 variantes externas. El código del corpus se analizó y compiló sin ejecutarlo. La recuperación exacta se refiere al texto Kern y no conserva los comentarios y el formato del Python original.

## Uso y reproducción

Desde la raíz de esta rama, con Python 3.14.6 y `tiktoken==0.14.0`, se puede probar un archivo Kern sin empaquetar. El modo predeterminado habilita el diccionario. Para ensayar la variante local se añade `--no-dictionary` al codificar. La decodificación se hace antes de pasar el resultado a `compile_kern`.

```sh
EXP=benchmark_results/optimization-2026-12-17
python3 "$EXP/dense_packing.py" < input.kern > message.txt
python3 "$EXP/dense_packing.py" --decode < message.txt > restored.kern
cmp input.kern restored.kern
PYTHONPATH=".:$EXP" python3 -m unittest test_dense test_packing test_optimizations
```

La reproducción completa requiere el historial de Git, los pares locales `data/finetune_csn20k_v2` y `data/finetune_v1`. Los datos originales y la caché con los textos intermedios se mantienen fuera del repositorio. [prepare.py](prepare.py) comprueba los hashes de CodeSearchNet y del compilador de referencia. Los hashes de los datos externos están en [external.json](external.json). Para mantener fija la versión del compilador tras las correcciones posteriores, se usa una copia temporal del repositorio en la revisión original.

```sh
EXP=benchmark_results/optimization-2026-12-17
CACHE=$(mktemp -d)
git clone -q --no-checkout . "$CACHE/reference"
git -C "$CACHE/reference" checkout -q --detach de94a9bcafb740af2807c0f2d7df4d0ca7a72ac0
export PYTHONPATH="$CACHE/reference:$EXP"
python3 "$EXP/prepare.py" valid "$CACHE" --repo "$CACHE/reference"
python3 "$EXP/prepare.py" train "$CACHE" --repo "$CACHE/reference"
python3 "$EXP/learn.py" "$CACHE" "$CACHE/phrases.json"
cmp "$EXP/phrases.json" "$CACHE/phrases.json"
python3 "$EXP/measure.py" "$CACHE"
python3 "$EXP/external.py" "$CACHE"
```

Con Matplotlib instalado, `python3 benchmark_results/plot_kern_token_savings.py` regenera la gráfica del README a partir del historial y [results.json](results.json).
