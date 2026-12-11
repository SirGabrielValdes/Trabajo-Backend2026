from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.routers import DefaultRouter

from . import views

app_name = "api"

# El router crea las rutas REST de cada recurso:
#   /api/<recurso>/        GET (listar)  POST (crear)
#   /api/<recurso>/<id>/   GET (ver)     PUT (modificar)  DELETE (eliminar)
router = DefaultRouter()
router.include_root_view = False
router.register("videojuegos", views.VideojuegoViewSet, basename="videojuego")
router.register("clientes", views.ClienteViewSet, basename="cliente")
router.register("ventas", views.VentaViewSet, basename="venta")

urlpatterns = [
    # Autenticación JWT
    path("token/", views.ObtenerTokenView.as_view(), name="token_obtener"),
    path("token/refresh/", views.RenovarTokenView.as_view(), name="token_renovar"),
    path("token/verify/", views.ValidarTokenView.as_view(), name="token_validar"),
    path("token/logout/", views.CerrarSesionView.as_view(), name="token_logout"),
    path("perfil/", views.perfil, name="perfil"),
    # Documentación Swagger / OpenAPI
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="api:schema"), name="docs"),
    # Recursos
    path("", include(router.urls)),
]
