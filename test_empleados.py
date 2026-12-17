"""Compile the Kern example and exercise its generated Python over real HTTP."""

import ast
import json
import socket
import tempfile
import threading
import time
import unittest
from contextlib import contextmanager
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

import uvicorn

from examples.empleados import api
from kern_compiler import compile_kern
from kern_transpiler import transpile


ANA = {"nombre": "Ana López", "email": "ana@example.com", "puesto": "Ventas"}
LUIS = {"nombre": "Luis O'Neil", "email": "luis@example.com", "puesto": "Diseño"}


@contextmanager
def server(database):
    """Run on an OS-assigned port, never touching the user's database."""
    with patch.object(api, "DB", str(database)), socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        config = uvicorn.Config(api.app, log_level="error", ws="none")
        instance = uvicorn.Server(config)
        thread = threading.Thread(target=instance.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 5
            while not instance.started:
                if not thread.is_alive() or time.monotonic() > deadline:
                    raise RuntimeError("Uvicorn failed to start")
                time.sleep(0.01)
            yield listener.getsockname()
        finally:
            instance.should_exit = True
            thread.join(timeout=5)
            if thread.is_alive():
                raise RuntimeError("Uvicorn failed to stop")


class EmployeeTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.database = Path(folder) / "test.sqlite3"

    def request(self, method, path, status, data=None):
        body = json.dumps(data).encode() if data is not None else None
        conn = HTTPConnection(*self.address, timeout=5)
        try:
            conn.request(method, path, body, {"Content-Type": "application/json"})
            response = conn.getresponse()
            raw = response.read()
            self.assertEqual(response.status, status, raw)
            if status == 204:
                self.assertEqual(raw, b"")
                return None
            self.assertEqual(response.headers.get_content_type(), "application/json")
            return json.loads(raw)
        finally:
            conn.close()

    def test_generated_source_and_roundtrip(self):
        python_file = Path(api.__file__)
        kern = python_file.with_suffix(".kern").read_text(encoding="utf-8")
        generated = compile_kern(kern)
        self.assertEqual(python_file.read_text(encoding="utf-8"), generated + "\n")
        recovered = compile_kern(transpile(generated))
        self.assertEqual(ast.dump(ast.parse(generated)), ast.dump(ast.parse(recovered)))

    def test_crud_and_persistence(self):
        with server(self.database) as self.address:
            self.assertEqual(self.request("GET", "/empleados", 200), [])
            first = self.request("POST", "/empleados", 201, {**ANA, "nombre": " Ana López "})
            second = self.request("POST", "/empleados", 201, LUIS)
            self.assertEqual(first, {**ANA, "id": 1})
            self.assertEqual(second, {**LUIS, "id": 2})
            self.assertEqual(self.request("GET", "/empleados", 200), [first, second])
            updated = {**ANA, "nombre": "Ana Díaz", "email": "diaz@example.com", "puesto": "Gerencia"}
            result = self.request("PUT", "/empleados/1", 200, updated)
            self.assertEqual(result, {**updated, "id": 1})
        with server(self.database) as self.address:
            self.assertEqual(self.request("GET", "/empleados/1", 200), result)
            self.request("DELETE", "/empleados/1", 204)
            self.request("GET", "/empleados/1", 404)
            self.assertEqual(self.request("GET", "/empleados", 200), [second])

    def test_duplicate_email_does_not_modify_rows(self):
        with server(self.database) as self.address:
            first = self.request("POST", "/empleados", 201, ANA)
            second = self.request("POST", "/empleados", 201, LUIS)
            duplicate = {**LUIS, "email": ANA["email"].upper()}
            self.request("POST", "/empleados", 409, duplicate)
            self.request("PUT", "/empleados/2", 409, duplicate)
            self.assertEqual(self.request("GET", "/empleados", 200), [first, second])

    def test_invalid_data_and_ids(self):
        with server(self.database) as self.address:
            invalid = [
                {}, {"nombre": "Ana"}, {**ANA, "id": 7}, {**ANA, "nombre": "  "},
                {**ANA, "email": "incorrecto"}, {**ANA, "puesto": None},
                {**ANA, "puesto": "x" * 101}, {**ANA, "puesto": 12},
            ]
            for data in invalid:
                with self.subTest(data=data):
                    self.request("POST", "/empleados", 422, data)
            self.assertEqual(self.request("GET", "/empleados", 200), [])
            for value in ("abc", "0", "-1", str(2**63)):
                self.request("GET", f"/empleados/{value}", 422)
            self.request("PUT", "/empleados/1", 422, {"puesto": "Ventas"})

    def test_missing_employee_and_openapi(self):
        with server(self.database) as self.address:
            self.request("GET", "/empleados/42", 404)
            self.request("PUT", "/empleados/42", 404, ANA)
            self.request("DELETE", "/empleados/42", 404)
            routes = self.request("GET", "/openapi.json", 200)["paths"]
            self.assertEqual(set(routes["/empleados"]), {"get", "post"})
            self.assertEqual(set(routes["/empleados/{id}"]), {"get", "put", "delete"})
