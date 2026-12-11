"""Lógica de la transacción de venta.

La usan tanto la interfaz web (formularios) como la API REST, así ambas
aplican exactamente las mismas reglas.

Todo ocurre dentro de una transacción de base de datos (transaction.atomic):
si algo falla, por ejemplo falta stock, no se guarda nada.
"""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F

from videojuegos.models import Videojuego

from .models import DetalleVenta, Venta


def _guardar_detalles(venta, lineas):
    """Crea los detalles, descuenta el stock y calcula el total de la venta.

    lineas: lista de tuplas (videojuego, cantidad).
    """
    total = 0
    for videojuego, cantidad in lineas:
        # select_for_update bloquea el videojuego mientras se descuenta su stock
        juego = Videojuego.objects.select_for_update().get(pk=videojuego.pk)
        if cantidad > juego.stock:
            raise ValidationError(f"Stock insuficiente para «{juego.titulo}»: quedan {juego.stock}.")

        subtotal = juego.precio * cantidad
        DetalleVenta.objects.create(
            venta=venta, videojuego=juego, cantidad=cantidad,
            precio_unitario=juego.precio, subtotal=subtotal,
        )
        Videojuego.objects.filter(pk=juego.pk).update(stock=F("stock") - cantidad)
        total += subtotal

    venta.total = total
    venta.save(update_fields=["total"])


def _reponer_stock(venta):
    """Devuelve al stock las unidades vendidas en la venta."""
    for detalle in venta.detalles.all():
        Videojuego.objects.filter(pk=detalle.videojuego_id).update(stock=F("stock") + detalle.cantidad)


@transaction.atomic
def crear_venta(cliente, vendedor, lineas):
    """Registra una venta nueva con sus detalles."""
    venta = Venta.objects.create(cliente=cliente, vendedor=vendedor)
    _guardar_detalles(venta, lineas)
    return venta


@transaction.atomic
def registrar_venta(venta_form, detalle_formset, vendedor):
    """Versión para la interfaz web: toma los datos de los formularios."""
    lineas = [
        (formulario.cleaned_data["videojuego"], formulario.cleaned_data["cantidad"])
        for formulario in detalle_formset.forms
        if formulario.cleaned_data  # se ignoran las líneas vacías
    ]
    return crear_venta(venta_form.cleaned_data["cliente"], vendedor, lineas)


@transaction.atomic
def modificar_venta(venta, cliente, lineas):
    """Reemplaza el cliente y los detalles de una venta, ajustando el stock."""
    _reponer_stock(venta)
    venta.detalles.all().delete()
    venta.cliente = cliente
    venta.save(update_fields=["cliente"])
    _guardar_detalles(venta, lineas)
    return venta


@transaction.atomic
def anular_venta(venta):
    """Elimina la venta y devuelve al stock las unidades vendidas."""
    _reponer_stock(venta)
    venta.delete()
