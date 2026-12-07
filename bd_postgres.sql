-- ============================================================================
-- BASE DE DATOS DE LA ENCUESTA DOCENTE para PostgreSQL (la que se usa en Render)
-- Es la misma base de bd.sql (SQL Server): mismas tablas, mismos campos y mismos datos.
-- Lo que cambia es solo la sintaxis: bit/tinyint -> smallint, datetime -> timestamp,
-- varbinary -> bytea, varchar(max) -> text, HASHBYTES -> sha256, GETDATE() -> now().
-- La app la ejecuta sola la primera vez que arranca (ver asegurar_esquema en repositorio.py).
-- ============================================================================

--=====================================
-- 1. TABLA CARRERA
--=====================================
CREATE TABLE Carrera(
    id_carrera int not null CONSTRAINT PK_Carrera PRIMARY KEY,
    NomCarrera varchar(60) not null,
    --1 = activa, 0 = eliminada (baja lógica: no se borra para no perder el historial)
    activo smallint not null DEFAULT 1
);
;
--=====================================
-- 2. TABLA GRUPO (FK a Carrera)
--=====================================
CREATE TABLE Grupo(
    id_grupo int not null CONSTRAINT PK_Grupo PRIMARY KEY,
    --la clave no se puede repetir, ejemplo GTID243
    ClaveGrupo varchar(7) not null CONSTRAINT UQ_Grupo_ClaveGrupo UNIQUE,
    Cuatrimestre smallint not null
        CONSTRAINT CK_Grupo_Cuatrimestre CHECK (Cuatrimestre BETWEEN 1 AND 11),
    --0 = todavía falta capturar cuántos alumnos hay; la pantalla pide mínimo 1 al capturar
    CantidadAlumnos int not null
        CONSTRAINT CK_Grupo_CantidadAlumnos CHECK (CantidadAlumnos BETWEEN 0 AND 100),
    id_carrera int not null,
    --1 = activo, 0 = eliminado (baja lógica)
    activo smallint not null DEFAULT 1,
    CONSTRAINT FK_Grupo_Carrera FOREIGN KEY (id_carrera) REFERENCES Carrera (id_carrera)
);
;
;
--=====================================
-- 3. TABLA ASIGNATURA (solo el nombre, una vez por materia)
-- antes guardaba también carrera/cuatrimestre/grupo y la misma materia se repetía
-- una vez por cada grupo; ahora eso vive en Plan_Estudio
--=====================================
CREATE TABLE Asignatura(
    id_asignatura int not null CONSTRAINT PK_Asignatura PRIMARY KEY,
    NomAsignatura varchar(60) not null,
    activo smallint NOT NULL DEFAULT 1
);
;
-- un solo registro activo por nombre (los desactivados se conservan para no perder historial)
CREATE UNIQUE INDEX UQ_Asignatura_NombreActivo ON Asignatura (NomAsignatura) WHERE activo = 1
;
--=====================================
-- 3.1 TABLA PLAN_ESTUDIO (FK a Carrera y Asignatura)
-- qué materias tocan en cada carrera y cuatrimestre; de aquí el grupo saca sus materias
--=====================================
CREATE TABLE Plan_Estudio(
    id_plan int not null CONSTRAINT PK_Plan_Estudio PRIMARY KEY,
    id_carrera int not null,
    Cuatrimestre smallint not null
        CONSTRAINT CK_Plan_Cuatrimestre CHECK (Cuatrimestre BETWEEN 1 AND 11),
    id_asignatura int not null,
    CONSTRAINT FK_Plan_Carrera FOREIGN KEY (id_carrera) REFERENCES Carrera (id_carrera),
    CONSTRAINT FK_Plan_Asignatura FOREIGN KEY (id_asignatura) REFERENCES Asignatura (id_asignatura),
    --una materia no se repite en la misma carrera y cuatrimestre
    CONSTRAINT UQ_Plan_Estudio UNIQUE (id_carrera, Cuatrimestre, id_asignatura)
);
;
--=====================================
-- 4. TABLA DOCENTE
--=====================================
CREATE TABLE Docente(
    id_docente int not null CONSTRAINT PK_Docente PRIMARY KEY,
    NomDocente varchar(60) not null,
    ApellidoPaterno varchar(50) not null,
    ApellidoMaterno varchar(50) null,
    --1 = activo, 0 = inactivo (en SQL Server el BOOLEAN es smallint)
    Estatus smallint not null DEFAULT 1,
    --el correo es opcional por ahora porque todavia no lo tenemos
    Correo varchar(100) null
);
;
--el correo no se puede repetir, pero si puede haber varios vacios (NULL)
CREATE UNIQUE INDEX UQ_Docente_Correo ON Docente (Correo) WHERE Correo IS NOT NULL
;
--=====================================
-- 5. TABLA ADMINISTRADOR
-- es el usuario del sistema y su rol es administrador (puede hacer todo)
-- tiene los mismos datos que Docente pero sin asignatura
--=====================================
CREATE TABLE Administrador(
    id_admin int not null CONSTRAINT PK_Administrador PRIMARY KEY,
    NomAdmin varchar(60) not null,
    ApellidoPaterno varchar(50) not null,
    ApellidoMaterno varchar(50) null,
    --el correo es el usuario para entrar y no se puede repetir
    Correo varchar(100) not null CONSTRAINT UQ_Administrador_Correo UNIQUE,
    --la contrasena se guarda encriptada (SHA-256) no en texto normal
    Contrasena bytea not null,
    --1 = activo, 0 = inactivo
    Estatus smallint not null DEFAULT 1,
    --la foto de perfil se guarda como texto (data:image/...;base64) y es opcional
    Foto text null,
    --cuando se registro y la ultima vez que entro, se ve en la pantalla de cuenta
    FechaRegistro timestamp not null DEFAULT (now() AT TIME ZONE 'America/Mexico_City'),
    UltimoAcceso timestamp null
);
;
--=====================================
-- 6. TABLA CLASE (FK a Grupo, Asignatura y Docente)
--=====================================
CREATE TABLE Clase(
    id_clase int not null CONSTRAINT PK_Clase PRIMARY KEY,
    id_grupo int not null,
    id_asignatura int not null,
    id_docente int not null,
    --1 = activa, 0 = eliminada (baja lógica: se conserva por las encuestas que ya tenga)
    activo smallint not null DEFAULT 1,
    CONSTRAINT FK_Clase_Grupo FOREIGN KEY (id_grupo) REFERENCES Grupo (id_grupo),
    CONSTRAINT FK_Clase_Asignatura FOREIGN KEY (id_asignatura) REFERENCES Asignatura (id_asignatura),
    CONSTRAINT FK_Clase_Docente FOREIGN KEY (id_docente) REFERENCES Docente (id_docente)
);
;
-- una materia solo puede tener un docente por grupo (entre las clases activas)
CREATE UNIQUE INDEX UQ_Clase_Grupo_Asignatura ON Clase (id_grupo, id_asignatura) WHERE activo = 1
;
--=====================================
-- 7. TABLA DOCENTE_GRUPO (llave primaria compuesta)
--=====================================
CREATE TABLE Docente_Grupo(
    id_asignatura int not null,
    id_docente int not null,
    -- baja lógica: cuando un docente deja de dar una materia el enlace no se borra, solo se desactiva
    activo smallint not null DEFAULT 1,
    CONSTRAINT PK_Docente_Grupo PRIMARY KEY (id_asignatura, id_docente),
    CONSTRAINT FK_DocenteGrupo_Asignatura FOREIGN KEY (id_asignatura) REFERENCES Asignatura (id_asignatura),
    CONSTRAINT FK_DocenteGrupo_Docente FOREIGN KEY (id_docente) REFERENCES Docente (id_docente)
);
;
--=====================================
-- 8. TABLA CLAVE_ACCESO (FK a Clase)
-- el Codigo es el de 6 letras que va en el enlace del alumno (ej. K7M2QP)
-- antes lo agregaba python solito, ahora ya viene desde aqui
--=====================================
CREATE TABLE Clave_Acceso(
    id_acceso int not null CONSTRAINT PK_Clave_Acceso PRIMARY KEY,
    id_clase int not null,
    -- el código se conserva; si el admin lo desactiva, el alumno ve "código desactivado" y luego se puede reactivar
    Codigo varchar(6) null,
    FechaCreacion timestamp not null DEFAULT (now() AT TIME ZONE 'America/Mexico_City'),
    --1 = activo, 0 = desactivado (el código sigue guardado)
    activo smallint not null DEFAULT 1,
    CONSTRAINT FK_ClaveAcceso_Clase FOREIGN KEY (id_clase) REFERENCES Clase (id_clase)
);
;
--el codigo no se puede repetir pero puede haber varios NULL (los revocados)
CREATE UNIQUE INDEX UQ_ClaveAcceso_Codigo ON Clave_Acceso (Codigo) WHERE Codigo IS NOT NULL
;
--=====================================
-- 9. TABLA ENCUESTA (FK a Clave_Acceso)
-- una fila = un alumno que contesto la encuesta de una clase
--=====================================
CREATE TABLE Encuesta(
    id_encuesta int not null CONSTRAINT PK_Encuesta PRIMARY KEY,
    --si no mandan fecha se pone la fecha y hora actual solita
    FechaEncuesta timestamp not null DEFAULT (now() AT TIME ZONE 'America/Mexico_City'),
    Comentario varchar(300) null,
    id_acceso int not null,
    CONSTRAINT FK_Encuesta_ClaveAcceso FOREIGN KEY (id_acceso) REFERENCES Clave_Acceso (id_acceso)
);
;
--=====================================
-- 10. TABLA PREGUNTA (ya NO depende de Encuesta)
-- ANTES cada encuesta tenia sus propias 12 preguntas copiadas y no habia donde guardar
-- "las preguntas del sistema", por eso estaban en un json. Ahora Pregunta es el catalogo
-- de las 12 preguntas y la Respuesta es la que une la Pregunta con la Encuesta
--=====================================
CREATE TABLE Pregunta(
    id_pregunta int not null CONSTRAINT PK_Pregunta PRIMARY KEY,
    --el orden en que le salen al alumno
    NumPregunta smallint not null CONSTRAINT CK_Pregunta_Num CHECK (NumPregunta > 0),
    Texto varchar(250) not null,
    --si una pregunta ya tiene respuestas no se puede borrar, solo se desactiva (Activa = 0)
    Activa smallint not null DEFAULT 1
);
;
--=====================================
-- 11. TABLA RESPUESTA (FK a Pregunta y a Encuesta)
--=====================================
CREATE TABLE Respuesta(
    id_respuesta int not null CONSTRAINT PK_Respuesta PRIMARY KEY,
    --la escala de calificacion del sistema es del 5 al 10
    Calificacion smallint not null
        CONSTRAINT CK_Respuesta_Calificacion CHECK (Calificacion BETWEEN 5 AND 10),
    id_pregunta int not null,
    id_encuesta int not null,
    CONSTRAINT FK_Respuesta_Pregunta FOREIGN KEY (id_pregunta) REFERENCES Pregunta (id_pregunta),
    CONSTRAINT FK_Respuesta_Encuesta FOREIGN KEY (id_encuesta) REFERENCES Encuesta (id_encuesta),
    --en una misma encuesta cada pregunta se contesta una sola vez
    CONSTRAINT UQ_Respuesta_Encuesta_Pregunta UNIQUE (id_encuesta, id_pregunta)
);
;
--=====================================
-- 12. TABLA RECUPERACION (FK a Administrador)
-- cuando alguien olvida su contrasena se le manda un codigo de 6 numeros al correo
-- el codigo tambien se guarda encriptado y solo sirve 15 minutos y una sola vez
--=====================================
CREATE TABLE Recuperacion(
    id_recuperacion int not null CONSTRAINT PK_Recuperacion PRIMARY KEY,
    id_admin int not null,
    Codigo bytea not null,
    FechaExpira timestamp not null,
    Usado smallint not null DEFAULT 0,
    CONSTRAINT FK_Recuperacion_Administrador FOREIGN KEY (id_admin) REFERENCES Administrador (id_admin)
);
;
--=====================================
-- 13. TABLA OPINION (FK a Administrador)
-- lo que mandan en "Calificar el sistema", de 1 a 5 estrellas
--=====================================
CREATE TABLE Opinion(
    id_opinion int not null CONSTRAINT PK_Opinion PRIMARY KEY,
    Estrellas smallint not null CONSTRAINT CK_Opinion_Estrellas CHECK (Estrellas BETWEEN 1 AND 5),
    Comentario varchar(300) null,
    FechaOpinion timestamp not null DEFAULT (now() AT TIME ZONE 'America/Mexico_City'),
    --puede quedar en NULL si la manda alguien sin sesion
    id_admin int null,
    CONSTRAINT FK_Opinion_Administrador FOREIGN KEY (id_admin) REFERENCES Administrador (id_admin)
);
;
--========================================================================
-- INSERCION DE DATOS REALES
--========================================================================

