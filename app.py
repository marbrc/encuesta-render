import os
import smtplib
import threading
import time
from datetime import timedelta
from functools import wraps

import db
from flask import Flask, jsonify, render_template, request, session

import correo
import repositorio as repo
from db import transaccion

app = Flask(__name__)
# la llave con la que flask firma la cookie de la sesion, si alguien la cambia la sesion ya no sirve
app.secret_key = os.environ.get("SECRET_KEY", "encuesta-docente-utng-gtid243-cambiar-en-produccion")
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  PERMANENT_SESSION_LIFETIME=timedelta(days=7))

# ---------- PAGINAS ----------

# el login, el registro y recuperar contraseña estan en la misma pagina
@app.route("/")
def Inicio():
    return render_template("index.html")

# el marco, aqui esta el menú y la barra de arriba y adentro se cargan las pantallas
@app.route("/app")
def Marco():
    return render_template("marco.html")

# la entrada del alumno, el enlace con codigo llega aqui y aqui mismo contesta la encuesta
@app.route("/alumno")
def Alumno():
    return render_template("alumno.html")


# ---------- BASE DE DATOS (PostgreSQL) ----------
# Todo vive en PostgreSQL, ya tambien las preguntas (tabla Pregunta).
# datos/store.json, datos/codigos.json y datos/preguntas.json ya no se usan.

def con_bd(fn):
    """Convierte los errores de la BD en respuestas JSON en vez de un 500 feo."""
    @wraps(fn)
    def envoltura(*a, **k):
        try:
            return fn(*a, **k)
        except repo.ErrorDatos as e:
            return jsonify({"error": str(e)}), e.estado
        except db.IntegrityError:
            return jsonify({"error": "No se puede: el dato ya existe o tiene información relacionada "
                                     "(clases, encuestas, etc.)."}), 409
        except db.Error:
            app.logger.exception("Error con la base de datos")
            return jsonify({"error": "No se pudo usar la base de datos. Revisa la variable DATABASE_URL y que la base esté encendida."}), 500
    return envoltura



def solo_admin(fn):
    """las rutas del administrador, si no inicio sesion regresa 401 y el front lo manda al login"""
    @wraps(fn)
    def envoltura(*a, **k):
        if not session.get("id_admin"):
            return jsonify({"error": "Tu sesión terminó, vuelve a iniciar sesión."}), 401
        return fn(*a, **k)
    return envoltura


def cuerpo():
    d = request.get_json(silent=True)
    return d if isinstance(d, dict) else {}


# ---------- INTENTOS (para que no adivinen contraseñas ni codigos) ----------
# se guardan en memoria, si se reinicia flask se borran y no pasa nada
intentos = {}
candado = threading.Lock()
MAX_INTENTOS, ESPERA = 5, 300   # 5 intentos y luego 5 minutos de espera

def bloqueado(clave):
    with candado:
        n, desde = intentos.get(clave, (0, 0))
        if n >= MAX_INTENTOS and time.time() - desde < ESPERA:
            return True
        if time.time() - desde >= ESPERA:
            intentos.pop(clave, None)
        return False

def fallo(clave):
    with candado:
        n, desde = intentos.get(clave, (0, time.time()))
        intentos[clave] = (n + 1, desde)

def acierto(clave):
    with candado:
        intentos.pop(clave, None)


# ---------- SESIÓN: LOGIN, REGISTRO Y SALIR ----------
@app.route("/api/login", methods=["POST"])
@con_bd
def Login():
    d = cuerpo()
    llave = "login:" + str(d.get("correo", "")).strip().lower()
    if bloqueado(llave):
        return jsonify({"error": "Demasiados intentos. Espera 5 minutos y vuelve a intentar."}), 429
    try:
        with transaccion() as cur:
            usuario = repo.login(cur, d.get("correo"), d.get("clave"))
    except repo.ErrorDatos:
        fallo(llave)
        raise
    acierto(llave)
    session.clear()
    session["id_admin"] = usuario["id"]
    session.permanent = bool(d.get("recordar"))
    return jsonify(usuario)

# el registro ya NO es público: se hace desde el panel (pantalla admin/registrar)
# y solo un administrador con sesión puede crear otro. Al crearlo NO se cambia la sesión
# de quien lo está creando (antes se cerraba su sesión y entraba como el nuevo).
@app.route("/api/registro", methods=["POST"])
@solo_admin
@con_bd
def Registro():
    with transaccion() as cur:
        id_admin = repo.registrar_admin(cur, cuerpo())
        return jsonify(repo.admin_por_id(cur, id_admin)), 201

