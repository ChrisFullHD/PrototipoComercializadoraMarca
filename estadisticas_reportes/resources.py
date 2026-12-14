from decimal import Decimal, ROUND_HALF_UP

from import_export import fields, resources

from inventario.models import Producto
from ventas.models import Detalle_Venta, Venta


class MargenRedondeadoMixin:
    def dehydrate_margen_ganancia(self, resumen):
        if resumen.margen_ganancia is None:
            return None
        return Decimal(resumen.margen_ganancia).quantize(
            Decimal('0.01'),
            rounding=ROUND_HALF_UP,
        )


class VentaReportResource(resources.ModelResource):
    usuario = fields.Field(attribute='usuario__username', column_name='Usuario')
    medio_pago = fields.Field(column_name='Medio de pago')

    class Meta:
        model = Venta
        fields = (
            'id',
            'fecha_hora',
            'usuario',
            'medio_pago',
            'total_venta',
        )
        export_order = fields

    def dehydrate_medio_pago(self, venta):
        return venta.get_medio_pago_display()


class DetalleVentaReportResource(resources.ModelResource):
    venta = fields.Field(attribute='venta__id', column_name='Venta')
    fecha_hora = fields.Field(attribute='venta__fecha_hora', column_name='Fecha y hora')
    usuario = fields.Field(attribute='venta__usuario__username', column_name='Usuario')
    medio_pago = fields.Field(column_name='Medio de pago')
    lote = fields.Field(attribute='lote__numero_lote', column_name='Lote')
    codigo_producto = fields.Field(
        attribute='producto__codigo_barras',
        column_name='Código de producto',
    )
    producto = fields.Field(attribute='producto__nombre', column_name='Producto')
    categoria = fields.Field(
        attribute='producto__categoria__nombre',
        column_name='Categoría',
    )
    tipo_item = fields.Field(column_name='Tipo de ítem')
    cantidad_unidades = fields.Field(column_name='Unidades')
    cantidad_kg = fields.Field(column_name='Cantidad (kg)')
    precio_unitario = fields.Field(column_name='Precio aplicado')
    subtotal = fields.Field(column_name='Subtotal')

    class Meta:
        model = Detalle_Venta
        fields = (
            'venta',
            'fecha_hora',
            'usuario',
            'medio_pago',
            'lote',
            'codigo_producto',
            'producto',
            'categoria',
            'tipo_item',
            'cantidad_unidades',
            'cantidad_kg',
            'precio_unitario',
            'subtotal',
        )
        export_order = fields

    def dehydrate_medio_pago(self, detalle):
        return detalle.venta.get_medio_pago_display()

    def dehydrate_tipo_item(self, detalle):
        return detalle.get_tipo_item_display()


class PanelResumenResource(MargenRedondeadoMixin, resources.Resource):
    fecha = fields.Field(attribute='fecha', column_name='Fecha')
    recaudado = fields.Field(attribute='recaudado', column_name='Recaudado hoy')
    transacciones = fields.Field(
        attribute='transacciones',
        column_name='Transacciones',
    )
    ganancia_estimada = fields.Field(
        attribute='ganancia_estimada',
        column_name='Ganancia estimada',
    )
    margen_ganancia = fields.Field(
        attribute='margen_ganancia',
        column_name='Margen (%)',
    )

class TotalVentasResource(MargenRedondeadoMixin, resources.Resource):
    periodo = fields.Field(attribute='periodo', column_name='Período')
    total_ventas = fields.Field(attribute='total_ventas', column_name='Total de ventas')
    cantidad_ventas = fields.Field(
        attribute='cantidad_ventas',
        column_name='Cantidad de ventas',
    )
    ganancia_estimada = fields.Field(
        attribute='ganancia_estimada',
        column_name='Ganancia estimada',
    )
    margen_ganancia = fields.Field(
        attribute='margen_ganancia',
        column_name='Margen (%)',
    )

class ProductosMasVendidosResource(resources.Resource):
    codigo_barras = fields.Field(attribute='codigo_barras', column_name='Código')
    producto = fields.Field(attribute='producto', column_name='Producto')
    categoria = fields.Field(attribute='categoria', column_name='Categoría')
    unidades_vendidas = fields.Field(
        attribute='unidades_vendidas',
        column_name='Unidades vendidas',
    )
    kilos_vendidos = fields.Field(attribute='kilos_vendidos', column_name='Kg vendidos')
    total_vendido = fields.Field(attribute='total_vendido', column_name='Subtotal vendido')


class StockProductoResource(resources.ModelResource):
    categoria = fields.Field(attribute='categoria__nombre', column_name='Categoría')
    modalidad = fields.Field(column_name='Modalidad de venta')
    unidades_stock = fields.Field(column_name='Unidades disponibles')
    stock_kg = fields.Field(column_name='Stock por peso (kg)')
    estado = fields.Field(column_name='Estado del stock')

    class Meta:
        model = Producto
        fields = (
            'codigo_barras',
            'nombre',
            'categoria',
            'modalidad',
            'unidades_stock',
            'stock_kg',
            'estado',
        )
        export_order = (
            'codigo_barras',
            'nombre',
            'categoria',
            'modalidad',
            'unidades_stock',
            'stock_kg',
            'estado',
        )

    def dehydrate_stock_kg(self, producto):
        return producto.stock_kg

    def dehydrate_unidades_stock(self, producto):
        return producto.unidades_stock

    def dehydrate_modalidad(self, producto):
        return producto.get_tipo_venta_display()

    def dehydrate_estado(self, producto):
        return producto.estado_stock


class StockResumenResource(resources.Resource):
    productos_registrados = fields.Field(
        attribute='productos_registrados',
        column_name='Productos registrados',
    )
    unidades_disponibles = fields.Field(
        attribute='unidades_disponibles',
        column_name='Unidades disponibles',
    )
    kilos_disponibles = fields.Field(
        attribute='kilos_disponibles',
        column_name='Stock por peso (kg)',
    )
    productos_bajo_stock = fields.Field(
        attribute='productos_bajo_stock',
        column_name='Productos con stock bajo',
    )
