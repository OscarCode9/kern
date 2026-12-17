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

La referencia es el archivo Python generado tal como se guarda en el repositorio.
La medición incluye saltos de línea y, en modo empaquetado, las cabeceras y
referencias. Solo se midió esta API. Los resultados dependen del formato y del
tokenizador.

| Representación | `cl100k_base` | Cambio frente a Python | `o200k_base` | Cambio frente a Python |
|---|---:|---:|---:|---:|
| Python generado | 702 | 0 % | 694 | 0 % |
| Kern editable, con sangría | 700 | −0,28 % | 696 | +0,29 % |
| Kern generado por `transpile` | 658 | −6,27 % | 654 | −5,76 % |
| Kern con `packed=True` | 603 | −14,10 % | 598 | −13,83 % |

Para repetir el conteo con `tiktoken` 0.14.0 y comprobar que las tres versiones
de Kern reconstruyen el mismo árbol sintáctico de Python, ejecuta desde la raíz
del repositorio el siguiente bloque.

```sh
.venv/bin/python - <<'PY'
import ast
from pathlib import Path
import tiktoken
from kern_compiler import compile_kern
from kern_transpiler import transpile

base = Path("examples/empleados")
python = (base / "api.py").read_text(encoding="utf-8")
versions = {
    "Python": python,
    "Kern editable": (base / "api.kern").read_text(encoding="utf-8"),
    "Kern generado": transpile(python),
    "Kern empaquetado": transpile(python, packed=True),
}
encodings = [tiktoken.get_encoding(n) for n in ("cl100k_base", "o200k_base")]
for name, text in versions.items():
    if name != "Python":
        assert ast.dump(ast.parse(compile_kern(text))) == ast.dump(ast.parse(python))
    print(name, *(len(enc.encode_ordinary(text)) for enc in encodings))
PY
```
