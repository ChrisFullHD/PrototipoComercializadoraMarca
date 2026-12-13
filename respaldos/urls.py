from django.urls import path

from . import views


urlpatterns = [
    path('', views.lista_respaldos, name='lista_respaldos'),
    path('crear/', views.crear_respaldo, name='crear_respaldo'),
    path(
        'descargar/<str:filename>/',
        views.descargar_respaldo,
        name='descargar_respaldo',
    ),
    path('restaurar/', views.restaurar_respaldo, name='restaurar_respaldo'),
]
