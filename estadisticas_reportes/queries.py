from datetime import datetime
from decimal import Decimal

from django.db.models import Q, Sum
from django.utils import timezone

from inventario.models import Instancia_Producto_Peso, Producto_Unitario
from ventas.models import Detalle_Venta, Venta


def ventas_por_periodo(params, default_today=True):
    ventas = Venta.objects.all().order_by('-fecha_hora')
    periodo = 'todos'
    filtro_activo = None

    fecha = params.get('fecha', '').strip()
    mes = params.get('mes', '').strip()
    anio = params.get('anio', '').strip()

    if fecha:
        periodo = 'dia'
        try:
            filtro_activo = datetime.strptime(fecha, '%Y-%m-%d').date()
            ventas = ventas.filter(fecha_hora__date=filtro_activo)
        except ValueError:
            filtro_activo = None
            ventas = Venta.objects.none()
    elif mes:
        periodo = 'mes'
        try:
            filtro_activo = datetime.strptime(mes, '%Y-%m').date()
            ventas = ventas.filter(
                fecha_hora__year=filtro_activo.year,
                fecha_hora__month=filtro_activo.month,
            )
        except ValueError:
            filtro_activo = None
            ventas = Venta.objects.none()
    elif anio:
        periodo = 'anio'
        try:
            filtro_activo = int(anio)
            ventas = ventas.filter(fecha_hora__year=filtro_activo)
        except (TypeError, ValueError):
            filtro_activo = None
            ventas = Venta.objects.none()
    elif default_today:
        filtro_activo = timezone.localdate()
        periodo = 'dia'
        ventas = ventas.filter(fecha_hora__date=filtro_activo)

    return ventas, periodo, filtro_activo


def etiqueta_periodo(periodo, filtro_activo):
    if periodo == 'dia' and filtro_activo:
        return filtro_activo.strftime('%d/%m/%Y')
    if periodo == 'mes' and filtro_activo:
        return filtro_activo.strftime('%m/%Y')
    if periodo == 'anio' and filtro_activo:
        return str(filtro_activo)
    return 'Histórico completo'


def productos_vendidos(ventas=None):
    detalles = Detalle_Venta.objects.all()
    if ventas is not None:
        detalles = detalles.filter(venta__in=ventas)

    return (
        detalles
        .values(
            'producto__codigo_barras',
            'producto__nombre',
            'producto__categoria__nombre',
        )
        .annotate(
            unidades_vendidas=Sum('cantidad_unidades'),
            kilos_vendidos=Sum('cantidad_kg'),
            total_vendido=Sum('subtotal'),
        )
        .filter(
            Q(unidades_vendidas__gt=0) | Q(kilos_vendidos__gt=0)
        )
        .order_by(
            '-unidades_vendidas',
            '-kilos_vendidos',
            'producto__nombre',
        )
    )


def productos_con_stock():
    productos = list(
        Producto_Unitario.objects
        .select_related('categoria')
        .prefetch_related('instancia_producto_peso')
        .order_by('nombre')
    )
    for producto in productos:
        producto.stock_kg = sum(
            (
                instancia.cantidad_kg
                for instancia in producto.instancia_producto_peso.all()
            ),
            Decimal('0'),
        )
    return productos


def resumen_stock(productos):
    return {
        'productos_registrados': len(productos),
        'unidades_disponibles': sum(producto.unidades_stock for producto in productos),
        'kilos_disponibles': sum(
            (producto.stock_kg for producto in productos),
            Decimal('0'),
        ),
        'productos_bajo_stock': sum(
            1
            for producto in productos
            if producto.unidades_stock <= 5 and not producto.stock_kg
        ),
    }
