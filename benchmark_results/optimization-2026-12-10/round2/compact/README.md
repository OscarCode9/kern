# Flujo terminal en Kern compacto

La mejor selección por programa ahorró **1 268 tokens con cl100k_base** y **1 651 con o200k_base** en 927 de los 20 000 pares. Equivale al 0,070 % y 0,090 % del compacto actual, respectivamente. Los 1 000 pares de validación aportaron 60 y 81 tokens de ahorro en 49 programas.

| Transformación | Programas cambiados | Ahorro fijo cl100k / o200k | Programas elegidos | Ahorro seleccionado cl100k / o200k | Programas con aumento en algún tokenizador |
| --- | ---: | ---: | ---: | ---: | ---: |
| Retorno implícito de None | 259 | 291 / 289 | 248 | 291 / 289 | 0 |
| Retorno condicional | 1 116 | 361 / 898 | 662 | 742 / 1 124 | 272 |
| Retorno booleano | 51 | 119 / 143 | 49 | 119 / 143 | 0 |
| Fusión de guardas | 46 | 174 / 202 | 44 | 174 / 202 | 0 |
| Cuatro cambios juntos | 1 346 | 796 / 1 364 | 885 | 1 191 / 1 587 | 272 |
| Mejor variante por programa | — | — | 927 | 1 268 / 1 651 | 0 |

El retorno condicional tiene el mayor ahorro individual y explica los aumentos. El retorno implícito ofrece el mayor ahorro individual que nunca elevó el costo en este corpus. Se midió la combinación directamente porque las transformaciones pueden competir por los mismos retornos. El selector por programa toma la variante con mayor suma de ahorros entre las que ganan en al menos un tokenizador y empatan o ganan en el otro. Un empate favorece cl100k_base y luego el orden de la tabla.

## Guardas

- El retorno implícito elimina un retorno vacío al final inmediato de una función. Las salidas anticipadas en suites se conservan.
- El retorno condicional une un `if` sin `else` con un solo retorno en su cuerpo y un retorno adyacente a continuación. El plegado conserva la evaluación condicional de cada expresión. Se excluyen los retornos con valor en funciones async cuyo árbol contiene `yield`.
- El retorno booleano aplica coerción por verdad o invierte una comparación que devuelve un booleano exacto. Las condiciones con cortocircuito, ternarios o comparaciones encadenadas conservan el comportamiento original de evaluación en contexto de salto.
- La fusión de guardas combina condiciones adyacentes con `or` cuando ambas devuelven el mismo singleton entre `None`, `True` y `False`.

## Verificación

El compacto actual emitió 1 810 199 tokens en cl100k_base y 1 842 717 en o200k_base. Se retranspiló el campo `python` de 1 000 pares de validación y 19 000 de entrenamiento. El AST base coincidió en 19 407 programas, difirió en 579 y falló al analizarse o compilarse en 14. La medición de variantes usó los 19 407 casos con coincidencia base. Se decodificó cada variante cambiada, se compiló su AST como Python y se comprobó su coincidencia con el AST compacto esperado tras normalizar las expresiones de cadena. Las 1 346 salidas cambiadas de la combinación pasaron esas comprobaciones.

Pasaron 11 pruebas sintéticas con evaluación de resultados y efectos observables. Cubren coerción de resultados de comparación personalizados, orden de cortocircuito, `finally`, guardas negativas y retornos en generadores async. El corpus solo se transpila, analiza y compila. El ahorro se midió contra el compacto actual por sí solo, por lo que su interacción con los alias y separadores adaptativos queda sin medir.

## Reproducción

Los comandos y el snapshot están en la [guía de reproducción](../../README.md#reproduce).
