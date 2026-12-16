from datetime import date, datetime
from decimal import Decimal

from .models import Movimientos_Inventario


def _json_value(value):
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if hasattr(value, "storage") and hasattr(value, "name"):
        return value.name
    return value


def snapshot_instance(instance):
    return {
        field.name: _json_value(getattr(instance, field.attname))
        for field in instance._meta.concrete_fields
        if not field.primary_key
    }


def changed_values(previous, current):
    changed_fields = [
        field
        for field in dict.fromkeys((*previous.keys(), *current.keys()))
        if previous.get(field) != current.get(field)
    ]
    return (
        {field: previous.get(field) for field in changed_fields if field in previous},
        {field: current.get(field) for field in changed_fields if field in current},
    )


def registrar_movimiento(
    *,
    perfil,
    producto,
    lote=None,
    operacion,
    cantidad=Decimal("0.0000"),
    valores_previos=None,
    valores_nuevos=None,
    origen_tipo="",
    origen_id=None,
):
    return Movimientos_Inventario.objects.create(
        perfil=perfil,
        producto=producto,
        lote=lote,
        operacion=operacion,
        cantidad=cantidad,
        valores_previos=valores_previos or {},
        valores_nuevos=valores_nuevos or {},
        origen_tipo=origen_tipo,
        origen_id=origen_id,
    )
