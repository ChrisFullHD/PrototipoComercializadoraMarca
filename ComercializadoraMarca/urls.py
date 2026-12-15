from django.contrib import admin 
from django.urls import path, include 
from django.conf import settings 
from django.conf.urls.static import static 
from usuarios.views import inicio_sitio

urlpatterns = [
    path('', inicio_sitio, name='inicio'),
    path('admin/', admin.site.urls),
    path('inventario/', include('inventario.urls')),
    path('facturas/', include('facturas.urls')),
    path('notificaciones/', include('notificaciones.urls')),
    path('estadisticas/', include('estadisticas_reportes.urls')),
    path('usuarios/', include('usuarios.urls')),
    path('ventas/', include('ventas.urls')),
    path('devoluciones_bajas/', include('devoluciones_bajas.urls')),
    path('proveedores/', include('proveedores.urls')),
    path('respaldos/', include('respaldos.urls')),
]

handler400 = 'manejo_errores.error_views.bad_request'
handler403 = 'manejo_errores.error_views.permission_denied'
handler404 = 'manejo_errores.error_views.page_not_found'
handler500 = 'manejo_errores.error_views.server_error'

if settings.DEBUG: urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT) 