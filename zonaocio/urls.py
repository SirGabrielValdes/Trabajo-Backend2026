"""Rutas principales del proyecto ZonaOcio.

Este archivo es el punto de entrada: vincula las rutas definidas en el
urls.py de cada aplicación. Desde la Evaluación N°3 no se usa Django Admin.
Desde la Evaluación N°4 también se expone la API RESTful bajo /api/.
"""

from django.urls import include, path

# Errores 404 y 500: en rutas /api/ responden en JSON
handler404 = "api.excepciones.error_404"
handler500 = "api.excepciones.error_500"

urlpatterns = [
    path("", include("videojuegos.urls")),
    path("peliculas/", include("peliculas.urls")),
    path("cuentas/", include("cuentas.urls")),
    path("ventas/", include("ventas.urls")),
    # API RESTful (Evaluación N°4)
    path("api/", include("api.urls")),
]
