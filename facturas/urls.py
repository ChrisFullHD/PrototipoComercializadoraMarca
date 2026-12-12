from django.urls import path

from . import views

urlpatterns = [
    path("", views.lista_facturas, name="lista_facturas"),
    path("crear/", views.crear_factura, name="crear_factura"),
    path("<int:pk>/editar/", views.editar_factura, name="editar_factura"),
    path("<int:pk>/eliminar/", views.eliminar_factura, name="eliminar_factura"),
    path("<int:pk>/", views.detalle_factura, name="detalle_factura"),
]