@app.route("/api/logout", methods=["POST"])
def Logout():
    session.clear()
    return jsonify({"ok": True})

# GET /api/yo  quien tiene la sesion iniciada, el marco lo pregunta al abrir
@app.route("/api/yo")
@solo_admin
@con_bd
def Yo():
    with transaccion() as cur:
        usuario = repo.admin_por_id(cur, session["id_admin"])
    if not usuario:
        session.clear()
        return jsonify({"error": "Tu cuenta ya no existe."}), 401
    return jsonify(usuario)


# ---------- MI CUENTA ----------
@app.route("/api/cuenta", methods=["PUT"])
@solo_admin
@con_bd
def CuentaDatos():
    with transaccion() as cur:
        repo.cambiar_datos(cur, session["id_admin"], cuerpo())
        return jsonify(repo.admin_por_id(cur, session["id_admin"]))

@app.route("/api/cuenta/correo", methods=["PUT"])
@solo_admin
@con_bd
def CuentaCorreo():
    d = cuerpo()
    with transaccion() as cur:
        repo.cambiar_correo(cur, session["id_admin"], d.get("correo"), d.get("clave"))
        return jsonify(repo.admin_por_id(cur, session["id_admin"]))

@app.route("/api/cuenta/clave", methods=["PUT"])
@solo_admin
@con_bd
def CuentaClave():
    d = cuerpo()
    with transaccion() as cur:
        repo.cambiar_clave(cur, session["id_admin"], d.get("actual"), d.get("nueva"))
    return jsonify({"ok": True})

@app.route("/api/cuenta/foto", methods=["PUT", "DELETE"])
@solo_admin
@con_bd
def CuentaFoto():
    foto = "" if request.method == "DELETE" else cuerpo().get("foto")
    with transaccion() as cur:
        repo.cambiar_foto(cur, session["id_admin"], foto)
        return jsonify(repo.admin_por_id(cur, session["id_admin"]))


# ---------- ADMINISTRADORES (agregar, activar y desactivar) ----------
# GET  /api/admins          la lista completa (activos e inactivos)
# PUT  /api/admins/<id>     {activo: true|false}  nunca se borra, solo se desactiva
@app.route("/api/admins", methods=["GET"])
@solo_admin
@con_bd
def Admins():
    with transaccion() as cur:
        return jsonify(repo.listar_admins(cur))

@app.route("/api/admins/<int:id_admin>", methods=["PUT"])
@solo_admin
@con_bd
def AdminEstatus(id_admin):
    activo = cuerpo().get("activo")
    if not isinstance(activo, bool):
        return jsonify({"error": "Manda activo en true o false."}), 400
    with transaccion() as cur:
        repo.cambiar_estatus_admin(cur, id_admin, activo, session.get("id_admin"))
        return jsonify(repo.listar_admins(cur))


# ---------- RECUPERAR CONTRASEÑA (3 pasos) ----------
# 1 POST /api/recuperar            {correo}                 manda el codigo de 6 numeros
# 2 POST /api/recuperar/verificar  {correo, codigo}         revisa el codigo antes de pedir la contraseña
# 3 POST /api/recuperar/cambiar    {correo, codigo, clave}  pone la contraseña nueva
@app.route("/api/recuperar", methods=["POST"])
@con_bd
def Recuperar():
    dir_correo = str(cuerpo().get("correo", "")).strip().lower()
    if "@" not in dir_correo:
        return jsonify({"error": "Escribe un correo válido."}), 400
    with transaccion() as cur:
        datos = repo.crear_recuperacion(cur, dir_correo)
    enviado = False
    if datos:
        try:
            enviado = correo.mandar_codigo(datos[0], datos[1], datos[2], repo.MINUTOS_CODIGO)
        except (smtplib.SMTPException, OSError):
            app.logger.exception("No se pudo mandar el correo")
            return jsonify({"error": "No se pudo mandar el correo. Revisa la configuración de correo.py."}), 502
    # por seguridad no se dice si el correo existe o no, el mensaje es el mismo
    return jsonify({"ok": True, "prueba": not correo.configurado(), "enviado": enviado})

@app.route("/api/recuperar/verificar", methods=["POST"])
@con_bd
def RecuperarVerificar():
    d = cuerpo()
    llave = "rec:" + str(d.get("correo", "")).strip().lower()
    if bloqueado(llave):
        return jsonify({"error": "Demasiados intentos. Pide un código nuevo en 5 minutos."}), 429
    try:
        with transaccion() as cur:
            repo.revisar_recuperacion(cur, d.get("correo"), d.get("codigo"))
    except repo.ErrorDatos:
        fallo(llave)
        raise
    return jsonify({"ok": True})

