"""
Configuración del proyecto ZonaOcio (Evaluación Sumativa N°4).

Sitio web modular compuesto por dos aplicaciones:
  - videojuegos: página de inicio + catálogo de videojuegos.
  - peliculas:   cartelera de películas.

La información se almacena en una base de datos relacional MySQL/MariaDB
y se administra desde interfaces propias (Django Templates), con inicio de
sesión, perfiles de usuario (grupos y permisos) y recuperación de contraseña
por correo electrónico. No se utiliza Django Admin.

Desde la Evaluación N°4 también expone una API RESTful (Django REST Framework)
protegida con JWT (SimpleJWT) y documentada con Swagger/OpenAPI (drf-spectacular).

Las configuraciones sensibles (SECRET_KEY, credenciales de la base de
datos, etc.) NO se escriben en el código: se leen desde el archivo .env
mediante la librería python-dotenv. Ver .env.example.
"""

import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# Carga las variables definidas en el archivo .env (junto a manage.py)
load_dotenv(BASE_DIR / ".env")


def variable_lista(nombre, por_defecto=""):
    """Convierte 'a,b,c' en ['a', 'b', 'c'] (sin elementos vacíos)."""
    valor = os.getenv(nombre, por_defecto)
    return [elemento.strip() for elemento in valor.split(",") if elemento.strip()]


SECRET_KEY = os.environ["SECRET_KEY"]

DEBUG = os.getenv("DEBUG", "False").lower() in ("true", "1", "si")

ALLOWED_HOSTS = variable_lista("ALLOWED_HOSTS", "127.0.0.1,localhost")

CSRF_TRUSTED_ORIGINS = variable_lista("CSRF_TRUSTED_ORIGINS")


# Aplicaciones
INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Aplicaciones propias del proyecto
    "videojuegos",
    "peliculas",
    "cuentas",
    "ventas",
    # API RESTful (Evaluación N°4)
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "drf_spectacular",
    "drf_spectacular_sidecar",
    "api",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # Librería externa: WhiteNoise sirve los archivos estáticos (Bootstrap, imágenes)
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "zonaocio.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        # Carpeta global de plantillas (aquí vive base.html)
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "cuentas.context_processors.rol_usuario",
            ],
        },
    },
]

WSGI_APPLICATION = "zonaocio.wsgi.application"


# Base de datos relacional MySQL / MariaDB (visible desde phpMyAdmin).
# Todos los datos de conexión provienen del archivo .env
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.mysql",
        "NAME": os.environ["DB_NAME"],
        "USER": os.environ["DB_USER"],
        "PASSWORD": os.environ["DB_PASSWORD"],
        "HOST": os.getenv("DB_HOST", "localhost"),
        "PORT": os.getenv("DB_PORT", "3306"),
        "OPTIONS": {
            "charset": "utf8mb4",
            "init_command": "SET sql_mode='STRICT_TRANS_TABLES'",
        },
    }
}


# Validación de contraseñas de los usuarios
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]


# Autenticación
LOGIN_URL = "cuentas:login"
LOGIN_REDIRECT_URL = "cuentas:panel"
LOGOUT_REDIRECT_URL = "cuentas:login"

# El enlace de recuperación de contraseña (token) vence en 1 hora
PASSWORD_RESET_TIMEOUT = 60 * 60


# Correo electrónico (recuperación de contraseña).
# Con EMAIL_HOST definido en .env se envían correos reales por SMTP (ej: Gmail);
# si no, el correo se muestra en la terminal (útil para desarrollo).
EMAIL_HOST = os.getenv("EMAIL_HOST", "")
if EMAIL_HOST:
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
    EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
    EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
    EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", "True").lower() in ("true", "1", "si")
else:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", "ZonaOcio <no-responder@zonaocio.local>")


# ---------------------------------------------------------------------------
# API RESTful: Django REST Framework
# ---------------------------------------------------------------------------
REST_FRAMEWORK = {
    # Solo JWT: cada petición a la API debe traer "Authorization: Bearer <token>"
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ],
    # Por defecto todo endpoint exige estar autenticado
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    # Entrada y salida siempre en formato JSON
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    # Errores con formato JSON uniforme y sin exponer detalles internos
    "EXCEPTION_HANDLER": "api.excepciones.manejador_excepciones",
    # Paginación: evita devolver tablas completas en una sola respuesta
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 10,
    "DEFAULT_FILTER_BACKENDS": [
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    # Límite de peticiones para frenar ataques de fuerza bruta y abuso
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
        "rest_framework.throttling.ScopedRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "60/minute",
        "user": "300/minute",
        "autenticacion": "10/minute",
    },
    # Documentación OpenAPI generada automáticamente
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}


# ---------------------------------------------------------------------------
# JWT (SimpleJWT)
# ---------------------------------------------------------------------------
SIMPLE_JWT = {
    # Access token de vida corta; refresh token para renovarlo
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=int(os.getenv("JWT_ACCESS_MINUTOS", "15"))),
    "REFRESH_TOKEN_LIFETIME": timedelta(hours=int(os.getenv("JWT_REFRESH_HORAS", "24"))),
    # Cada renovación entrega un refresh nuevo e invalida el anterior (lista negra)
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "ALGORITHM": "HS256",
    # Clave de firma desde .env (si no se define, se usa la SECRET_KEY)
    "SIGNING_KEY": os.getenv("JWT_SIGNING_KEY", SECRET_KEY),
    "AUTH_HEADER_TYPES": ("Bearer",),
    "TOKEN_OBTAIN_SERIALIZER": "api.serializers.TokenConPerfilSerializer",
}


# ---------------------------------------------------------------------------
# Swagger / OpenAPI (drf-spectacular)
# ---------------------------------------------------------------------------
SPECTACULAR_SETTINGS = {
    "TITLE": "ZonaOcio API",
    "DESCRIPTION": (
        "API RESTful de ZonaOcio: mantenedores de clientes y videojuegos y la transacción "
        "de venta de videojuegos.\n\n"
        "**Cómo usarla:** 1) Obtén un token en `POST /api/token/` con tu usuario y contraseña. "
        "2) Presiona **Authorize** e ingresa el `access`. 3) Prueba los endpoints.\n\n"
        "**Perfiles:** el *Administrador* ve todos los campos, incluida la información sensible. "
        "Los demás perfiles (*Perfil Usuario*) ven solo los campos públicos y operacionales: "
        "sin correos, teléfonos, RUT completos ni datos financieros."
    ),
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "TAGS": [
        {"name": "Autenticación JWT", "description": "Obtener, renovar, validar e invalidar tokens."},
        {"name": "Mantenedor 1: Videojuegos", "description": "Catálogo de videojuegos (CRUD)."},
        {"name": "Mantenedor 2: Clientes", "description": "Clientes de la tienda (CRUD)."},
        {"name": "Transacción: Ventas", "description": "Venta de videojuegos: cliente + detalle de videojuegos."},
    ],
    "COMPONENT_SPLIT_REQUEST": True,
    # Swagger UI servido desde archivos locales (no depende de un CDN externo)
    "SWAGGER_UI_DIST": "SIDECAR",
    "SWAGGER_UI_FAVICON_HREF": "SIDECAR",
    "REDOC_DIST": "SIDECAR",
    "SWAGGER_UI_SETTINGS": {
        "persistAuthorization": True,
        "displayRequestDuration": True,
    },
}


# Internacionalización
LANGUAGE_CODE = "es-cl"
TIME_ZONE = "America/Santiago"
USE_I18N = True
USE_TZ = True


# Archivos estáticos (Bootstrap local, CSS propio e imágenes)
STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
