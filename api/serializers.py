"""Serializers de la API: convierten los modelos a JSON y validan los datos de entrada.

Protección de datos sensibles: cada recurso tiene dos serializers.
  - *AdminSerializer:   todos los campos (perfil Administrador).
  - *PublicoSerializer: solo campos públicos y operacionales (Perfil Usuario).
    Nunca incluye correos, teléfonos, RUT completos ni datos financieros.
Ningún serializer expone contraseñas ni datos de autenticación de los usuarios.
"""

import re
from datetime import date

from django import forms
from django.contrib.staticfiles import finders
from django.db.models import Sum
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from ventas.forms import normalizar_rut
from ventas.models import Cliente, DetalleVenta, Venta
from videojuegos.models import Videojuego

from .permisos import perfil_api


def formato_clp(monto):
    return "$" + f"{monto or 0:,}".replace(",", ".")


def enmascarar_rut(rut):
    """12.345.678-5 -> **.***.678-5 (solo deja visibles los últimos 3 dígitos)."""
    cuerpo, _, digito = rut.partition("-")
    visibles = cuerpo.replace(".", "")[-3:]
    return f"**.***.{visibles}-{digito}"


# ---------------------------------------------------------------------------
# Autenticación JWT
# ---------------------------------------------------------------------------
class TokenConPerfilSerializer(TokenObtainPairSerializer):
    """Entrega access y refresh token, e indica el perfil con que opera la API."""

    # Mismo mensaje si el usuario no existe o la clave es incorrecta (no revela cuentas)
    default_error_messages = {
        "no_active_account": "Usuario o contraseña incorrectos, o la cuenta está desactivada.",
    }

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        # Datos no sensibles dentro del token (nunca contraseñas ni correos)
        token["username"] = user.get_username()
        token["perfil"] = perfil_api(user)
        return token

    def validate(self, attrs):
        datos = super().validate(attrs)
        datos["perfil"] = perfil_api(self.user)
        return datos


class PerfilSerializer(serializers.Serializer):
    username = serializers.CharField()
    rol = serializers.CharField(allow_null=True)
    perfil_api = serializers.CharField()
    permisos = serializers.ListField(child=serializers.CharField())


# ---------------------------------------------------------------------------
# Mantenedor 1: Videojuegos
# ---------------------------------------------------------------------------
class VideojuegoPublicoSerializer(serializers.ModelSerializer):
    """Campos públicos del catálogo (precio de venta y stock son operacionales)."""

    genero_nombre = serializers.CharField(source="genero.nombre", read_only=True)
    desarrolladora_nombre = serializers.CharField(source="desarrolladora.nombre", read_only=True)
    plataformas_nombres = serializers.SlugRelatedField(
        source="plataformas", many=True, read_only=True, slug_field="nombre"
    )

    class Meta:
        model = Videojuego
        fields = [
            "id", "titulo", "genero", "genero_nombre", "desarrolladora", "desarrolladora_nombre",
            "plataformas", "plataformas_nombres", "anio", "precio", "calificacion",
            "clasificacion", "descripcion", "imagen", "stock",
        ]
        extra_kwargs = {
            "plataformas": {"write_only": True},
            "genero": {"write_only": True},
            "desarrolladora": {"write_only": True},
            "precio": {"max_value": 10_000_000},
            "stock": {"max_value": 100_000},
        }

    def validate_titulo(self, valor):
        valor = valor.strip()
        repetidos = Videojuego.objects.filter(titulo__iexact=valor)
        if self.instance:
            repetidos = repetidos.exclude(pk=self.instance.pk)
        if repetidos.exists():
            raise serializers.ValidationError("Ya existe un videojuego con ese título.")
        return valor

    def validate_anio(self, valor):
        if not 1950 <= valor <= date.today().year + 1:
            raise serializers.ValidationError(f"El año debe estar entre 1950 y {date.today().year + 1}.")
        return valor

    def validate_calificacion(self, valor):
        if not 0 <= valor <= 10:
            raise serializers.ValidationError("La calificación debe estar entre 0 y 10.")
        return valor

    def validate_imagen(self, valor):
        valor = (valor or "").strip()
        if valor and not finders.find(valor):
            raise serializers.ValidationError("No existe esa imagen en los archivos estáticos.")
        return valor

    def validate_plataformas(self, valor):
        if not valor:
            raise serializers.ValidationError("Debe indicar al menos una plataforma.")
        return valor


