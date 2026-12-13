from decimal import Decimal

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from inventario.models import Lote, Producto

from .models import Notificacion


UMBRAL_STOCK_BAJO = Decimal("10.0000")


def sincronizar_stock_producto(producto):
    if producto.pk is None:
        raise ValueError("El producto debe estar guardado antes de sincronizarlo.")

    with transaction.atomic():
        producto = Producto.objects.select_for_update().get(pk=producto.pk)
        hoy = timezone.localdate()
        lotes_vendibles = Lote.objects.filter(
            producto=producto,
            estado=Lote.EstadoLote.APROBADO,
            cantidad_disponible__gt=0,
        ).filter(
            Q(fecha_vencimiento__isnull=True)
            | Q(fecha_vencimiento__gte=hoy)
        )
        stock = (
            lotes_vendibles.aggregate(total=Sum("cantidad_disponible"))["total"]
            or Decimal("0.0000")
        )

        avisos_pendientes = Notificacion.objects.filter(
            producto=producto,
            resuelta_en__isnull=True,
        )
        if stock >= UMBRAL_STOCK_BAJO:
            avisos_pendientes.update(resuelta_en=timezone.now())
            return None

        tipo_stock = producto.tipo_venta
        avisos_pendientes.exclude(tipo_stock=tipo_stock).update(
            resuelta_en=timezone.now()
        )
        notificacion = avisos_pendientes.filter(tipo_stock=tipo_stock).first()
        if notificacion is None:
            notificacion = Notificacion.objects.create(
                producto=producto,
                nombre_producto=producto.nombre,
                tipo_stock=tipo_stock,
                stock_al_generarse=stock,
                umbral=UMBRAL_STOCK_BAJO,
            )

        return notificacion
