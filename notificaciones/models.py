from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

from inventario.models import Producto


class Notificacion(models.Model):
    producto = models.ForeignKey(
        Producto,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="notificaciones_stock",
        verbose_name="Producto",
    )
    nombre_producto = models.CharField(
        max_length=80,
        verbose_name="Nombre del producto al generar la notificación",
    )
    tipo_stock = models.CharField(
        max_length=3,
        choices=Producto.TipoVenta.choices,
        verbose_name="Tipo de stock",
    )
    stock_al_generarse = models.DecimalField(
        max_digits=10,
        decimal_places=4,
        validators=[MinValueValidator(0)],
        verbose_name="Stock al generar la notificación",
    )
    umbral = models.DecimalField(
        max_digits=10,
        decimal_places=4,
        validators=[MinValueValidator(0)],
        verbose_name="Umbral de stock bajo",
    )
    fecha_hora = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Fecha y hora",
    )
    resuelta_en = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name="Fecha y hora de resolución",
    )
    descartada_en = models.DateTimeField(
        blank=True,
        null=True,
        verbose_name="Fecha y hora en que se descartó",
    )

    class Meta:
        ordering = ["-fecha_hora", "-id"]
        verbose_name = "Notificación"
        verbose_name_plural = "Notificaciones"
        constraints = [
            models.UniqueConstraint(
                fields=["producto", "tipo_stock"],
                condition=Q(resuelta_en__isnull=True),
                name="uniq_notif_stock_pendiente",
            ),
        ]

    def __str__(self):
        return (
            f"Stock bajo: {self.nombre_producto} "
            f"({self.get_tipo_stock_display()})"
        )


class NotificacionLeida(models.Model):
    notificacion = models.ForeignKey(
        Notificacion,
        on_delete=models.CASCADE,
        related_name="lecturas",
        verbose_name="Notificación",
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notificaciones_leidas",
        verbose_name="Usuario",
    )
    fecha_hora = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Fecha y hora de lectura",
    )

    class Meta:
        verbose_name = "Lectura de notificación"
        verbose_name_plural = "Lecturas de notificaciones"
        constraints = [
            models.UniqueConstraint(
                fields=["notificacion", "usuario"],
                name="uniq_notif_leida_usuario",
            ),
        ]

    def __str__(self):
        return f"{self.usuario} leyó la notificación #{self.notificacion_id}"
