from django.db.models import Sum
from django.shortcuts import render
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.utils import timezone
from decimal import Decimal, ROUND_HALF_UP

from inventario.models import Producto
from devoluciones_bajas.models import Devolucion
from ventas.models import Venta, Detalle_Venta
from usuarios.decorators import administrador_requerido
from .queries import (
    productos_con_stock,
    productos_vendidos,
    resumen_stock,
    ventas_por_periodo,
)


def _calcular_margen_ventas(ventas):
    costo_productos = Decimal('0')
    ingresos_netos = Decimal('0')
    detalles = list(
        Detalle_Venta.objects
        .filter(venta__in=ventas)
        .select_related('producto')
    )

    for detalle in detalles:
        if detalle.tipo_item == 'UNI':
            cantidad = Decimal(detalle.cantidad_unidades)
        elif detalle.tipo_item == 'PES':
            cantidad = detalle.cantidad_kg
        else:
            raise ValueError(f'Tipo de ítem de venta no reconocido: {detalle.tipo_item}')

        precio_neto = Decimal(detalle.precio_unitario)
        if detalle.producto.tipo_impuesto == Producto.TipoImpuesto.IVA_19:
            precio_neto = (precio_neto / Decimal('1.19')).quantize(
                Decimal('0.01'),
                rounding=ROUND_HALF_UP,
            )

        ingresos_netos += precio_neto * cantidad
        costo_productos += detalle.producto.precio_compra_neto * cantidad

    devoluciones_aceptadas = (
        Devolucion.objects.filter(
            venta__in=ventas,
            estado=Devolucion.EstadoDevolucion.ACEPTADA,
            detalle_venta__isnull=False,
        )
        .select_related('detalle_venta__producto')
    )
    for devolucion in devoluciones_aceptadas:
        detalle = devolucion.detalle_venta
        precio_neto = Decimal(detalle.precio_unitario)
        if detalle.producto.tipo_impuesto == Producto.TipoImpuesto.IVA_19:
            precio_neto = (precio_neto / Decimal('1.19')).quantize(
                Decimal('0.01'),
                rounding=ROUND_HALF_UP,
            )

        ingresos_netos -= precio_neto * devolucion.cantidad
        costo_productos -= (
            detalle.producto.precio_compra_neto
            * devolucion.cantidad_restituida
        )

    if not detalles and ventas.exists():
        return None, None

    ganancia_estimada = ingresos_netos - costo_productos
    if ingresos_netos:
        margen_ganancia = ganancia_estimada / ingresos_netos * 100
    else:
        margen_ganancia = Decimal('0')

    return margen_ganancia, ganancia_estimada


@login_required
@administrador_requerido(redirect_to='inicio')
def panel_estadisticas(request):
    hoy = timezone.localdate()

    ventas_hoy = Venta.objects.filter(
        fecha_hora__date=hoy,
        estado_registro='ACT',
    )
    total_recaudado = ventas_hoy.aggregate(total=Sum('total_venta'))['total'] or 0
    cantidad_ventas = ventas_hoy.count()
    margen_ganancia, ganancia_estimada = _calcular_margen_ventas(ventas_hoy)

    ventas_activas = Venta.objects.filter(estado_registro='ACT')
    productos_por_unidad = list(
        productos_vendidos(ventas_activas)
        .order_by('-unidades_vendidas', 'producto__nombre')[:5]
    )
    productos_por_peso = list(
        productos_vendidos(ventas_activas)
        .order_by('-kilos_vendidos', 'producto__nombre')[:5]
    )
    productos_rotacion_por_id = {
        producto['producto__id']: producto
        for producto in productos_por_unidad + productos_por_peso
    }
    productos_rotacion = sorted(
        productos_rotacion_por_id.values(),
        key=lambda producto: producto['producto__nombre'],
    )

    context = {
        'total_ventas': total_recaudado,
        'cantidad_ventas': cantidad_ventas,
        'margen_disponible': margen_ganancia is not None,
        'margen_ganancia': margen_ganancia,
        'ganancia_estimada': ganancia_estimada,
        'productos_labels': [item['producto__nombre'] for item in productos_rotacion],
        'productos_unidades': [
            item['unidades_vendidas'] or 0 for item in productos_rotacion
        ],
        'productos_kilos': [
            item['kilos_vendidos'] or 0 for item in productos_rotacion
        ],
    }
    return render(
        request,
        'estadisticas_reportes/estadisticas/estadisticas_panel.html',
        context,
    )


@login_required
@administrador_requerido(redirect_to='inicio')
def ventas_totales(request):
    ventas, periodo, filtro_activo = ventas_por_periodo(request.GET)
    ventas_paginadas = Paginator(ventas, 10).get_page(request.GET.get('page'))

    total_ventas = ventas.aggregate(total=Sum('total_venta'))['total'] or 0
    margen_ganancia, ganancia_estimada = _calcular_margen_ventas(ventas)

    return render(
        request,
        'estadisticas_reportes/ventas_totales/ventas_totales.html',
        {
            'ventas': ventas_paginadas,
            'page_obj': ventas_paginadas,
            'total_ventas': total_ventas,
            'cantidad_ventas': ventas.count(),
            'margen_disponible': margen_ganancia is not None,
            'margen_ganancia': margen_ganancia,
            'ganancia_estimada': ganancia_estimada,
            'periodo': periodo,
            'filtro_activo': filtro_activo,
        },
    )


@login_required
@administrador_requerido(redirect_to='inicio')
def productos_mayor_rotacion(request):
    productos = productos_vendidos(
        Venta.objects.filter(estado_registro='ACT')
    )
    productos_paginados = Paginator(
        productos,
        10,
    ).get_page(request.GET.get('page'))

    return render(
        request,
        'estadisticas_reportes/productos_mayor_rotacion/productos_mayor_rotacion.html',
        {'productos': productos_paginados, 'page_obj': productos_paginados},
    )


@login_required
@administrador_requerido(redirect_to='inicio')
def stock_productos(request):
    productos = productos_con_stock()
    resumen = resumen_stock(productos)
    productos_paginados = Paginator(
        productos,
        10,
    ).get_page(request.GET.get('page'))

    return render(
        request,
        'estadisticas_reportes/stock_productos/stock_productos.html',
        {
            'productos': productos_paginados,
            'page_obj': productos_paginados,
            'total_unidades': resumen['unidades_disponibles'],
            'total_kg': resumen['kilos_disponibles'],
            'total_productos': resumen['productos_registrados'],
            'productos_bajo_stock': resumen['productos_bajo_stock'],
        },
    )