class VideojuegoAdminSerializer(VideojuegoPublicoSerializer):
    """Agrega datos financieros de ventas, visibles solo para el Administrador."""

    unidades_vendidas = serializers.SerializerMethodField()
    ingresos_totales = serializers.SerializerMethodField()

    class Meta(VideojuegoPublicoSerializer.Meta):
        fields = VideojuegoPublicoSerializer.Meta.fields + ["unidades_vendidas", "ingresos_totales"]

    def _resumen(self, juego):
        return juego.detalles_venta.aggregate(unidades=Sum("cantidad"), ingresos=Sum("subtotal"))

    def get_unidades_vendidas(self, juego) -> int:
        return self._resumen(juego)["unidades"] or 0

    def get_ingresos_totales(self, juego) -> int:
        return self._resumen(juego)["ingresos"] or 0


# ---------------------------------------------------------------------------
# Mantenedor 2: Clientes
# ---------------------------------------------------------------------------
class ClienteAdminSerializer(serializers.ModelSerializer):
    """Todos los datos del cliente, incluidos los sensibles y financieros."""

    total_compras = serializers.SerializerMethodField()
    monto_total_compras = serializers.SerializerMethodField()

    class Meta:
        model = Cliente
        fields = ["id", "rut", "nombre", "email", "telefono", "total_compras", "monto_total_compras"]

    def validate_rut(self, valor):
        try:
            rut = normalizar_rut(valor)
        except forms.ValidationError as error:
            raise serializers.ValidationError(error.messages)
        repetidos = Cliente.objects.filter(rut=rut)
        if self.instance:
            repetidos = repetidos.exclude(pk=self.instance.pk)
        if repetidos.exists():
            raise serializers.ValidationError("Ya existe un cliente con ese RUT.")
        return rut

    def validate_nombre(self, valor):
        valor = valor.strip()
        if len(valor) < 3:
            raise serializers.ValidationError("El nombre debe tener al menos 3 caracteres.")
        return valor

    def validate_telefono(self, valor):
        valor = (valor or "").strip()
        if valor and not re.fullmatch(r"\+?[\d ]{8,15}", valor):
            raise serializers.ValidationError("Teléfono inválido. Ej: +56 9 1234 5678")
        return valor

    def get_total_compras(self, cliente) -> int:
        return cliente.ventas.count()

    def get_monto_total_compras(self, cliente) -> int:
        return cliente.ventas.aggregate(monto=Sum("total"))["monto"] or 0


class ClientePublicoSerializer(ClienteAdminSerializer):
    """Perfil Usuario: puede registrar y modificar clientes, pero en las respuestas
    no recibe el RUT completo, el correo, el teléfono ni datos financieros."""

    rut_enmascarado = serializers.SerializerMethodField()

    class Meta(ClienteAdminSerializer.Meta):
        fields = ["id", "rut", "rut_enmascarado", "nombre", "email", "telefono"]
        extra_kwargs = {
            "rut": {"write_only": True},
            "email": {"write_only": True},
            "telefono": {"write_only": True},
        }

    def get_rut_enmascarado(self, cliente) -> str:
        return enmascarar_rut(cliente.rut)


# ---------------------------------------------------------------------------
# Transacción: Ventas
# ---------------------------------------------------------------------------
class LineaVentaEntradaSerializer(serializers.Serializer):
    videojuego = serializers.PrimaryKeyRelatedField(queryset=Videojuego.objects.all())
    cantidad = serializers.IntegerField(min_value=1, max_value=1000)


