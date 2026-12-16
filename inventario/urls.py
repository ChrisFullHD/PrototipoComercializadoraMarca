from django.urls import path

from . import views

urlpatterns = [
    path("", views.lista_productos, name="lista_productos"),
    path(
        "movimientos/",
        views.lista_movimientos_inventario,
        name="lista_movimientos_inventario",
    ),
    path(
        "movimientos/<int:pk>/",
        views.detalle_movimiento_inventario,
        name="detalle_movimiento_inventario",
    ),
    path("producto/buscar-codigo/", views.buscar_producto_codigo, name="buscar_producto_codigo"),
    path("producto/nuevo/", views.crear_producto, name="producto_crear"),
    path("producto/<int:pk>/editar/", views.editar_producto, name="producto_editar"),
    path(
        "producto/<int:pk>/estado/",
        views.cambiar_estado_producto,
        name="producto_cambiar_estado",
    ),
    path("categorias/", views.lista_categorias, name="lista_categorias"),
    path("categorias/nueva/", views.crear_categoria, name="categoria_crear"),
    path(
        "categorias/<int:pk>/editar/",
        views.editar_categoria,
        name="categoria_editar",
    ),
    path(
        "categorias/<int:pk>/eliminar/",
        views.eliminar_categoria,
        name="categoria_eliminar",
    ),
    path("lotes/", views.lista_lotes, name="lista_lotes"),
    path("lotes/nuevo/", views.crear_lote, name="lote_crear"),
    path("lotes/<int:pk>/editar/", views.editar_lote, name="lote_editar"),
]