----------------------------
-- 1. CARRERA
----------------------------
INSERT INTO Carrera (id_carrera, NomCarrera) VALUES
(1, 'Desarrollo de Software Multiplataforma'),
(2, 'Infraestructura de Redes Digitales'),
(3, 'Entornos Virtuales y Negocios Digitales'),
(4, 'Diseño y Animación Digital')
;
----------------------------
-- 2. GRUPO (el cuatrimestre es una columna de Grupo)
-- la cantidad de alumnos queda en 0 hasta tener los numeros reales
----------------------------
INSERT INTO Grupo (id_grupo, ClaveGrupo, Cuatrimestre, CantidadAlumnos, id_carrera) VALUES
(1, 'GTID241', 4, 0, 1),
(2, 'GTID242', 4, 0, 1),
(3, 'GTID243', 4, 0, 1),
(4, 'GTID244', 4, 0, 1)
;
----------------------------
-- 3. ASIGNATURA (solo nombres únicos, sin carrera ni cuatrimestre)
----------------------------
INSERT INTO Asignatura (id_asignatura, NomAsignatura) VALUES
(1, 'Inglés IV'),
(2, 'Ética Profesional'),
(3, 'Cálculo de Varias Variables'),
(4, 'Aplicaciones Web'),
(5, 'Estructura de Datos'),
(6, 'Desarrollo de Aplicaciones Móviles'),
(7, 'Análisis y Diseño de Software')
;
----------------------------
-- 3.1 PLAN_ESTUDIO
-- qué materias tocan en cada carrera y cuatrimestre (los 4 grupos son de Software, 4°)
----------------------------
INSERT INTO Plan_Estudio (id_plan, id_carrera, Cuatrimestre, id_asignatura) VALUES
(1, 1, 4, 1),
(2, 1, 4, 2),
(3, 1, 4, 3),
(4, 1, 4, 4),
(5, 1, 4, 5),
(6, 1, 4, 6),
(7, 1, 4, 7)
;
----------------------------
-- 4. DOCENTE (todavia sin correo, por eso queda en NULL)
----------------------------
INSERT INTO Docente (id_docente, NomDocente, ApellidoPaterno, ApellidoMaterno, Estatus) VALUES
(1, 'Anastasio', 'Rodríguez', 'García', 1),
(2, 'Juana Andrea', 'Godoy', 'Barrera', 1),
(3, 'Gabriel', 'Barrón', 'Rodríguez', 1),
(4, 'J. Refugio', 'Rubio', 'Hernández', 1),
(5, 'Daniel', 'Sustaita', 'Cruces', 1),
(6, 'Javier Jesús', 'Torres', 'Yáñez', 1),
(7, 'Apolinar', 'Trejo', 'Cuevas', 1),
(8, 'Ricardo', 'Muro', 'Gómez', 1),
(9, 'María Teresa', 'Díaz', 'Robledo', 1),
(10, 'José De Jesús Eduardo', 'Barrientos', 'Avalos', 1),
(11, 'Maricela', 'Méndez', 'Mendoza', 1),
(12, 'Víctor Noel', 'García', 'Valencia', 1),
(13, 'Gerardo', 'Parra', 'Rodríguez', 1),
(14, 'José Gerardo', 'Reyna', 'Ibarra', 1),
(15, 'Elsa Verónica', 'Martínez', 'Mejía', 1),
(16, 'Guillermo', 'Hernández', 'Ojeda', 1),
(17, 'Anireya', 'Saavedra', 'Pérez', 1),
(18, 'Julia', 'Ruíz', 'Herbert', 1),
(19, 'Estefanía', 'Salazar', 'Alcaraz', 1),
(20, 'Gerson Gastón', 'García', 'Peralta', 1),
(21, 'Maciel', 'Romo', 'Zamarrón', 1),
(22, 'Daniel Eduardo', 'Torrejón', 'Rojel', 1),
(23, 'Pamela', 'Villanueva', 'Gaytán', 1),
(24, 'Rosa Yasiris', 'Ramírez', 'Pérez', 1),
(25, 'Eric', 'Domenzain', 'Morales', 1),
(26, 'Jimena', 'Torres', 'Godínez', 1),
(27, 'Ariadna Marcela', 'Ramírez', 'Oros', 1),
(28, 'Luis Gerardo', 'Aguayo', 'López', 1),
(29, 'Javier', 'Méndez', 'Ramirez', 1)
;
----------------------------
-- 5. ADMINISTRADOR (tu usuario, con rol administrador)
-- HASHBYTES encripta la contrasena antes de guardarla
-- python la encripta igualito (sha256) asi que con esta misma contraseña entras a la pagina
-- el apellido materno queda en NULL porque no lo tenemos
----------------------------
INSERT INTO Administrador (id_admin, NomAdmin, ApellidoPaterno, ApellidoMaterno, Correo, Contrasena, Estatus) VALUES
(1, 'Mar', 'Barcenas', NULL, 'maarbrcs@gmail.com', sha256('123456789'::bytea), 1)
;
----------------------------
-- 6. PREGUNTA (las 12 preguntas de la encuesta, del 5 al 10)
-- ya no cuelgan de una encuesta, son el catalogo y las comparten todas las encuestas
-- formato: (id, numero, texto, activa)
----------------------------
INSERT INTO Pregunta (id_pregunta, NumPregunta, Texto, Activa) VALUES
(1, 1, 'El docente expone los contenidos y prácticas de su asignatura de manera clara, gradual y congruente.', 1),
(2, 2, 'El docente proporciona orientación y apoyo a los alumnos con problemas de aprendizaje.', 1),
(3, 3, 'Propicia un ambiente de confianza y de participación durante la clase.', 1),
(4, 4, 'Establece controles de evaluación del aprendizaje considerando: exámenes parciales, participación, trabajos, prácticas, etc.', 1),
(5, 5, 'El docente da seguimiento al programa, considerando los propósitos y contenidos, a fin de lograr el saber, el saber hacer y el saber ser.', 1),
(6, 6, 'El docente emplea métodos didácticos (gráficas, folletos, acetatos, ilustraciones, dinámicas de grupo o trabajos en equipo) para facilitar la comprensión de los temas.', 1),
(7, 7, 'El docente proporciona mayores referencias sobre los temas que se les dificultan a los alumnos.', 1),
(8, 8, 'El docente responde todas las preguntas formuladas por los alumnos.', 1),
(9, 9, 'El docente muestra disposición para atender a los alumnos dentro y fuera de clase para resolver y aclarar preguntas o dudas en temas que te interesen.', 1),
(10, 10, 'El nivel de dificultad de los ejemplos de clase es congruente con el de los exámenes.', 1),
(11, 11, 'El docente entra a tiempo a clase.', 1),
(12, 12, 'El docente fomenta el auto-aprendizaje o actividades de lectura.', 1)
;