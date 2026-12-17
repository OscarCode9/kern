# API de empleados en Kern

Edita [api.kern](api.kern) y compílalo con Kern para generar [api.py](api.py).
El programa generado funciona por separado con FastAPI, Uvicorn y SQLite.
Es un ejemplo local sin autenticación. Usa datos de prueba.

## Ejecutar desde la raíz de Kern

Necesitas Python 3.11 o posterior y SQLite 3.35 o posterior. Si ya tienes el
entorno `.venv` preparado, puedes ejecutar directamente la última línea.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r examples/empleados/requirements.txt
.venv/bin/python kern_compiler.py examples/empleados/api.kern > examples/empleados/api.py
.venv/bin/python examples/empleados/api.py
```

Abre [la documentación interactiva](http://127.0.0.1:8000/docs) y selecciona
**Try it out** en cada operación. Con **Ctrl+C** detienes el servidor.
Los registros se conservan en `examples/empleados/empleados.sqlite3`.
Para usar otra base de datos, define `EMPLEADOS_DB` con la ruta del archivo
antes de arrancar.

| Método | Ruta | Resultado |
|---|---|---|
| POST | `/empleados` | Crea un empleado y devuelve su ID con estado 201 |
| GET | `/empleados` | Lista los empleados por ID |
| GET | `/empleados/{id}` | Devuelve un empleado |
| PUT | `/empleados/{id}` | Reemplaza nombre, email y puesto conservando el ID |
| DELETE | `/empleados/{id}` | Elimina el registro y devuelve 204 sin cuerpo |

## Probar el CRUD

En otra terminal, crea un empleado y usa el `id` de la respuesta en los
siguientes comandos. En una base recién creada el primer ID es 1.

```sh
URL=http://127.0.0.1:8000/empleados
curl -i -H 'Content-Type: application/json' -d '{"nombre":"Ana López","email":"ana@example.com","puesto":"Ventas"}' "$URL"
curl -i "$URL"
curl -i "$URL/1"
curl -i -X PUT -H 'Content-Type: application/json' -d '{"nombre":"Ana López","email":"ana@example.com","puesto":"Gerencia"}' "$URL/1"
curl -i -X DELETE "$URL/1"
```

La API devuelve 404 si el ID no existe, 409 si el correo ya pertenece a
otro empleado y 422 si los datos o el ID son inválidos.

## Pruebas

El 17 de diciembre de 2026 pasaron las cinco pruebas del ejemplo con Python
3.12.11, SQLite 3.49.1, FastAPI 0.168.1 y Uvicorn 0.58.0.

| Prueba | Resultado observado |
|---|---|
| Compilación | El compilador reprodujo `api.py` y la conversión de vuelta mantuvo el árbol sintáctico. |
| CRUD y persistencia | Se crearon dos empleados, se modificó uno, se reinició el servidor y se eliminó solo el registro elegido. |
| Correo duplicado | POST y PUT devolvieron 409 y ambos registros quedaron intactos. |
| Validación | Los datos inválidos y los identificadores fuera de rango devolvieron 422. |
| Recursos ausentes y OpenAPI | GET, PUT y DELETE devolvieron 404 para un ID inexistente. OpenAPI incluyó las cinco operaciones. |

```sh
.venv/bin/python -m unittest -v test_empleados
```

Las [pruebas](../../test_empleados.py) hacen solicitudes HTTP reales en puertos
locales asignados por el sistema. Usan bases temporales independientes de la
base del ejemplo.

## Tokens del ejemplo

La referencia es [api.py](api.py), el Python que genera el compilador a partir de
[api.kern](api.kern). Se cuentan los archivos completos con sus saltos de línea,
cabeceras y referencias. El archivo editable conserva la sangría y usa dos
tokens menos con `cl100k_base` y dos más con `o200k_base`.

| Representación | `cl100k_base` | Ahorro | `o200k_base` | Ahorro |
|---|---:|---:|---:|---:|
| Python generado | 702 | 0 % | 694 | 0 % |
| Kern editable, con sangría | 700 | 0,28 % | 696 | −0,29 % |
| `transpile(source)` | 658 | 6,27 % | 654 | 5,76 % |
| `transpile(source, compact=True)` | 646 | 7,98 % | 641 | 7,64 % |
| `transpile(source, packed=True)` | 603 | 14,10 % | 598 | 13,83 % |
| Prototipo local del 17 de diciembre | 550 | 21,65 % | 553 | 20,32 % |
| Prototipo con diccionario compartido | 535 | 23,79 % | 540 | 22,19 % |
| Adaptativo local con opción compacta | 549 | 21,79 % | 553 | 20,32 % |
| Adaptativo con diccionarios, sin renombrar | 535 | 23,79 % | 531 | 23,49 % |
| Adaptativo con diccionarios y opción compacta | **534** | **23,93 %** | **520** | **25,07 %** |

El [selector adaptativo](../../benchmark_results/adaptive/README.md) elige
por archivo y por tokenizador. Para obtener los 520 tokens necesita la tabla
de 2.304 entradas instalada en el decodificador. La tabla sola cuesta 12.157
tokens de `o200k_base` si se incluye como JSON en el mensaje. Para probar la
versión local de 553 tokens, omite `--table-size 2304`.

```sh
EXP=benchmark_results/adaptive
TMP=$(mktemp -d)
.venv/bin/python "$EXP/adaptive.py" --compact --table-size 2304 examples/empleados/api.py > "$TMP/message.txt"
.venv/bin/python "$EXP/adaptive.py" --decode "$TMP/message.txt" > "$TMP/api.py"
.venv/bin/python "$EXP/check_employees.py"
```

La prueba adaptativa ejecuta las cuatro pruebas HTTP para cada perfil.
Con los vocabularios adicionales se verificaron 33 combinaciones de perfil y
tokenizador. La copia de `api.py` en el directorio temporal es independiente de
la que se usa como referencia en este ejemplo.

Los [prototipos del 17 de diciembre](../../benchmark_results/optimization-2026-12-17/README.md)
comprimen la salida normal de `transpile(source)`. El local funciona solo con el
programa. El compartido presupone que el decodificador ya tiene el diccionario de
512 entradas. Enviar ese diccionario en cada petición costaría más que el ahorro
de esta API.

Para repetir las mediciones y las pruebas HTTP con el entorno del ejemplo,
ejecuta desde la raíz del repositorio el siguiente comando.

```sh
.venv/bin/python benchmark_results/optimization-2026-12-17/employees.py
```

Con `tiktoken` 0.14.0 se reprodujeron los conteos de la tabla. Las cuatro pruebas
HTTP pasaron en cada una de las seis variantes de Kern. El script comprueba
también que el Python reconstruido conserve el árbol sintáctico esperado.
Para `compact=True` usa el árbol transformado por `compact_tree`, ya que ese
perfil puede cambiar los nombres de las variables locales.
