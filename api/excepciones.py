"""Manejo de errores de la API.

Todas las respuestas de error tienen el mismo formato JSON:

    {
        "error": {
            "codigo": 404,
            "tipo": "no_encontrado",
            "mensaje": "No se encontró el recurso solicitado.",
            "detalles": {...}        # solo en errores de validación (400)
        }
    }

Los errores inesperados devuelven 500 con un mensaje genérico: el detalle
técnico (traza, consultas SQL, etc.) se registra en el log del servidor y
nunca se envía al cliente.
"""

import logging

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import ProtectedError
from django.http import Http404, JsonResponse
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler
from rest_framework_simplejwt.exceptions import InvalidToken

logger = logging.getLogger(__name__)

TIPOS = {
    400: "datos_invalidos",
    401: "no_autenticado",
    403: "sin_permiso",
    404: "no_encontrado",
    405: "metodo_no_permitido",
    409: "conflicto",
    415: "formato_no_soportado",
    429: "demasiadas_solicitudes",
    500: "error_interno",
}

MENSAJES = {
    400: "Los datos enviados no son válidos. Revisa el detalle de cada campo.",
    404: "No se encontró el recurso solicitado.",
    500: "Ocurrió un error interno en el servidor. Intenta nuevamente más tarde.",
}


class Conflicto(exceptions.APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "No se puede completar la operación por un conflicto con otros datos."
    default_code = "conflicto"


def cuerpo_error(codigo, mensaje, detalles=None):
    error = {"codigo": codigo, "tipo": TIPOS.get(codigo, "error"), "mensaje": mensaje}
    if detalles:
        error["detalles"] = detalles
    return {"error": error}


def manejador_excepciones(exc, context):
    """Convierte cualquier excepción en una respuesta JSON con el código HTTP adecuado."""
    # Errores propios de Django que DRF no conoce
    if isinstance(exc, ProtectedError):
        exc = Conflicto(
            f"No se puede eliminar: tiene {len(exc.protected_objects)} registro(s) relacionado(s)."
        )
    elif isinstance(exc, DjangoValidationError):
        exc = exceptions.ValidationError({"no_field_errors": exc.messages})

    respuesta = exception_handler(exc, context)

    if respuesta is None:
        # Error no controlado: se registra completo en el servidor y se responde 500 genérico
        vista = context.get("view")
        logger.exception("Error no controlado en la API (%s)", vista.__class__.__name__ if vista else "-")
        return Response(cuerpo_error(500, MENSAJES[500]), status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    codigo = respuesta.status_code
    datos = respuesta.data
    if isinstance(exc, InvalidToken):
        # No se detalla si expiró, fue alterado o está en la lista negra
        respuesta.data = cuerpo_error(codigo, "El token no es válido, expiró o fue invalidado.")
    elif isinstance(exc, exceptions.ParseError):
        respuesta.data = cuerpo_error(400, "El cuerpo de la solicitud no es un JSON válido.")
    elif codigo == 400:
        respuesta.data = cuerpo_error(400, MENSAJES[400], datos)
    else:
        mensaje = datos.get("detail", "") if isinstance(datos, dict) else str(datos)
        if isinstance(exc, Http404) or (codigo == 404 and not mensaje):
            mensaje = MENSAJES[404]
        respuesta.data = cuerpo_error(codigo, str(mensaje) or "Error en la solicitud.")
    return respuesta


# Respuestas JSON para rutas /api/ que no existen o fallan fuera de una vista DRF
def error_404(request, exception=None):
    if request.path.startswith("/api/"):
        return JsonResponse(cuerpo_error(404, "La ruta solicitada no existe en la API."), status=404)
    from django.views.defaults import page_not_found

    return page_not_found(request, exception)


def error_500(request):
    if request.path.startswith("/api/"):
        return JsonResponse(cuerpo_error(500, MENSAJES[500]), status=500)
    from django.views.defaults import server_error

    return server_error(request)
