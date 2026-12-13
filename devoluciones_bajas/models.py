from django.db import models
from inventario.models import Lote, Producto

ESTADO_LOTE_INACTIVO = "INA"


class Baja(models.Model):
    producto = models.ForeignKey(
        Producto,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="bajas",
    )
    lote = models.ForeignKey(
        Lote,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="bajas",
    )
    motivo = models.CharField(max_length=200)
    fecha = models.DateField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if self.lote_id:
            self.producto_id = self.lote.producto_id
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Baja de {self.producto or 'producto sin identificar'}"


class Devolucion(models.Model):
    class EstadoDevolucion(models.TextChoices):
        PENDIENTE = "PEN", "Pendiente"
        ACEPTADA = "ACE", "Aceptada"

    producto = models.ForeignKey(
        Producto,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="devoluciones",
    )
    venta = models.ForeignKey(
        "ventas.Venta",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="devoluciones",
    )
    detalle_venta = models.ForeignKey(
        "ventas.Detalle_Venta",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="devoluciones",
    )
    cantidad = models.PositiveIntegerField(default=1)
    estado = models.CharField(
        max_length=3,
        choices=EstadoDevolucion.choices,
        default=EstadoDevolucion.PENDIENTE,
        editable=False,
    )
    lote_restitucion = models.ForeignKey(
        Lote,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="devoluciones_restituidas",
    )
    cantidad_restituida = models.PositiveIntegerField(default=0)
    motivo = models.CharField(max_length=200)
    fecha = models.DateField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if self.detalle_venta_id:
            self.venta_id = self.detalle_venta.venta_id
            self.producto_id = self.detalle_venta.producto_id
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Devolución de {self.producto or 'producto sin identificar'}"