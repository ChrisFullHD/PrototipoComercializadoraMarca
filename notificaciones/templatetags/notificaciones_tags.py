from django import template
from django.db.models import Exists, OuterRef

from notificaciones.models import Notificacion, NotificacionLeida


register = template.Library()


@register.simple_tag(takes_context=True)
def notificaciones_sin_leer(context):
    # Notificaciones: el indicador lateral depende de la lectura del usuario actual.
    user = context.get("user")
    if user is None or not user.is_authenticated:
        return False

    lecturas_usuario = NotificacionLeida.objects.filter(
        notificacion_id=OuterRef("pk"),
        usuario=user,
    )
    return (
        Notificacion.objects.filter(descartada_en__isnull=True)
        .alias(leida=Exists(lecturas_usuario))
        .filter(leida=False)
        .exists()
    )
