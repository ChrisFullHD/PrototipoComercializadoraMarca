from django.db import models
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from proveedores.models import Proveedor

class Factura(models.Model):
    imagen_factura = models.ImageField(verbose_name="Imagen de la factura", upload_to="facturas")
    numero_factura = models.CharField(max_length=100, verbose_name="Número de factura", unique=True)
    proveedor = models.ForeignKey(Proveedor, on_delete=models.PROTECT, related_name="facturas", null=True, blank=True, verbose_name="Proveedor")
    fecha_emision = models.DateField(verbose_name="Fecha de emisión") # No tiene restricciones de fecha (ingreso de facturas antiguas)
    fecha_vencimiento = models.DateField(verbose_name="Fecha de vencimiento", null=True, blank=True) # Puede ser nula si no se tiene información. Si se define, no puede ser menor a la fecha de emisión.
    monto_total = models.PositiveIntegerField(verbose_name="Monto total", validators=[MinValueValidator(0)], default=0)
    fecha_registro = models.DateTimeField(auto_now_add=True, verbose_name="Fecha de registro")
    observaciones = models.TextField(blank=True, null=True, verbose_name="Observaciones")
    activo = models.BooleanField(default=True, verbose_name="Mostrar factura (Activa/Inactiva)")

    def __str__(self):
        return f'Factura {self.numero_factura} - Proveedor: {self.proveedor.nombre if self.proveedor else "Sin proveedor"}'

    def clean(self):
        # Validar que la fecha de vencimiento no sea menor a la fecha de emisión
        if (
            self.fecha_emision
            and self.fecha_vencimiento
            and self.fecha_vencimiento < self.fecha_emision
        ):
            raise ValidationError("La fecha de vencimiento no puede ser menor a la fecha de emisión.")