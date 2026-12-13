from types import SimpleNamespace

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Sum
from django.http import HttpResponse, HttpResponseBadRequest, HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from import_export.formats.base_formats import CSV, XLSX

from usuarios.models import Perfil
from ventas.models import Detalle_Venta, Venta
from .queries import (
    etiqueta_periodo,
    productos_con_stock,
    productos_vendidos,
    resumen_stock,
    ventas_por_periodo,
)
from .resources import (
    DetalleVentaReportResource,
    PanelResumenResource,
    ProductosMasVendidosResource,
    StockProductoResource,
    StockResumenResource,
    TotalVentasResource,
    VentaReportResource,
)
from .views import _calcular_margen_ventas


REPORTES = {
    'panel': 'Resumen del panel',
    'ventas': 'Ventas',
    'detalle_ventas': 'Detalle de ventas',
    'total_ventas': 'Total de ventas',
    'productos_mas_vendidos': 'Productos más vendidos',
    'stock': 'Stock de productos',
    'resumen_stock': 'Resumen de stock',
}
FORMATOS = {
    'csv': CSV,
    'xlsx': XLSX,
}


def _administrador(request):
    perfil = get_object_or_404(Perfil, user=request.user)
    if perfil.rol.nombre != 'Administrador':
        messages.error(request, 'No tienes permisos para acceder a esta página.')
        return False
    return True


def _resumen_ventas(queryset, periodo):
    total = queryset.aggregate(total=Sum('total_venta'))['total'] or 0
    margen, ganancia, detalles_sin_costo = _calcular_margen_ventas(queryset, total)
    return SimpleNamespace(
        periodo=periodo,
        total_ventas=total,
        cantidad_ventas=queryset.count(),
        ganancia_estimada=ganancia,
        margen_ganancia=margen,
        margen_disponible=margen is not None,
        detalles_sin_costo=detalles_sin_costo,
    )


def _panel_export():
    hoy = timezone.localdate()
    ventas_hoy = Venta.objects.filter(fecha_hora__date=hoy)
    resumen = _resumen_ventas(ventas_hoy, hoy.strftime('%d/%m/%Y'))
    return PanelResumenResource(), [
        SimpleNamespace(
            fecha=resumen.periodo,
            recaudado=resumen.total_ventas,
            transacciones=resumen.cantidad_ventas,
            ganancia_estimada=resumen.ganancia_estimada,
            margen_ganancia=resumen.margen_ganancia,
            margen_disponible=resumen.margen_disponible,
            detalles_sin_costo=resumen.detalles_sin_costo,
        )
    ]


def _ventas_export(request):
    ventas, _, _ = ventas_por_periodo(request.GET, default_today=True)
    return VentaReportResource(), ventas


def _detalle_ventas_export(request):
    ventas, _, _ = ventas_por_periodo(request.GET, default_today=True)
    detalles = (
        Detalle_Venta.objects
        .filter(venta__in=ventas)
        .select_related('venta__usuario', 'producto__categoria')
        .order_by('venta__fecha_hora', 'venta_id', 'id')
    )
    return DetalleVentaReportResource(), detalles


def _total_ventas_export(request):
    ventas, periodo, filtro_activo = ventas_por_periodo(
        request.GET,
        default_today=True,
    )
    etiqueta = etiqueta_periodo(periodo, filtro_activo)
    return TotalVentasResource(), [_resumen_ventas(ventas, etiqueta)]


def _productos_mas_vendidos_export(request):
    ventas, _, _ = ventas_por_periodo(request.GET, default_today=False)
    filas = [
        SimpleNamespace(
            codigo_barras=fila['producto__codigo_barras'],
            producto=fila['producto__nombre'],
            categoria=fila['producto__categoria__nombre'],
            unidades_vendidas=fila['unidades_vendidas'] or 0,
            kilos_vendidos=fila['kilos_vendidos'] or 0,
            total_vendido=fila['total_vendido'] or 0,
        )
        for fila in productos_vendidos(ventas)
    ]
    return ProductosMasVendidosResource(), filas


def _stock_export():
    return StockProductoResource(), productos_con_stock()


def _resumen_stock_export():
    resumen = resumen_stock(productos_con_stock())
    return StockResumenResource(), [SimpleNamespace(**resumen)]


EXPORTADORES = {
    'panel': lambda request: _panel_export(),
    'ventas': _ventas_export,
    'detalle_ventas': _detalle_ventas_export,
    'total_ventas': _total_ventas_export,
    'productos_mas_vendidos': _productos_mas_vendidos_export,
    'stock': lambda request: _stock_export(),
    'resumen_stock': lambda request: _resumen_stock_export(),
}


@login_required
def reportes(request):
    if not _administrador(request):
        return redirect('inicio')

    ventas, periodo, filtro_activo = ventas_por_periodo(
        request.GET,
        default_today=True,
    )
    resumen = _resumen_ventas(
        ventas,
        etiqueta_periodo(periodo, filtro_activo),
    )
    return render(
        request,
        'estadisticas_reportes/reportes/reportes.html',
        {
            'reportes': REPORTES,
            'fecha': request.GET.get('fecha', ''),
            'mes': request.GET.get('mes', ''),
            'anio': request.GET.get('anio', ''),
            'periodo_activo': resumen.periodo,
            'total_ventas': resumen.total_ventas,
            'cantidad_ventas': resumen.cantidad_ventas,
            'margen_ganancia': resumen.margen_ganancia,
            'ganancia_estimada': resumen.ganancia_estimada,
            'margen_disponible': resumen.margen_disponible,
            'detalles_sin_costo': resumen.detalles_sin_costo,
        },
    )


@login_required
def exportar_reporte(request):
    if not _administrador(request):
        return redirect('inicio')
    if request.method != 'GET':
        return HttpResponseNotAllowed(['GET'])

    reporte = request.GET.get('reporte', '')
    formato_nombre = request.GET.get('formato', '')
    if reporte not in EXPORTADORES or formato_nombre not in FORMATOS:
        return HttpResponseBadRequest('Selecciona un reporte y formato válidos.')

    resource, queryset = EXPORTADORES[reporte](request)
    dataset = resource.export(queryset=queryset)
    formato = FORMATOS[formato_nombre]()
    contenido = formato.export_data(dataset)
    fecha = timezone.localdate().strftime('%Y%m%d')
    response = HttpResponse(contenido, content_type=formato.get_content_type())
    response['Content-Disposition'] = (
        f'attachment; filename="reporte-{reporte}-{fecha}.{formato.get_extension()}"'
    )
    return response
