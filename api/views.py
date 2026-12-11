"""Endpoints RESTful de la API de ZonaOcio.

Recursos:
  /api/videojuegos/   Mantenedor 1  (GET, POST, PUT, DELETE)
  /api/clientes/      Mantenedor 2  (GET, POST, PUT, DELETE)
  /api/ventas/        Transacción   (GET, POST, PUT, DELETE)
  /api/perfil/        Perfil del usuario autenticado
"""

from django.db import transaction
from django.db.models import Prefetch
from drf_spectacular.utils import (
    OpenApiExample, OpenApiResponse, PolymorphicProxySerializer, extend_schema, extend_schema_view,
)
from rest_framework import status, viewsets
from rest_framework.decorators import api_view
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework_simplejwt.views import (
    TokenBlacklistView, TokenObtainPairView, TokenRefreshView, TokenVerifyView,
)

from cuentas.roles import obtener_rol
from ventas.models import Cliente, DetalleVenta, Venta
from ventas.servicios import anular_venta, crear_venta, modificar_venta
from videojuegos.models import Videojuego

from . import serializers as s
from .permisos import PermisoPorPerfil, SerializerPorPerfilMixin, perfil_api

# Solo se exponen los métodos que pide la API (sin PATCH)
METODOS = ["get", "post", "put", "delete", "head", "options"]


# ---------------------------------------------------------------------------
# Documentación de respuestas de error comunes (Swagger)
# ---------------------------------------------------------------------------
def ejemplo_error(codigo, tipo, mensaje, detalles=None):
    error = {"codigo": codigo, "tipo": tipo, "mensaje": mensaje}
    if detalles:
        error["detalles"] = detalles
    return OpenApiExample(f"Error {codigo}", value={"error": error}, response_only=True)


ERROR_400 = OpenApiResponse(description="Datos inválidos", examples=[ejemplo_error(
    400, "datos_invalidos", "Los datos enviados no son válidos. Revisa el detalle de cada campo.",
    {"campo": ["Mensaje de validación."]})])
ERROR_401 = OpenApiResponse(description="Falta el token o expiró", examples=[ejemplo_error(
    401, "no_autenticado", "Las credenciales de autenticación no se proveyeron.")])
ERROR_403 = OpenApiResponse(description="El perfil no tiene permiso", examples=[ejemplo_error(
    403, "sin_permiso", "Usted no tiene permiso para realizar esta acción.")])
ERROR_404 = OpenApiResponse(description="No existe", examples=[ejemplo_error(
    404, "no_encontrado", "No se encontró el recurso solicitado.")])
ERROR_409 = OpenApiResponse(description="Tiene registros relacionados", examples=[ejemplo_error(
    409, "conflicto", "No se puede eliminar: tiene 2 registro(s) relacionado(s).")])

ERRORES_LECTURA = {401: ERROR_401, 403: ERROR_403}
ERRORES_DETALLE = {401: ERROR_401, 403: ERROR_403, 404: ERROR_404}
ERRORES_ESCRITURA = {400: ERROR_400, 401: ERROR_401, 403: ERROR_403}


def por_perfil(nombre, admin, publico):
    """Documenta que la respuesta depende del perfil (Administrador o Usuario)."""
    return PolymorphicProxySerializer(
        component_name=nombre, serializers=[admin, publico], resource_type_field_name=None
    )


