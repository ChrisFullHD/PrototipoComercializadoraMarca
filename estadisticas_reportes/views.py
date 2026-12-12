from django.db.models import Sum
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.utils import timezone
from decimal import Decimal

from ventas.models import Venta, Detalle_Venta
from usuarios.models import Perfil
from .queries import productos_con_stock, resumen_stock, ventas_por_periodo


def _calcular_margen_ventas(ventas, total_recaudado):
    costo_productos = Decimal('0')
    detalles_sin_costo = 0
    detalles = Detalle_Venta.objects.filter(
        venta__in=ventas
    ).select_related('producto')

    for detalle in detalles:
        costo_compra = Decimal(detalle.producto.precio_compra_unidad)

        if detalle.tipo_item == 'UNI':
            costo_productos += costo_compra * detalle.cantidad_unidades
        elif detalle.tipo_item == 'PES':
            peso_producto = detalle.producto.peso_kg
            if peso_producto and peso_producto > 0:
                costo_por_kg = costo_compra / peso_producto
                costo_productos += costo_por_kg * detalle.cantidad_kg
            else:
                detalles_sin_costo += 1

    if detalles_sin_costo:
        return None, None, detalles_sin_costo

    if total_recaudado:
        ganancia_estimada = Decimal(total_recaudado) - costo_productos
        margen_ganancia = ganancia_estimada / Decimal(total_recaudado) * 100
    else:
        ganancia_estimada = Decimal('0')
        margen_ganancia = Decimal('0')

    return margen_ganancia, ganancia_estimada, detalles_sin_costo


@login_required
def panel_estadisticas(request):
    perfil = get_object_or_404(Perfil, user=request.user)
    if perfil.rol.nombre != 'Administrador':
        messages.error(request, 'No tienes permisos para acceder a esta página.')
        return redirect('')

    hoy = timezone.localdate()

    ventas_hoy = Venta.objects.filter(fecha_hora__date=hoy)
    total_recaudado = ventas_hoy.aggregate(total=Sum('total_venta'))['total'] or 0
    cantidad_ventas = ventas_hoy.count()
    margen_ganancia, ganancia_estimada, detalles_sin_costo = (
        _calcular_margen_ventas(ventas_hoy, total_recaudado)
    )

    productos_rotacion = (
        Detalle_Venta.objects
        .values('producto__nombre')
        .annotate(unidades_vendidas=Sum('cantidad_unidades'))
        .filter(unidades_vendidas__gt=0)
        .order_by('-unidades_vendidas', 'producto__nombre')[:10]
    )

    context = {
        'total_ventas': total_recaudado,
        'cantidad_ventas': cantidad_ventas,
        'margen_disponible': margen_ganancia is not None,
        'margen_ganancia': margen_ganancia,
        'ganancia_estimada': ganancia_estimada,
        'detalles_sin_costo': detalles_sin_costo,
        'productos_labels': [item['producto__nombre'] for item in productos_rotacion],
        'productos_valores': [item['unidades_vendidas'] for item in productos_rotacion],
    }
    return render(
        request,
        'estadisticas_reportes/estadisticas/estadisticas_panel.html',
        context,
    )


@login_required
def ventas_totales(request):
    perfil = get_object_or_404(Perfil, user=request.user)
    if perfil.rol.nombre != 'Administrador':
        messages.error(request, 'No tienes permisos para acceder a esta página.')
        return redirect('')

    ventas, periodo, filtro_activo = ventas_por_periodo(request.GET)

    total_ventas = ventas.aggregate(total=Sum('total_venta'))['total'] or 0
    margen_ganancia, ganancia_estimada, detalles_sin_costo = (
        _calcular_margen_ventas(ventas, total_ventas)
    )

    return render(
        request,
        'estadisticas_reportes/ventas_totales/ventas_totales.html',
        {
            'ventas': ventas,
            'total_ventas': total_ventas,
            'cantidad_ventas': ventas.count(),
            'margen_disponible': margen_ganancia is not None,
            'margen_ganancia': margen_ganancia,
            'ganancia_estimada': ganancia_estimada,
            'detalles_sin_costo': detalles_sin_costo,
            'periodo': periodo,
            'filtro_activo': filtro_activo,
        },
    )


@login_required
def productos_mayor_rotacion(request):
    perfil = get_object_or_404(Perfil, user=request.user)
    if perfil.rol.nombre != 'Administrador':
        messages.error(request, 'No tienes permisos para acceder a esta página.')
        return redirect('')

    productos = (
        Detalle_Venta.objects
        .values(
            'producto__id',
            'producto__codigo_barras',
            'producto__nombre',
            'producto__categoria__nombre',
        )
        .annotate(unidades_vendidas=Sum('cantidad_unidades'))
        .filter(unidades_vendidas__gt=0)
        .order_by('-unidades_vendidas', 'producto__nombre')
    )

    return render(
        request,
        'estadisticas_reportes/productos_mayor_rotacion/productos_mayor_rotacion.html',
        {'productos': productos},
    )


@login_required
def stock_productos(request):
    perfil = get_object_or_404(Perfil, user=request.user)
    if perfil.rol.nombre != 'Administrador':
        messages.error(request, 'No tienes permisos para acceder a esta página.')
        return redirect('')

    productos = productos_con_stock()
    resumen = resumen_stock(productos)

    return render(
        request,
        'estadisticas_reportes/stock_productos/stock_productos.html',
        {
            'productos': productos,
            'total_unidades': resumen['unidades_disponibles'],
            'total_kg': resumen['kilos_disponibles'],
            'total_productos': resumen['productos_registrados'],
            'productos_bajo_stock': resumen['productos_bajo_stock'],
        },
    )