@app.route("/api/recuperar/cambiar", methods=["POST"])
@con_bd
def RecuperarCambiar():
    d = cuerpo()
    llave = "rec:" + str(d.get("correo", "")).strip().lower()
    if bloqueado(llave):
        return jsonify({"error": "Demasiados intentos. Pide un código nuevo en 5 minutos."}), 429
    try:
        with transaccion() as cur:
            repo.usar_recuperacion(cur, d.get("correo"), d.get("codigo"), d.get("clave"))
    except repo.ErrorDatos:
        fallo(llave)
        raise
    acierto(llave)
    return jsonify({"ok": True})


# ---------- CATÁLOGO Y EVALUACIONES ----------
# GET /api/datos  todo el catálogo (lo carga el admin al abrir)
@app.route("/api/datos")
@solo_admin
@con_bd
def Datos():
    with transaccion() as cur:
        return jsonify({
            "admin_carreras": repo.leer_carreras(cur),
            "admin_grupos": repo.leer_grupos(cur),
            "admin_docentes": repo.leer_docentes(cur),
            "admin_asignaturas": repo.leer_asignaturas(cur),
            "admin_plan": repo.leer_plan(cur),
            "admin_clases": repo.leer_clases(cur),
            "evaluaciones": repo.leer_evaluaciones(cur),
            "admin_preguntas": repo.leer_preguntas(cur),
        })

# PUT /api/datos/<clave>  el admin reemplaza una lista completa
SINCRONIZAR = {
    "admin_carreras": repo.sync_carreras,
    "admin_grupos": repo.sync_grupos,
    "admin_docentes": repo.sync_docentes,
    "admin_asignaturas": repo.sync_asignaturas,
    "admin_clases": repo.sync_clases,
}
LEER = {
    "admin_carreras": repo.leer_carreras,
    "admin_grupos": repo.leer_grupos,
    "admin_docentes": repo.leer_docentes,
    "admin_asignaturas": repo.leer_asignaturas,
    "admin_plan": repo.leer_plan,
    "admin_clases": repo.leer_clases,
}

@app.route("/api/datos/<clave>", methods=["PUT"])
@solo_admin
@con_bd
def GuardarDatos(clave):
    if clave not in SINCRONIZAR:
        return jsonify({"error": "Clave no válida."}), 400
    valor = request.get_json(silent=True)
    if not isinstance(valor, list):
        return jsonify({"error": "Se esperaba una lista."}), 400
    with transaccion() as cur:
        omitidas = SINCRONIZAR[clave](cur, valor)
        # Regresa cómo quedó en la BD para que el front se mantenga sincronizado
        return jsonify({"ok": True, "omitidas": omitidas or [], "lista": LEER[clave](cur)})

# POST /api/evaluaciones  el alumno manda {codigo, respuestas: {id_pregunta: calificacion}, comentario}
@app.route("/api/evaluaciones", methods=["POST"])
@con_bd
def NuevaEvaluacion():
    d = cuerpo()
    codigo = str(d.get("codigo", "")).strip().upper()
    if not codigo:
        return jsonify({"error": "Falta el código de acceso."}), 400
    with transaccion() as cur:
        repo.guardar_evaluacion(cur, codigo, d.get("respuestas"), d.get("comentario"))
    return jsonify({"ok": True}), 201


# ---------- PREGUNTAS ----------
# GET /api/preguntas  las activas en orden (las usa el alumno), el admin con ?todas=1 tambien ve las desactivadas
@app.route("/api/preguntas")
@con_bd
def Preguntas():
    todas = request.args.get("todas") == "1" and session.get("id_admin")
    with transaccion() as cur:
        return jsonify(repo.leer_preguntas(cur, solo_activas=not todas))

@app.route("/api/preguntas", methods=["POST"])
@solo_admin
@con_bd
def NuevaPregunta():
    with transaccion() as cur:
        repo.crear_pregunta(cur, cuerpo().get("texto"))
        return jsonify(repo.leer_preguntas(cur)), 201

@app.route("/api/preguntas/<int:id_p>", methods=["PUT", "DELETE"])
@solo_admin
@con_bd
def Pregunta(id_p):
    with transaccion() as cur:
        if request.method == "DELETE":
            accion = repo.borrar_pregunta(cur, id_p)
            return jsonify({"accion": accion, "lista": repo.leer_preguntas(cur)})
        d = cuerpo()
        repo.editar_pregunta(cur, id_p, d.get("texto"), d.get("activa"))
        return jsonify(repo.leer_preguntas(cur))

