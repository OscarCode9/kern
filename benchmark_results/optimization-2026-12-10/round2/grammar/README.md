# Sintaxis reversible de Kern

El prototipo mide abreviaturas de comprensión, cabeceras de `for` y comparaciones negadas. El expansor reconstruye los tokens léxicos antes de llamar al compilador de Kern existente. El expansor acepta la gramática de producción y añade los marcadores experimentales.

## Ejemplos

| Kern de referencia | Prototipo | Tokens en ambos tokenizadores |
|---|---|---:|
| `filtered(values,seen)=[value for value in values if value not in seen]` | `filtered(values,seen)=[=>value:values if value<>seen]` | 17 → 15 |
| `keys(items)={key:value for key,value in items}` | `keys(items)={=>key,value:items}` | 12 → 10 |
| `for index in range(1,stop):print(index)` | `for index=1,stop:print(index)` | 12 → 10 |

El marcador `=>` introduce la cláusula de comprensión. Si aparece inmediatamente después del delimitador de apertura, el expansor recupera el elemento de la variable de iteración, o la clave y el valor de un par en una comprensión de diccionario. El emisor guarda un espacio entre el sufijo `!` y `=>` para evitar que el lexer consuma `!=`. Las comprensiones asíncronas y el interior de f-strings conservan la emisión previa. En las cabeceras de bucle, `for x:xs` reemplaza el separador `in` y `for x=a,b` reconstruye la llamada `range(a,b)` cuando sus argumentos son nombres o enteros con signo opcional. Los operadores `<>` y `><` expanden a `not in` e `is not`.

El benchmark vuelve a emitir los originales Python en modo reversible, cuenta con `encode_ordinary` y comprueba el AST normalizado sin ejecutar los ejemplos del corpus. Compara además la secuencia completa de tipos y valores de los tokens expandidos con la del lexer anterior. La selección por programa exige igualdad del AST, expansión léxica idéntica, ganancia en al menos un tokenizador y ausencia de aumento en el otro. Los JSON incluyen rutas y huellas SHA-256 de los pares.

## Resultados

La referencia reversible suma 102 503 y 104 495 tokens en los 1 000 pares de validación. En los 20 000 pares suma 1 961 858 y 1 997 145 tokens. El orden de las cifras es cl100k_base y o200k_base.

| Variante | Ahorro en validación | Ahorro en corpus completo | Programas modificados en corpus completo | Programas que aumentaron en algún tokenizador |
|---|---:|---:|---:|---:|
| Cláusula de comprensión | 140 / 118 | 2 712 / 2 341 | 2 413 | 112 |
| Cláusula e identidad | 171 / 149 | 3 352 / 2 984 | 2 413 | 86 |
| Separador de for | 118 / 99 | 1 791 / 1 422 | 5 594 | 657 |
| Separador y rango de for | 166 / 145 | 2 567 / 2 180 | 5 594 | 643 |
| Comparaciones negadas | 56 / 59 | 1 389 / 1 433 | 1 048 | 5 |
| Combinación fija | 393 / 353 | 7 308 / 6 597 | 7 448 | 599 |
| Selección de variantes | 392 / 372 | 7 347 / 7 167 | 4 315 | 0 |

La combinación fija reduce los totales del corpus un 0,373 % y un 0,330 %. Sus 7 448 programas modificados se expanden a secuencias léxicas idénticas a las de referencia. El AST normalizado coincide con el Python original en los mismos 19 422 programas de la referencia. Las 578 diferencias restantes venían de la referencia. Las seis variantes pasan 22 casos sintéticos Python, y el expansor conserva los tokens de los 20 000 programas sin abreviar y el resultado de cuatro formas antiguas sintéticas de Kern. La selección por programa se midió aparte sobre las seis variantes integradas en el benchmark.

[Resultados de validación](validation.json) y [resultados del corpus completo](full.json).

## Reproducción

Los comandos y el snapshot están en la [guía de reproducción](../../README.md#reproduce).
