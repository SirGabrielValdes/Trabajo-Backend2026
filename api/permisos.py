"""Control de acceso de la API según el perfil del usuario.

- Autenticación: JWT (configurado en settings.REST_FRAMEWORK).
- Autorización: los mismos permisos de Django que usa la web (grupos creados con
  `python manage.py crear_roles`). Cada método HTTP exige un permiso:
      GET          -> view_<modelo>
      POST         -> add_<modelo>
      PUT / PATCH  -> change_<modelo>
      DELETE       -> delete_<modelo>
- Datos sensibles: solo el perfil Administrador recibe todos los campos;
  el resto (Perfil Usuario) recibe los serializers públicos.
"""

from rest_framework.permissions import DjangoModelPermissions

from cuentas.roles import ADMINISTRADOR, obtener_rol


def es_administrador(usuario):
    """True si el usuario tiene el perfil Administrador (o es superusuario)."""
    return obtener_rol(usuario) == ADMINISTRADOR


def perfil_api(usuario):
    """Nombre del perfil que aplica la API: "Administrador" o "Usuario"."""
    return "Administrador" if es_administrador(usuario) else "Usuario"


class PermisoPorPerfil(DjangoModelPermissions):
    """Igual que DjangoModelPermissions, pero también exige el permiso
    view_<modelo> para consultar (GET), que DRF no exige por defecto."""

    perms_map = {
        **DjangoModelPermissions.perms_map,
        "GET": ["%(app_label)s.view_%(model_name)s"],
        "HEAD": ["%(app_label)s.view_%(model_name)s"],
    }


class SerializerPorPerfilMixin:
    """Elige el serializer según el perfil: completo para el Administrador y
    público (sin datos sensibles) para el resto."""

    serializer_administrador = None
    serializer_publico = None

    def get_serializer_class(self):
        if es_administrador(self.request.user):
            return self.serializer_administrador
        return self.serializer_publico