class VentaEscrituraSerializer(serializers.Serializer):
    """Datos para registrar (POST) o modificar (PUT) una venta.
    El vendedor no se recibe: siempre es el usuario autenticado."""

    cliente = serializers.PrimaryKeyRelatedField(queryset=Cliente.objects.all())
    detalles = LineaVentaEntradaSerializer(many=True, allow_empty=False, max_length=20)

    def validate_detalles(self, detalles):
        vistos = set()
        venta = self.context.get("venta")  # existe al modificar
        for linea in detalles:
            juego, cantidad = linea["videojuego"], linea["cantidad"]
            if juego.pk in vistos:
                raise serializers.ValidationError(
                    f"«{juego.titulo}» está repetido: usa una sola línea y ajusta la cantidad."
                )
            vistos.add(juego.pk)
            disponible = juego.stock
            if venta:  # al modificar, las unidades de esta misma venta vuelven a estar disponibles
                anterior = venta.detalles.filter(videojuego=juego).first()
                disponible += anterior.cantidad if anterior else 0
            if cantidad > disponible:
                raise serializers.ValidationError(
                    f"Stock insuficiente para «{juego.titulo}»: quedan {disponible} unidades."
                )
        return detalles

    def lineas(self):
        return [(linea["videojuego"], linea["cantidad"]) for linea in self.validated_data["detalles"]]


class DetalleAdminSerializer(serializers.ModelSerializer):
    videojuego_titulo = serializers.CharField(source="videojuego.titulo", read_only=True)

    class Meta:
        model = DetalleVenta
        fields = ["videojuego", "videojuego_titulo", "cantidad", "precio_unitario", "subtotal"]


class DetallePublicoSerializer(serializers.ModelSerializer):
    videojuego_titulo = serializers.CharField(source="videojuego.titulo", read_only=True)

    class Meta:
        model = DetalleVenta
        fields = ["videojuego", "videojuego_titulo", "cantidad"]


class ClienteResumenAdminSerializer(serializers.ModelSerializer):
    class Meta:
        model = Cliente
        fields = ["id", "rut", "nombre", "email", "telefono"]


class ClienteResumenPublicoSerializer(serializers.ModelSerializer):
    rut_enmascarado = serializers.SerializerMethodField()

    class Meta:
        model = Cliente
        fields = ["id", "nombre", "rut_enmascarado"]

    def get_rut_enmascarado(self, cliente) -> str:
        return enmascarar_rut(cliente.rut)


class VentaAdminSerializer(serializers.ModelSerializer):
    """Venta completa: datos del cliente, vendedor, precios, subtotales y total."""

    cliente = ClienteResumenAdminSerializer(read_only=True)
    vendedor = serializers.CharField(source="vendedor.get_username", read_only=True)
    vendedor_email = serializers.EmailField(source="vendedor.email", read_only=True)
    detalles = DetalleAdminSerializer(many=True, read_only=True)
    total_texto = serializers.SerializerMethodField()

    class Meta:
        model = Venta
        fields = ["id", "fecha", "cliente", "vendedor", "vendedor_email", "detalles", "total", "total_texto"]

    def get_total_texto(self, venta) -> str:
        return formato_clp(venta.total)


class VentaPublicaSerializer(serializers.ModelSerializer):
    """Información operacional: qué se vendió, a quién y quién lo vendió, sin montos."""

    cliente = ClienteResumenPublicoSerializer(read_only=True)
    vendedor = serializers.CharField(source="vendedor.get_username", read_only=True)
    detalles = DetallePublicoSerializer(many=True, read_only=True)
    unidades = serializers.SerializerMethodField()

    class Meta:
        model = Venta
        fields = ["id", "fecha", "cliente", "vendedor", "detalles", "unidades"]

    def get_unidades(self, venta) -> int:
        return sum(detalle.cantidad for detalle in venta.detalles.all())


class MensajeSerializer(serializers.Serializer):
    mensaje = serializers.CharField()
