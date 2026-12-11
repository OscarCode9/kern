# Compresión reversible de repeticiones en Kern

El selector redujo el costo de la tabla reversible del 10 de diciembre en **54.247 tokens (3,03 %) con cl100k_base** y **56.641 (3,11 %) con o200k_base**. La comparación usa los mismos 19.422 programas y reproduce los totales publicados de la tabla en ambas particiones. Las cifras incluyen las cabeceras y las referencias que recibe el modelo.

| Codificación | Tokens cl100k_base | Tokens o200k_base | Programas que mejoran frente a la tabla previa |
|---|---:|---:|---:|
| Kern reversible | 1.878.271 | 1.912.295 | 0 |
| Tabla previa | 1.789.551 | 1.819.990 | 0 |
| Alias por inicial con respaldo de la tabla previa | 1.773.212 | 1.802.732 | 4.674 |
| Copia de fragmentos con respaldo de la tabla previa | 1.747.094 | 1.775.476 | 2.898 |
| Selección por programa, incluyendo combinaciones | **1.735.304** | **1.763.349** | **6.060** |

La copia de fragmentos produjo el mayor ahorro por sí sola. Los alias mejoraron más programas. El selector midió el programa completo con los dos tokenizadores y aceptó candidatos que reducían al menos una cuenta y mantenían o reducían la otra. Esto dio cero aumentos frente a la tabla previa. En los 967 programas válidos de la partición de validación, el selector ahorró 3.505 y 3.623 tokens adicionales.

## Cómo se recupera el texto

- **Alias por inicial.** El lector recuerda la última palabra de al menos cinco caracteres para cada inicial elegible. En la variante de rutas recuerda secuencias como `frames.completed_count` usando la inicial del último componente. Así, la segunda aparición de esa ruta puede escribirse como `C`. El codificador descarta la variante si una mayúscula literal se confundiría con una referencia. El escaneo también cubre el interior de cadenas, que se restauran antes de compilar.
- **Copia de fragmentos.** Una referencia entre acentos graves guarda la distancia hacia atrás y el número de caracteres que se copian del texto ya reconstruido. Por ejemplo, dos llamadas iguales a `sink.write(serialize(event,pretty=True,ensure_ascii=False))`, separadas por `sink.flush()`, permiten copiar la segunda llamada completa. La función sintética de prueba pasó de 34 a 30 tokens en ambos tokenizadores, con cabecera incluida. Los acentos graves literales se duplican en esta capa.
- **Selección.** Se prueban las dos técnicas sobre Kern y sobre la mejor tabla previa del programa. También se prueba copiar fragmentos después de aplicar alias. El resultado elegido debe expandirse al texto Kern original, carácter por carácter. Para decodificar, se llama primero a `repeats.expand` y luego a `benchmark_symbol_tables.unpack`.

## Alcance de la medición

Se retranspilaron 1.000 programas de validación y 19.000 de entrenamiento del corpus local CodeSearchNet. Se comprobó la recuperación exacta de cada variante generada. Los totales incluyen solo los programas cuyo Python reconstruido compiló y coincidió con el árbol sintáctico normalizado del original. La normalización del proyecto elimina las sentencias que contienen únicamente un literal de cadena. Los otros 578 programas ya diferían en Kern reversible. La prueba inspecciona y compila el código del corpus sin ejecutarlo.

Esta medición corresponde al prototipo de octubre con la compresión experimental de diciembre. El modo integrado se activa con `transpile(source, packed=True)` y se decodifica con `compile_kern()`. La tabla principal mide también esta implementación sobre los 18.384 programas comunes. [Comparación con Python](../../README.md#original-python-as-the-reference). La medición cubre la longitud del programa codificado. La capacidad de un modelo para leer o generar este formato directamente y el costo de enseñárselo quedan pendientes de evaluación.

## Reproducción

Los resultados usan Python 3.14.6, tiktoken 0.14.0 y la versión del compilador de octubre. Los JSON registran las huellas SHA-256 del código y de cada partición. Desde la raíz del repositorio, con los pares locales en las rutas indicadas, estos comandos reconstruyen el compilador en un directorio temporal y comparan ambos informes con los publicados.

```sh
exp=benchmark_results/optimization-2026-12-11
prior=benchmark_results/optimization-2026-12-10
snapshot=$(mktemp -d)
git archive db95a7507255e33991cac7ad59d4900c874898be -- kern_compiler.py kern_transpiler.py kern_compact.py | tar -xf - -C "$snapshot"
patch_file="$PWD/$prior/compiler-snapshot.patch"
(cd "$snapshot" && git apply --unidiff-zero "$patch_file")
mkdir "$snapshot/benchmark_results"
cp -R "$prior" "$exp" "$snapshot/benchmark_results/"
cp benchmark_roundtrip_local.py "$snapshot/"
python3 "$snapshot/$exp/test_repeats.py"
for split in valid train; do
    python3 "$snapshot/$exp/benchmark_repeats.py" "data/finetune_csn20k_v2/$split/pairs.jsonl" --output "$snapshot/$split.json" &&
    cmp "$snapshot/$split.json" "$exp/$split.json" || exit 1
done
```

[Prototipo](repeats.py) · [Benchmark](benchmark_repeats.py) · [Validación](valid.json) · [Entrenamiento](train.json) · [Tabla previa](../optimization-2026-12-10/round2/symbols/README.md)
