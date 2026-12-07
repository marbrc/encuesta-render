# db.py  ->  conexión a PostgreSQL (la base que usa Render / Neon).
#
# El programa se hizo primero para SQL Server y todo el repositorio.py está escrito con consultas de
# SQL Server. Para no reescribir las 1,200 líneas, este archivo funciona como un TRADUCTOR:
#   - recibe las consultas tal como están en repositorio.py
#   - les cambia lo que PostgreSQL entiende diferente (ver traducir())
#   - y regresa las filas de forma que r.NomDocente y r[0] sigan funcionando igual que antes.
import os
import re
from contextlib import contextmanager

import psycopg2

# La dirección de la base NO va escrita aquí: Render/Neon la dan en la variable DATABASE_URL.
# Ejemplo:  postgresql://usuario:contraseña@servidor/basededatos
DATABASE_URL = os.environ.get("DATABASE_URL", "")

# Errores de la base (los usa app.py para avisar sin tronar)
Error = psycopg2.Error
IntegrityError = psycopg2.IntegrityError


def conectar():
    if not DATABASE_URL:
        raise psycopg2.OperationalError("Falta la variable de entorno DATABASE_URL.")
    con = psycopg2.connect(DATABASE_URL)
    con.autocommit = False
    return con


# ---------------------------------------------------------------- traductor de consultas
# la hora de México (el servidor de Render trabaja en UTC)
AHORA = "(now() AT TIME ZONE 'America/Mexico_City')"


def traducir(sql):
    sql = sql.replace("dbo.", "")                                   # PostgreSQL no usa dbo.
    sql = sql.replace("?", "%s")                                    # los parámetros se escriben %s
    sql = re.sub(r"\bISNULL\(", "COALESCE(", sql, flags=re.I)       # ISNULL -> COALESCE
    sql = re.sub(r"GETDATE\(\)", AHORA, sql, flags=re.I)            # GETDATE() -> hora de México
    return sql


class Fila(tuple):
    """Una fila que se puede leer como r[0] o como r.NomDocente (sin importar mayúsculas)."""
    _nombres = {}

    def __getattr__(self, nombre):
        try:
            return self[self._nombres[nombre.lower()]]
        except KeyError:
            raise AttributeError(nombre)


class Cursor:
    """Envuelve el cursor de psycopg2 para que se use igual que el de pyodbc."""

    def __init__(self, cur):
        self.raw = cur

    def execute(self, sql, *params):
        # pyodbc recibe los parámetros sueltos (execute(sql, a, b)); psycopg2 los recibe en una tupla
        if len(params) == 1 and isinstance(params[0], (tuple, list)):
            params = tuple(params[0])
        self.raw.execute(traducir(sql), params or None)
        return self

    def _fila(self, datos):
        if datos is None:
            return None
        clase = type("Fila", (Fila,), {"_nombres": {
            c.name.lower(): i for i, c in enumerate(self.raw.description)}})
        return clase(datos)

    def fetchone(self):
        return self._fila(self.raw.fetchone())

    def fetchall(self):
        filas = self.raw.fetchall()
        if not filas:
            return []
        clase = type("Fila", (Fila,), {"_nombres": {
            c.name.lower(): i for i, c in enumerate(self.raw.description)}})
        return [clase(f) for f in filas]

    @property
    def rowcount(self):
        return self.raw.rowcount

    def close(self):
        self.raw.close()


@contextmanager
def transaccion():
    """with transaccion() as cur:  -> si todo sale bien hace commit, si algo falla hace rollback"""
    con = conectar()
    try:
        cur = Cursor(con.cursor())
        yield cur
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


if __name__ == "__main__":
    # prueba rápida:  python db.py
    with transaccion() as cur:
        cur.execute("SELECT current_database(), (SELECT COUNT(*) FROM Docente)")
        print("Conectado a:", *cur.fetchone())
