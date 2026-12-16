from decimal import Decimal
from decimal import ROUND_HALF_UP
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Sum
from usuarios.models import Perfil
from proveedores.models import Proveedor


class Categoria(models.Model):
  nombre = models.CharField(
      max_length=50, verbose_name="Nombre de categoría", unique=True
  )

  class Meta:
    verbose_name = "Categoría"
    verbose_name_plural = "Categorías"

  def __str__(self):
    return self.nombre


class Producto(models.Model):
  """Tabla única para TODOS los productos (Secos, Frutas a granel y Verduras por unidad)."""

  class TipoVenta(models.TextChoices):
    UNIDAD = "UNI", "Por Unidad (Pieza entera)"
    PESO = "PES", "Por Peso (Kilogramos)"

  class TipoConservacion(models.TextChoices):
    ESTANDAR = "EST", "Estándar / Seco (Rotación FIFO)"
    PERECEDERO = "PER", "Perecedero / Fresco (Rotación FEFO)"

  class TipoImpuesto(models.TextChoices):
    IVA_19 = "IVA_19", "IVA General (19%)"
    IVA_0 = "IVA_0", "Exento de IVA (0%)"

  class EstadoProducto(models.TextChoices):
    ACTIVO = "ACT", "Activo"
    INACTIVO = "INA", "Inactivo"

  codigo_barras = models.CharField(
      max_length=100,
      verbose_name="Código de barras / PLU",
      unique=True,
      blank=True,
      null=True,
  )
  nombre = models.CharField(
      max_length=80, verbose_name="Nombre del producto", unique=True
  )
  imagen = models.ImageField(
      verbose_name="Imagen del producto",
      blank=True,
      null=True,
      upload_to="productos",
  )
  categoria = models.ForeignKey(
      Categoria, on_delete=models.RESTRICT, related_name="productos"
  )

  # Comportamiento mixto
  tipo_venta = models.CharField(
      max_length=3,
      choices=TipoVenta.choices,
      default=TipoVenta.UNIDAD,
      verbose_name="Modalidad de venta",
  )
  tipo_conservacion = models.CharField(
      max_length=3,
      choices=TipoConservacion.choices,
      default=TipoConservacion.ESTANDAR,
      verbose_name="Tipo de conservación",
  )

  precio_compra_neto = models.DecimalField(
      verbose_name="Precio de compra neto al distribuidor",
      validators=[MinValueValidator(Decimal("0.00"))],
      max_digits=12,
      decimal_places=2,
      default=Decimal("0.00"),
  )
  precio_venta_neto = models.DecimalField(
      verbose_name="Precio de venta neto",
      validators=[MinValueValidator(Decimal("0.00"))],
      max_digits=12,
      decimal_places=2,
      default=Decimal("0.00"),
      editable=False,
  )
  precio_venta_con_iva = models.PositiveIntegerField(
      verbose_name="Precio de venta al público",
      validators=[MinValueValidator(0)],
      default=0,
  )
  tipo_impuesto = models.CharField(
      verbose_name="Tipo de impuesto",
      max_length=6,
      choices=TipoImpuesto.choices,
      default=TipoImpuesto.IVA_19,
  )

  # Opcional: para productos unitarios que requieren peso logístico o cálculo por caja
  peso_referencial_kg = models.DecimalField(
      verbose_name="Peso referencial unitario (Kg)",
      validators=[MinValueValidator(Decimal("0.0000"))],
      max_digits=10,
      decimal_places=4,
      default=Decimal("0.0000"),
      blank=True,
  )

  estado = models.CharField(
      verbose_name="Estado",
      max_length=3,
      choices=EstadoProducto.choices,
      default=EstadoProducto.ACTIVO,
  )

  def calcular_precio_venta_neto(self) -> Decimal:
    precio = Decimal(str(self.precio_venta_con_iva))
    if self.tipo_impuesto == self.TipoImpuesto.IVA_19:
      precio = precio / Decimal("1.19")
    return precio.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

  def clean(self):
    super().clean()
    if self.precio_compra_neto is not None and self.precio_compra_neto < 0:
      raise ValidationError(
          {"precio_compra_neto": "El precio de compra no puede ser negativo."}
      )
    if self.precio_venta_con_iva is not None and self.precio_venta_con_iva < 0:
      raise ValidationError(
          {"precio_venta_con_iva": "El precio de venta no puede ser negativo."}
      )

  def save(self, *args, **kwargs):
    self.precio_venta_neto = self.calcular_precio_venta_neto()
    super().save(*args, **kwargs)

  @property
  def stock_total(self) -> Decimal:
    """Calcula el stock real sumando todos los lotes activos/aprobados."""
    total = self.lotes.filter(estado=Lote.EstadoLote.APROBADO).aggregate(
        total=Sum("cantidad_disponible")
    )["total"]
    return total or Decimal("0.0000")

  def validar_cantidad(self, cantidad: Decimal):
    """Evita vender 1.5 lechugas o cantidades negativas."""
    if cantidad <= 0:
      raise ValidationError("La cantidad debe ser mayor a 0.")
    if self.tipo_venta == self.TipoVenta.UNIDAD and (cantidad % 1 != 0):
      raise ValidationError(
          f"El producto '{self.nombre}' se vende por unidad y no admite"
          " decimales."
      )

  def __str__(self):
    unidad = "Kg" if self.tipo_venta == self.TipoVenta.PESO else "Un"
    return (
        f'{self.codigo_barras or "Sin código"} - {self.nombre} ({unidad})'
    )


