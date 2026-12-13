from django.urls import path

from . import views


urlpatterns = [
    # Notificaciones: rutas del centro, lectura, detalle y descarte.
    path("", views.centro_notificaciones, name="centro_notificaciones"),
    path(
        "marcar-leidas/",
        views.marcar_notificaciones_leidas,
        name="marcar_notificaciones_leidas",
    ),
    path(
        "<int:pk>/",
        views.detalle_notificacion,
        name="detalle_notificacion",
    ),
    path(
        "<int:pk>/descartar/",
        views.descartar_notificacion,
        name="descartar_notificacion",
    ),
]
