import os, sqlite3, uvicorn
from contextlib import asynccontextmanager, closing, contextmanager
from typing import Annotated
from fastapi import FastAPI, HTTPException, Path, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field
DB=os.getenv("EMPLEADOS_DB",os.path.join(os.path.dirname(__file__),"empleados.sqlite3"))
EmpleadoId=Annotated[int,Path(ge=1,le=9223372036854775807)]
class DatosEmpleado(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True)
    nombre:str=Field(min_length=1,max_length=100)
    email:EmailStr
    puesto:str=Field(min_length=1,max_length=100)
class Empleado(DatosEmpleado):
    id:int
@contextmanager

def conexion():
    try:
        with closing(sqlite3.connect(DB)) as db, db:
            db.row_factory=sqlite3.Row
            yield db
    except sqlite3.IntegrityError as error:
        if error.sqlite_errorcode!=sqlite3.SQLITE_CONSTRAINT_UNIQUE:
            raise
        raise HTTPException(409,"El correo ya está registrado") from error
@asynccontextmanager

async def inicio(app):
    with conexion() as db:
        db.execute("CREATE TABLE IF NOT EXISTS empleados (id INTEGER PRIMARY KEY AUTOINCREMENT, nombre TEXT NOT NULL, email TEXT NOT NULL COLLATE NOCASE UNIQUE, puesto TEXT NOT NULL)")
    yield
app=FastAPI(title="API de empleados",lifespan=inicio)
def requerido(fila):
    if fila is None:
        raise HTTPException(404,"Empleado no encontrado")
    return dict(fila)
@app.post("/empleados",status_code=201)

def crear(datos: DatosEmpleado) -> Empleado:
    with conexion() as db:
        fila=db.execute("INSERT INTO empleados(nombre,email,puesto) VALUES (:nombre,:email,:puesto) RETURNING *",datos.model_dump()).fetchone()
        return dict(fila)
@app.get("/empleados")

def listar() -> list[Empleado]:
    with conexion() as db:
        return [dict(fila) for fila in db.execute("SELECT * FROM empleados ORDER BY id")]
@app.get("/empleados/{id}")

def obtener(id: EmpleadoId) -> Empleado:
    with conexion() as db:
        return requerido(db.execute("SELECT * FROM empleados WHERE id=?",(id,)).fetchone())
@app.put("/empleados/{id}")

def actualizar(id: EmpleadoId, datos: DatosEmpleado) -> Empleado:
    with conexion() as db:
        valores=datos.model_dump()
        valores["id"]=id
        fila=db.execute("UPDATE empleados SET nombre=:nombre,email=:email,puesto=:puesto WHERE id=:id RETURNING *",valores).fetchone()
        return requerido(fila)
@app.delete("/empleados/{id}",status_code=204)

def eliminar(id: EmpleadoId):
    with conexion() as db:
        if db.execute("DELETE FROM empleados WHERE id=?",(id,)).rowcount==0:
            raise HTTPException(404,"Empleado no encontrado")
    return Response(status_code=204)
if __name__=="__main__":
    uvicorn.run(app,host="127.0.0.1",port=8000)
