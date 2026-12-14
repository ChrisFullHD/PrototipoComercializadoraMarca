from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Exists, OuterRef
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from usuarios.decorators import es_administrador

from .models import Notificacion, NotificacionLeida


@login_required
def centro_notificaciones(request):
    # Notificaciones: calcula la lectura de cada aviso para el usuario actual.
    lecturas_usuario = NotificacionLeida.objects.filter(
        notificacion_id=OuterRef("pk"),
        usuario=request.user,
    )
    notificaciones = (
        Notificacion.objects.filter(descartada_en__isnull=True)
        .select_related("producto")
        .annotate(leida=Exists(lecturas_usuario))
    )

    return render(
        request,
        "notificaciones/notificaciones.html",
        {
            "notificaciones": notificaciones,
            "notificaciones_no_leidas": notificaciones.filter(
                leida=False
            ).count(),
            "es_administrador": es_administrador(request.user),
        },
    )


@login_required
def detalle_notificacion(request, pk):
    # Notificaciones: obtiene el aviso y su estado de lectura por usuario.
    lecturas_usuario = NotificacionLeida.objects.filter(
        notificacion_id=OuterRef("pk"),
        usuario=request.user,
    )
    notificacion = get_object_or_404(
        Notificacion.objects.select_related("producto").annotate(
            leida=Exists(lecturas_usuario)
        ),
        pk=pk,
        descartada_en__isnull=True,
    )

    return render(
        request,
        "notificaciones/notificacion_detalle.html",
        {
            "notificacion": notificacion,
            "leida": notificacion.leida,
            "es_administrador": es_administrador(request.user),
        },
    )


@login_required
@require_POST
def marcar_notificaciones_leidas(request):
    # Notificaciones: guarda la lectura individual de todos los avisos visibles.
    pendientes = (
        Notificacion.objects.filter(descartada_en__isnull=True)
        .exclude(lecturas__usuario=request.user)
    )
    NotificacionLeida.objects.bulk_create(
        [
            NotificacionLeida(notificacion=notificacion, usuario=request.user)
            for notificacion in pendientes
        ],
        ignore_conflicts=True,
    )
    messages.success(request, "Notificaciones marcadas como leídas.")
    return redirect("centro_notificaciones")


@login_required
@require_http_methods(["GET", "POST"])
def descartar_notificacion(request, pk):
    if not es_administrador(request.user):
        messages.error(
            request,
            "Solo un administrador puede descartar notificaciones.",
        )
        return redirect("centro_notificaciones")

    notificacion = get_object_or_404(
        Notificacion,
        pk=pk,
        descartada_en__isnull=True,
    )
    if request.method == "GET":
        return render(
            request,
            "notificaciones/notificacion_descartar.html",
            {"notificacion": notificacion},
        )

    # Notificaciones: conserva el registro y lo oculta del centro.
    notificacion.descartada_en = timezone.now()
    notificacion.save(update_fields=["descartada_en"])
    messages.success(request, "Notificación descartada.")
    return redirect("centro_notificaciones")