def respuesta_eliminado(mensaje):
    return Response({"mensaje": mensaje}, status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Autenticación JWT
# ---------------------------------------------------------------------------
@extend_schema(
    tags=["Autenticación JWT"],
    summary="Obtener token (login)",
    description="Recibe usuario y contraseña y entrega un **access token** (vida corta) y un "
                "**refresh token** (para renovarlo). Límite: 10 intentos por minuto.",
    examples=[
        OpenApiExample("Credenciales", value={"username": "administrativo1", "password": "Clave2026!"},
                       request_only=True),
        OpenApiExample("Tokens", response_only=True, value={
            "refresh": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...", "access": "eyJhbGciOiJIUzI1NiIs...",
            "perfil": "Usuario"}),
    ],
    responses={200: s.TokenConPerfilSerializer, 400: ERROR_400, 401: OpenApiResponse(
        description="Credenciales incorrectas", examples=[ejemplo_error(
            401, "no_autenticado", "No se encontró una cuenta de usuario activa para las credenciales dadas")])},
)
class ObtenerTokenView(TokenObtainPairView):
    throttle_scope = "autenticacion"


@extend_schema(tags=["Autenticación JWT"], summary="Renovar token",
               description="Recibe el **refresh token** y entrega un access nuevo y un refresh nuevo. "
                           "El refresh usado queda invalidado (rotación + lista negra).")
class RenovarTokenView(TokenRefreshView):
    throttle_scope = "autenticacion"


@extend_schema(tags=["Autenticación JWT"], summary="Validar token",
               description="Verifica si un token es válido y no ha expirado. Responde 200 si es válido "
                           "o 401 si no lo es.")
class ValidarTokenView(TokenVerifyView):
    throttle_scope = "autenticacion"


@extend_schema(tags=["Autenticación JWT"], summary="Cerrar sesión (invalidar refresh)",
               description="Agrega el **refresh token** a la lista negra para que no pueda volver a usarse.")
class CerrarSesionView(TokenBlacklistView):
    throttle_scope = "autenticacion"


@extend_schema(
    tags=["Autenticación JWT"], summary="Perfil del usuario autenticado",
    description="Endpoint protegido: indica el rol del usuario, el perfil con que opera la API "
                "y sus permisos sobre los recursos expuestos.",
    responses={200: s.PerfilSerializer, 401: ERROR_401},
)
@api_view(["GET"])
def perfil(request):
    usuario = request.user
    permisos = sorted(
        permiso for permiso in usuario.get_all_permissions()
        if permiso.split(".")[1].split("_", 1)[-1] in ("videojuego", "cliente", "venta")
    )
    return Response({
        "username": usuario.get_username(),
        "rol": obtener_rol(usuario),
        "perfil_api": perfil_api(usuario),
        "permisos": permisos,
    })


# ---------------------------------------------------------------------------
# Mantenedor 1: Videojuegos
# ---------------------------------------------------------------------------
EJEMPLO_VIDEOJUEGO = OpenApiExample("Nuevo videojuego", request_only=True, value={
    "titulo": "Celeste", "genero": 1, "desarrolladora": 1, "plataformas": [1, 2], "anio": 2018,
    "precio": 19990, "calificacion": "9.0", "clasificacion": "E10+",
    "descripcion": "Plataformas y escalada en la montaña Celeste.", "imagen": "", "stock": 15,
})
RESPUESTA_VIDEOJUEGO = por_perfil("VideojuegoSegunPerfil", s.VideojuegoAdminSerializer, s.VideojuegoPublicoSerializer)


@extend_schema_view(
    list=extend_schema(summary="Listar videojuegos",
                       description="Busca con `?search=` (título, género o desarrolladora) y ordena con "
                                   "`?ordering=` (titulo, precio, anio, stock). El Administrador además "
                                   "recibe unidades vendidas e ingresos.",
                       responses={200: RESPUESTA_VIDEOJUEGO, **ERRORES_LECTURA}),
    retrieve=extend_schema(summary="Ver un videojuego", responses={200: RESPUESTA_VIDEOJUEGO, **ERRORES_DETALLE}),
    create=extend_schema(summary="Crear videojuego", request=s.VideojuegoPublicoSerializer,
                         examples=[EJEMPLO_VIDEOJUEGO],
                         responses={201: RESPUESTA_VIDEOJUEGO, **ERRORES_ESCRITURA}),
    update=extend_schema(summary="Modificar videojuego", request=s.VideojuegoPublicoSerializer,
                         examples=[EJEMPLO_VIDEOJUEGO],
                         responses={200: RESPUESTA_VIDEOJUEGO, **ERRORES_ESCRITURA, 404: ERROR_404}),
    destroy=extend_schema(summary="Eliminar videojuego",
                          description="No se puede eliminar si tiene ventas registradas (409).",
                          responses={200: s.MensajeSerializer, **ERRORES_DETALLE, 409: ERROR_409}),
)
@extend_schema(tags=["Mantenedor 1: Videojuegos"])
class VideojuegoViewSet(SerializerPorPerfilMixin, viewsets.ModelViewSet):
    queryset = Videojuego.objects.select_related("genero", "desarrolladora").prefetch_related("plataformas")
    permission_classes = [IsAuthenticated, PermisoPorPerfil]
    serializer_administrador = s.VideojuegoAdminSerializer
    serializer_publico = s.VideojuegoPublicoSerializer
    http_method_names = METODOS
    search_fields = ["titulo", "genero__nombre", "desarrolladora__nombre"]
    ordering_fields = ["titulo", "precio", "anio", "stock", "calificacion"]
    ordering = ["titulo"]

    def destroy(self, request, *args, **kwargs):
        juego = self.get_object()
        titulo = juego.titulo
        juego.delete()  # ProtectedError -> 409 (ver api/excepciones.py)
        return respuesta_eliminado(f"Videojuego «{titulo}» eliminado correctamente.")


# ---------------------------------------------------------------------------
# Mantenedor 2: Clientes
# ---------------------------------------------------------------------------
EJEMPLO_CLIENTE = OpenApiExample("Nuevo cliente", request_only=True, value={
    "rut": "11.111.111-1", "nombre": "Benjamín Soto", "email": "bsoto@correo.cl", "telefono": "+56 9 8765 4321",
})
RESPUESTA_CLIENTE = por_perfil("ClienteSegunPerfil", s.ClienteAdminSerializer, s.ClientePublicoSerializer)


@extend_schema_view(
    list=extend_schema(summary="Listar clientes",
                       description="Busca con `?search=` (nombre). El **Perfil Usuario** no recibe correo, "
                                   "teléfono, RUT completo ni montos de compra.",
                       responses={200: RESPUESTA_CLIENTE, **ERRORES_LECTURA}),
    retrieve=extend_schema(summary="Ver un cliente", responses={200: RESPUESTA_CLIENTE, **ERRORES_DETALLE}),
    create=extend_schema(summary="Crear cliente", request=s.ClienteAdminSerializer, examples=[EJEMPLO_CLIENTE],
                         description="El RUT se valida con su dígito verificador y no puede repetirse.",
                         responses={201: RESPUESTA_CLIENTE, **ERRORES_ESCRITURA}),
    update=extend_schema(summary="Modificar cliente", request=s.ClienteAdminSerializer, examples=[EJEMPLO_CLIENTE],
                         responses={200: RESPUESTA_CLIENTE, **ERRORES_ESCRITURA, 404: ERROR_404}),
    destroy=extend_schema(summary="Eliminar cliente",
                          description="Solo Administrador. No se puede eliminar si tiene ventas (409).",
                          responses={200: s.MensajeSerializer, **ERRORES_DETALLE, 409: ERROR_409}),
)
@extend_schema(tags=["Mantenedor 2: Clientes"])
class ClienteViewSet(SerializerPorPerfilMixin, viewsets.ModelViewSet):
    queryset = Cliente.objects.all()
    permission_classes = [IsAuthenticated, PermisoPorPerfil]
    serializer_administrador = s.ClienteAdminSerializer
    serializer_publico = s.ClientePublicoSerializer
    http_method_names = METODOS
    # El Perfil Usuario solo puede buscar por nombre (no por datos sensibles)
    ordering_fields = ["nombre"]
    ordering = ["nombre"]

    @property
    def search_fields(self):
        if self.get_serializer_class() is s.ClienteAdminSerializer:
            return ["nombre", "rut", "email"]
        return ["nombre"]

    def destroy(self, request, *args, **kwargs):
        cliente = self.get_object()
        nombre = cliente.nombre
        cliente.delete()  # ProtectedError -> 409
        return respuesta_eliminado(f"Cliente «{nombre}» eliminado correctamente.")


# ---------------------------------------------------------------------------
# Transacción: Ventas de videojuegos
# ---------------------------------------------------------------------------
EJEMPLO_VENTA = OpenApiExample("Venta con dos videojuegos", request_only=True, value={
    "cliente": 1, "detalles": [{"videojuego": 1, "cantidad": 1}, {"videojuego": 3, "cantidad": 2}],
})
RESPUESTA_VENTA = por_perfil("VentaSegunPerfil", s.VentaAdminSerializer, s.VentaPublicaSerializer)
ERROR_STOCK = OpenApiResponse(description="Datos inválidos o stock insuficiente", examples=[ejemplo_error(
    400, "datos_invalidos", "Los datos enviados no son válidos. Revisa el detalle de cada campo.",
    {"detalles": ["Stock insuficiente para «Elden Ring»: quedan 2 unidades."]})])


@extend_schema_view(
    list=extend_schema(summary="Listar ventas",
                       description="Administrador y Supervisor ven todas las ventas; el Administrativo solo "
                                   "las propias. El **Perfil Usuario** no recibe montos ni datos del cliente.",
                       responses={200: RESPUESTA_VENTA, **ERRORES_LECTURA}),
    retrieve=extend_schema(summary="Ver una venta", responses={200: RESPUESTA_VENTA, **ERRORES_DETALLE}),
    create=extend_schema(summary="Registrar venta",
                         description="Valida stock y videojuegos repetidos, calcula precios y total y descuenta "
                                     "el stock en una transacción atómica. El vendedor es el usuario del token.",
                         request=s.VentaEscrituraSerializer, examples=[EJEMPLO_VENTA],
                         responses={201: RESPUESTA_VENTA, 400: ERROR_STOCK, 401: ERROR_401, 403: ERROR_403}),
    update=extend_schema(summary="Modificar venta",
                         description="Reemplaza cliente y detalles; repone el stock anterior y descuenta el "
                                     "nuevo. Solo Administrador.",
                         request=s.VentaEscrituraSerializer, examples=[EJEMPLO_VENTA],
                         responses={200: RESPUESTA_VENTA, 400: ERROR_STOCK, **ERRORES_DETALLE}),
    destroy=extend_schema(summary="Anular venta",
                          description="Elimina la venta y repone el stock. Administrador y Supervisor.",
                          responses={200: s.MensajeSerializer, **ERRORES_DETALLE}),
)
@extend_schema(tags=["Transacción: Ventas"])
class VentaViewSet(SerializerPorPerfilMixin, viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated, PermisoPorPerfil]
    serializer_administrador = s.VentaAdminSerializer
    serializer_publico = s.VentaPublicaSerializer
    http_method_names = METODOS
    search_fields = ["cliente__nombre", "vendedor__username"]
    ordering_fields = ["fecha", "id"]
    ordering = ["-fecha"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):  # generación de la documentación
            return Venta.objects.none()
        ventas = Venta.objects.select_related("cliente", "vendedor").prefetch_related(
            Prefetch("detalles", queryset=DetalleVenta.objects.select_related("videojuego"))
        )
        # Igual que en la web: sin este permiso, cada usuario ve solo sus ventas
        if not self.request.user.has_perm("ventas.ver_todas_las_ventas"):
            ventas = ventas.filter(vendedor=self.request.user)
        return ventas

    def get_serializer_class(self):
        if self.action in ("create", "update"):
            return s.VentaEscrituraSerializer
        return super().get_serializer_class()

    def _respuesta(self, venta, codigo):
        venta = self.get_queryset().get(pk=venta.pk)
        clase = super().get_serializer_class()  # serializer de lectura según el perfil
        return Response(clase(venta, context=self.get_serializer_context()).data, status=codigo)

    def create(self, request, *args, **kwargs):
        datos = s.VentaEscrituraSerializer(data=request.data)
        datos.is_valid(raise_exception=True)
        venta = crear_venta(datos.validated_data["cliente"], request.user, datos.lineas())
        return self._respuesta(venta, status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        with transaction.atomic():
            venta = self.get_object()
            datos = s.VentaEscrituraSerializer(data=request.data, context={"venta": venta})
            datos.is_valid(raise_exception=True)
            modificar_venta(venta, datos.validated_data["cliente"], datos.lineas())
        return self._respuesta(venta, status.HTTP_200_OK)

    def destroy(self, request, *args, **kwargs):
        venta = self.get_object()
        nombre = str(venta)
        anular_venta(venta)
        return respuesta_eliminado(f"{nombre} anulada. El stock de los videojuegos fue repuesto.")
