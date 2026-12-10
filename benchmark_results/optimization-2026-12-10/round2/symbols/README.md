# Tabla reversible de símbolos

Sobre 20 000 pares, el selector por archivo ahorró **88 720 tokens en cl100k_base y 92 305 en o200k_base** frente a Kern reversible, el 4,72 % y 4,83 % de los totales, respectivamente. Aportó **34 711 y 36 701 tokens adicionales** frente a la tabla anterior. Mejoró 6 300 archivos frente a esa tabla y 6 595 frente a Kern. La cabecera y el salto de línea están incluidos en las mediciones.

## Resultados

Los ahorros de esta tabla usan los 19 422 pares en los que el Kern reversible original produjo el AST esperado. Cada celda con dos cifras indica cl100k_base y o200k_base, en ese orden.

| Variante | Tokens ahorrados frente a Kern | Ahorro adicional frente a la tabla anterior | Archivos que mejoran respecto a la tabla anterior | Archivos que empeoran por tokenizador |
| --- | ---: | ---: | ---: | ---: |
| Tabla anterior | 54 009 / 55 604 | 0 / 0 | 0 | 0 / 0 |
| Cabecera con espacios | 75 250 / 78 384 | 21 241 / 22 780 | 5 664 | 9 / 9 |
| Cabecera y alias contextuales | 76 911 / 79 957 | 22 902 / 24 353 | 5 711 | 5 / 6 |
| Cabecera, alias contextuales y rutas | 88 185 / 91 664 | 34 176 / 36 060 | 6 272 | 7 / 8 |
| Selección por archivo | **88 720 / 92 305** | **34 711 / 36 701** | **6 300** | **0 / 0** |

El Kern reversible original suma 1 878 271 y 1 912 295 tokens en los 19 422 pares. En el conjunto de validación de 1 000 pares, 967 cumplieron el criterio de AST. El selector ahorró 4 458 y 4 669 tokens frente a Kern y 1 712 y 1 849 adicionales frente a la tabla anterior. Cambiar únicamente el formato de cabecera con el mapa anterior fijo ahorró 407 y 456 tokens adicionales en esa misma validación.

En compacto, el selector ahorró 43 453 y 45 341 tokens frente a Kern compacto y 21 038 y 22 026 adicionales frente a su tabla anterior, sobre 19 407 pares con AST esperado. Mejoró 4 515 archivos frente a la tabla anterior sin regresiones por tokenizador. Las cifras de reversible y compacto corresponden a codificaciones alternativas del mismo corpus.

## Formato y selección

La cabecera guarda pares de alias y términos separados por espacios, después de un acento grave y antes del primer salto de línea. Los términos pueden ser nombres o rutas de hasta cuatro nombres unidos por puntos. El empaquetador elige alias ausentes entre los nombres del archivo y resuelve los solapamientos desde la primera posición, dando prioridad al tramo más largo que empieza allí. El desempaquetador reconoce también la cabecera anterior formada por pares con signos de igualdad. Los literales de cadena y las f-strings quedan fuera de la búsqueda.

La búsqueda considera hasta veinte términos por archivo y hasta cuatro letras disponibles por término según la variante. Cada adición se mide codificando el archivo completo con ambos tokenizadores, lo que incluye el efecto de la puntuación y los espacios que rodean al alias. El selector prueba la cabecera con alias fijos, la búsqueda contextual, las rutas y una búsqueda de rutas que parte del mapa anterior. Solo admite candidatos que mejoran al menos un tokenizador sin aumentar la cuenta del otro frente a la tabla anterior. Entre esos candidatos elige la menor suma de ambas cuentas. Si ninguno cumple, conserva el resultado de la tabla anterior.

## Verificación

El programa retranspiló el Python original de 1 000 pares de validación y 19 000 de entrenamiento con la misma configuración. Todas las variantes recuperaron exactamente el texto original de Kern en los 20 000 pares, tanto en reversible como en compacto. Una comprobación sintética cubrió rutas solapadas, rutas con espacios, atributos con Unicode y literales que contienen texto idéntico a una ruta. La compilación y la comparación de AST se hicieron sin ejecutar código del corpus.

El emisor y compilador de partida ya tenían 578 AST distintos en reversible. En compacto había 579 AST distintos y 14 errores de análisis. Los ahorros destacados usan el subconjunto con AST igual para hacer comparable la cifra con la ronda anterior. Los JSON incluyen también los cómputos de los 20 000 pares. El tiempo de búsqueda depende de cuántos términos y alias se puedan probar. La repetición de validación produjo un JSON idéntico en 5,38 s de tiempo transcurrido (5,24 s de CPU de usuario). El pase de 19 000 pares tardó aproximadamente un minuto y medio en el equipo local, con ambos modos y todas las variantes.

## Reproducción

Los comandos y el snapshot están en la [guía de reproducción](../../README.md#reproduce).

[Prototipo](benchmark_symbol_tables.py) · [Validación](valid.json) · [Entrenamiento](train.json)