@app.route("/api/preguntas/orden", methods=["PUT"])
@solo_admin
@con_bd
def OrdenPreguntas():
    ids = request.get_json(silent=True)
    if not isinstance(ids, list):
        return jsonify({"error": "Se esperaba una lista."}), 400
    with transaccion() as cur:
        repo.ordenar_preguntas(cur, ids)
        return jsonify(repo.leer_preguntas(cur))


# ---------- CÓDIGOS DE ACCESO ----------
# GET  /api/codigos  la lista de todos los códigos, la usa el administrador
# POST /api/codigos  genera el código de una asignación, si ya tenía, el anterior deja de servir
@app.route("/api/codigos", methods=["GET", "POST"])
@solo_admin
@con_bd
def Codigos():
    with transaccion() as cur:
        if request.method == "GET":
            return jsonify(repo.listar_codigos(cur))

        datos = cuerpo()
        v = {k: str(datos.get(k, "")).strip()[:80] for k in ("grupo", "docente", "materia")}
        if not all(v.values()):
            return jsonify({"error": "Faltan los datos de la asignación."}), 400
        return jsonify(repo.generar_codigo(cur, v["grupo"], v["materia"], v["docente"])), 201

# GET    /api/codigos/K7M2QP  valida el código y regresa la clase, lo usa el alumno (no necesita sesion)
# DELETE /api/codigos/K7M2QP  desactiva el código (se queda guardado), lo usa el administrador
# PUT    /api/codigos/K7M2QP  {activo: true|false}  lo activa o desactiva de nuevo
@app.route("/api/codigos/<codigo>", methods=["GET", "DELETE", "PUT"])
@con_bd
def Codigo(codigo):
    codigo = codigo.strip().upper()
    if request.method in ("DELETE", "PUT") and not session.get("id_admin"):
        return jsonify({"error": "Tu sesión terminó, vuelve a iniciar sesión."}), 401
    with transaccion() as cur:
        if request.method == "DELETE":
            if not repo.revocar_codigo(cur, codigo):
                return jsonify({"error": "Código no válido."}), 404
            return jsonify({"ok": True})
        if request.method == "PUT":
            activo = cuerpo().get("activo")
            if not isinstance(activo, bool):
                return jsonify({"error": "Manda activo en true o false."}), 400
            return jsonify(repo.cambiar_activo_codigo(cur, codigo, activo))
        # un código desactivado SÍ existe, pero se le avisa al alumno que está desactivado
        d = repo.buscar_codigo(cur, codigo)
        if not d:
            return jsonify({"error": "Código no válido."}), 404
        if not d.get("activo", True):
            return jsonify({"error": "Este código está desactivado. Pídele a tu profesor que lo reactive."}), 403
        # y un código de una clase/grupo/carrera/docente desactivado ya no sirve
        d = repo.buscar_codigo_activo(cur, codigo)
        if not d:
            return jsonify({"error": "Ese código ya no está activo. Pídele uno nuevo a tu profesor."}), 404
        return jsonify(d)


# ---------- ELIMINADOS (papelera) ----------
# nada se borra de la base: se desactiva. Aquí se consulta y se puede restaurar.
@app.route("/api/eliminados", methods=["GET"])
@solo_admin
@con_bd
def Eliminados():
    with transaccion() as cur:
        return jsonify(repo.leer_eliminados(cur))

@app.route("/api/eliminados/<tipo>/<int:id_>", methods=["POST"])
@solo_admin
@con_bd
def Restaurar(tipo, id_):
    with transaccion() as cur:
        repo.restaurar_eliminado(cur, tipo, id_)
        return jsonify({"ok": True, "eliminados": repo.leer_eliminados(cur)})


# ---------- CALIFICAR EL SISTEMA ----------
@app.route("/api/opiniones", methods=["POST"])
@con_bd
def Opinion():
    d = cuerpo()
    with transaccion() as cur:
        repo.guardar_opinion(cur, d.get("estrellas"), d.get("comentario"), session.get("id_admin"))
    return jsonify({"ok": True}), 201


# Al arrancar (en Render lo ejecuta gunicorn): crea las tablas y los datos la primera vez
# y no hace nada si ya existen. Si la base no responde, la app igual abre y avisa en la terminal.
try:
    with transaccion() as cur:
        repo.asegurar_esquema(cur)
    print("✔ Base de datos lista")
except Exception as err:
    print("✘ No se pudo preparar la base de datos:", err)


if __name__ == "__main__":
    if not correo.configurado():
        print("ℹ correo sin configurar: los códigos para recuperar contraseña salen aquí en la terminal")
    app.run(debug=True)
