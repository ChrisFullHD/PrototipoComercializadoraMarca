from functools import wraps

from django.contrib import messages
from django.shortcuts import redirect

from .models import Perfil


def es_administrador(user):
    return user.is_authenticated and (
        user.is_superuser
        or Perfil.objects.filter(
            user=user,
            rol__nombre="Administrador",
        ).exists()
    )


def administrador_requerido(
    view_func=None,
    *,
    redirect_to="lista_productos",
    message="Solo un administrador puede acceder a esta sección.",
):
    def decorator(view_func):
        @wraps(view_func)
        def wrapped_view(request, *args, **kwargs):
            if not es_administrador(request.user):
                messages.error(request, message)
                return redirect(redirect_to)
            return view_func(request, *args, **kwargs)

        return wrapped_view

    if view_func is None:
        return decorator
    return decorator(view_func)