class Lote(models.Model):
  """Guarda la existencia real, costo de compra, merma y trazabilidad de cada partida."""

  class EstadoLote(models.TextChoices):
    APROBADO = "APR", "Aprobado / Disponible"
    CUARENTENA = "CUA", "En cuarentena"
    AGOTADO = "AGO", "Agotado"
    MERMA_TOTAL = "MER", "Dado de baja por merma"
    INACTIVO = "INA", "Inactivo"

  producto = models.ForeignKey(
      Producto, on_delete=models.CASCADE, related_name="lotes"
  )
  numero_lote = models.CharField(
      max_length=30, verbose_name="Número/Código de lote"
  )
  proveedor = models.ForeignKey(
      Proveedor,
      on_delete=models.PROTECT,
      related_name="lotes",
      verbose_name="Proveedor",
      blank=True,
      null=True,
  )

  fecha_ingreso = models.DateTimeField(
      auto_now_add=True, verbose_name="Fecha de ingreso"
  )
  fecha_vencimiento = models.DateField(
      verbose_name="Fecha de vencimiento / madurez límite",
      null=True,
      blank=True,
  )

  # Cantidades unificadas (Unidades si tipo_venta=='UNI', o Kg si tipo_venta=='PES')
  cantidad_inicial = models.DecimalField(
      verbose_name="Cantidad inicial (Unidades o Kg)",
      validators=[MinValueValidator(Decimal("0.0001"))],
      max_digits=10,
      decimal_places=4,
  )
  cantidad_disponible = models.DecimalField(
      verbose_name="Stock disponible (Unidades o Kg)",
      validators=[MinValueValidator(Decimal("0.0000"))],
      max_digits=10,
      decimal_places=4,
  )
  merma_acumulada = models.DecimalField(
      verbose_name="Merma acumulada (Unidades o Kg)",
      validators=[MinValueValidator(Decimal("0.0000"))],
      max_digits=10,
      decimal_places=4,
      default=Decimal("0.0000"),
  )

  estado = models.CharField(
      max_length=3,
      choices=EstadoLote.choices,
      default=EstadoLote.APROBADO,
      editable=False,
      verbose_name="Estado",
  )

  class Meta:
    unique_together = ("producto", "numero_lote")
    indexes = [
        models.Index(
            fields=["producto", "estado", "fecha_vencimiento", "fecha_ingreso"]
        ),
    ]

  def __str__(self):
    vence = self.fecha_vencimiento or "Sin vencimiento"
    return (
        f"{self.numero_lote} - {self.producto.nombre} (Disp:"
        f" {self.cantidad_disponible} | Vence: {vence})"
    )


class Movimientos_Inventario(models.Model):
  """Auditoría completa: registra quién hizo qué, en qué lote y cuánta cantidad."""

  TIPO_OPERACION = [
      ("AGR", "Agrega / Ingreso de lote"),
      ("VEN", "Venta"),
      ("MER", "Merma / Descarte"),
      ("MOD", "Modificación / Ajuste manual"),
      ("CAM", "Cambia estado (Activo/Inactivo/Cuarentena)"),
      ("PRC", "Producto creado"),
      ("PRM", "Producto modificado"),
      ("PRE", "Estado de producto cambiado"),
      ("LAG", "Lote agregado"),
      ("LMO", "Lote modificado"),
      ("LST", "Estado de lote cambiado"),
      ("DEV", "Stock repuesto por devolución"),
      ("VAN", "Stock repuesto por anulación de venta"),
      ("AJI", "Ajuste manual de stock: entrada"),
      ("AJO", "Ajuste manual de stock: salida"),
  ]

  fecha_hora = models.DateTimeField(
      auto_now_add=True, verbose_name="Realizado a las"
  )
  perfil = models.ForeignKey(
      Perfil, on_delete=models.PROTECT, null=True, blank=True
  )
  producto = models.ForeignKey(
      Producto,
      on_delete=models.PROTECT,
      related_name="movimientos",
  )
  lote = models.ForeignKey(
      Lote,
      on_delete=models.SET_NULL,
      null=True,
      blank=True,
      related_name="movimientos",
  )

  operacion = models.CharField(max_length=3, choices=TIPO_OPERACION)
  cantidad = models.DecimalField(
      verbose_name="Cantidad afectada (Unidades o Kg)",
      max_digits=10,
      decimal_places=4,
      default=Decimal("0.0000"),
  )
  valores_previos = models.JSONField(default=dict, blank=True)
  valores_nuevos = models.JSONField(default=dict, blank=True)
  origen_tipo = models.CharField(max_length=20, blank=True, default="")
  origen_id = models.PositiveBigIntegerField(null=True, blank=True)

  def __str__(self):
    usuario = self.perfil.user.username if self.perfil else "Sistema"
    return (
        f"{self.fecha_hora:%Y-%m-%d %H:%M} - {usuario} - {self.producto.nombre}"
        f" ({self.get_operacion_display()}: {self.cantidad})"
    )