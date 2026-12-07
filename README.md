# Sonrisalud SGC — Sistema de Gestión Clínica Odontológica

Aplicación web desarrollada en **Python**, **Django** y **Django REST Framework (DRF)** para la gestión clínica, agendamiento de horas, control de pacientes, facturación/subvenciones y trazabilidad de auditoría en clínicas odontológicas, con arquitectura híbrida de datos en **MySQL** y **MongoDB**.

---

## Arquitectura y módulos principales

* **Módulos funcionales:** autenticación y gestión de sesiones, administración de pacientes y ficha clínica, agenda médica, registro de atenciones clínicas, facturación/boletas/subvención SERPSALUD, endpoints REST en `/api/pacientes/` y registro de auditoría.
* **Control de acceso (RBAC):** autorización por rol (`Admin`, `Recepcionista`, `Odontologo`, `Auditor`) mediante decoradores en vistas web y clases de permiso en DRF (`TieneRolDRF`, `EsOdontologo`, `EsRecepcionista`, `EsAdmin`, `EsAuditor`, `EsOdontologoORecepcionista`, `EsRecepcionistaOAdmin`, `EsAdminOAuditor`), registrando eventos en bitácora ante accesos denegados.
* **Persistencia híbrida:** base de datos relacional en **MySQL** para entidades transaccionales y base de datos documental en **MongoDB** para eventos de auditoría.

---

## Requisitos previos

* **Python 3.13** (o versión compatible) y `pip`
* **MySQL Server 8.0** en ejecución
* **MongoDB** en ejecución
* **Git** y **Bruno API Client** (opcional para pruebas de endpoints REST)

---

## Instalación y puesta en marcha en entorno local

1. **Clonar el repositorio:**
   ```bash
   git clone [https://github.com/bastven/sonrisalud_sgc.git](https://github.com/bastven/sonrisalud_sgc.git)
   cd sonrisalud_sgc

1. Crear y activar el entorno virtual:
python -m venv env

En Windows (PowerShell):
.\env\Scripts\Activate.ps1

En Linux / macOS:
source env/bin/activate

2. Instalar dependencias:
pip install -r requirements.txt

3. Configurar variables de entorno:
Copia el archivo de ejemplo y completa tus valores locales (credenciales de SQLite, MongoDB y SECRET_KEY):
cp .env.example .env

4. Preparar las bases de datos y ejecutar migraciones:
Asegúrate de tener creados los servicios/bases de datos de MySQL y MongoDB configurados en .env, y luego ejecuta:
py manage.py makemigrations
py manage.py migrate

5. Crear usuario administrador (si no utilizas datos precargados):
py manage.py createsuperuser

6. Iniciar el servidor de desarrollo:
py manage.py runserver
(La aplicación quedará disponible en http://127.0.0.1:8000/.)

Verificación de salud y pruebas

Comprobación del proyecto Django:
py manage.py check


========================================================================
INSTRUCCIONES DE INSTALACIÓN Y EJECUCIÓN — SONRISALUD SGC
========================================================================

REQUISITOS PREVIOS EN EL COMPUTADOR DE DESTINO:
1. Tener instalado Python 3.10 o superior (marcar "Add Python to PATH" al instalar).
2. Tener instalado Visual Studio Code con la extensión oficial de Python.

------------------------------------------------------------------------
PASO 1: DESCOMPRIMIR Y ABRIR EL PROYECTO
------------------------------------------------------------------------
1. Descomprimir el archivo ZIP en una carpeta local (ejemplo: C:\Proyectos\sonrisalud_sgc).
2. Abrir Visual Studio Code -> Archivo -> Abrir carpeta -> seleccionar "sonrisalud_sgc".
3. Si dentro de la carpeta venía una carpeta llamada "env" del computador anterior, eliminarla antes de continuar.

------------------------------------------------------------------------
PASO 2: CREAR Y ACTIVAR EL ENTORNO VIRTUAL
------------------------------------------------------------------------
Abrir la terminal integrada en Visual Studio Code (Ctrl + Ñ o menú Terminal -> Nueva terminal) y ejecutar:

1. Crear el entorno virtual llamado "env":
   python -m venv env

2. Activar el entorno virtual:
   - En Windows (PowerShell):
     .\env\Scripts\Activate.ps1
   - En Windows (CMD / Símbolo del sistema):
     env\Scripts\activate.bat
   - En Linux / macOS:
     source env/bin/activate

   (Nota: Si PowerShell bloquea la ejecución de scripts, ejecutar primero:
    Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser)

3. Verificar que al inicio de la línea de la terminal aparezca "(env)".

------------------------------------------------------------------------
PASO 3: INSTALAR DEPENDENCIAS
------------------------------------------------------------------------
Con el entorno (env) activado, ejecutar:
   pip install --upgrade pip
   pip install -r requirements.txt

------------------------------------------------------------------------
PASO 4: VERIFICAR ARCHIVO .env Y MIGRACIONES
------------------------------------------------------------------------
1. Comprobar que el archivo ".env" esté en la raíz junto a "manage.py".
   (Si no estuviera, copiar ".env.example" y renombrarlo a ".env").
2. Como se incluye "db.sqlite3", los usuarios, pacientes, citas y boletas ya vienen cargados.
   Ejecutar de todas formas para verificar que no falten migraciones:
   python manage.py migrate

------------------------------------------------------------------------
PASO 5: SELECCIONAR INTÉRPRETE EN VS CODE Y EJECUTAR EL SISTEMA
------------------------------------------------------------------------
1. En VS Code, presionar Ctrl + Shift + P -> escribir "Python: Select Interpreter"
   y elegir el de la carpeta ".\env\Scripts\python.exe".
2. Iniciar el servidor de desarrollo:
   python manage.py runserver
3. Abrir el navegador e ingresar a:
   http://127.0.0.1:8000/

========================================================================