from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme

from .forms import (
    CustomAuthenticationForm,
    CustomUserChangeForm,
    CustomUserCreationForm,
)
from .decorators import administrador_requerido
from .models import Perfil

from manejo_errores.middleware import preserve_error_response


def inicio_sitio(request):
    if request.user.is_authenticated:
        return redirect("registrar_venta")
    return redirect("iniciar_sesion")


def _render_user_form(request, form_class, page_title, instance=None):
    form = form_class(request.POST or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Operación '{page_title}' realizada correctamente.")
        return redirect("lista_usuarios")

    return render(
        request,
        "usuarios/usuario_form.html",
        {
            "form": form,
            "page_title": page_title,
            "cancel_url": "lista_usuarios",
        },
    )


def iniciar_sesion(request):
    if request.user.is_authenticated:
        return redirect(settings.LOGIN_REDIRECT_URL)

    next_url = (
        request.POST.get("next")
        or request.GET.get("next")
        or ""
    ).strip()
    form = CustomAuthenticationForm(request, data=request.POST or None)
    if request.method == "POST" and form.is_valid():
        usuario = form.get_user()
        perfil = getattr(usuario, "perfil", None)
        if not usuario.is_active or (
            perfil is not None
            and perfil.estado == Perfil.Estado.DESHABILITADO
        ):
            form.add_error(None, "Esta cuenta está deshabilitada.")
        else:
            login(request, usuario)
            if not url_has_allowed_host_and_scheme(
                next_url,
                allowed_hosts={request.get_host()},
                require_https=request.is_secure(),
            ):
                next_url = settings.LOGIN_REDIRECT_URL
            return redirect(next_url)

    return render(request, "usuarios/login.html", {"form": form, "next": next_url})


def cerrar_sesion(request):
    if request.method != "POST":
        return preserve_error_response(HttpResponseNotAllowed(["POST"]))
    logout(request)
    return redirect("iniciar_sesion")


@login_required
@administrador_requerido
def lista_usuarios(request):
    q = request.GET.get("q", "").strip()
    usuarios = User.objects.select_related("perfil", "perfil__rol").order_by(
        "username"
    )

    if q:
        estados = [
            codigo
            for codigo, etiqueta in Perfil.Estado.choices
            if q.lower() in etiqueta.lower() or etiqueta.lower() in q.lower()
        ]
        usuarios = usuarios.filter(
            Q(username__icontains=q)
            | Q(first_name__icontains=q)
            | Q(last_name__icontains=q)
            | Q(email__icontains=q)
            | Q(perfil__rol__nombre__icontains=q)
            | Q(perfil__estado__icontains=q)
            | Q(perfil__estado__in=estados)
        ).distinct()

    page_obj = Paginator(usuarios, 20).get_page(request.GET.get("page"))

    return render(
        request,
        "usuarios/usuario_list.html",
        {
            "usuarios": page_obj,
            "page_obj": page_obj,
            "q": q,
        },
    )


@login_required
@administrador_requerido
def crear_usuario(request):
    return _render_user_form(request, CustomUserCreationForm, "Agregar un usuario")


@login_required
@administrador_requerido
def editar_usuario(request, pk):
    usuario = get_object_or_404(User, pk=pk)
    if usuario.pk == request.user.pk:
        messages.error(request, "No puedes modificar tu propia cuenta.")
        return redirect("lista_usuarios")
    return _render_user_form(
        request,
        CustomUserChangeForm,
        "Modificar datos de usuario",
        instance=usuario,
    )


@login_required
@administrador_requerido
def cambiar_estado_usuario(request, pk):
    usuario = get_object_or_404(User, pk=pk)
    if request.method != "POST":
        return preserve_error_response(HttpResponseNotAllowed(["POST"]))

    if usuario.pk == request.user.pk:
        messages.error(request, "No puedes cambiar el estado de tu propia cuenta.")
        return redirect("lista_usuarios")

    perfil = getattr(usuario, "perfil", None)
    if perfil is None:
        messages.error(request, "El usuario no tiene un perfil asociado.")
        return redirect("lista_usuarios")

    nuevo_estado = (
        Perfil.Estado.DESHABILITADO
        if perfil.estado == Perfil.Estado.HABILITADO
        else Perfil.Estado.HABILITADO
    )
    perfil.estado = nuevo_estado
    perfil.save(update_fields=["estado"])
    usuario.is_active = nuevo_estado == Perfil.Estado.HABILITADO
    usuario.save(update_fields=["is_active"])

    messages.success(
        request,
        f"Usuario {usuario.username} "
        f"{'habilitado' if usuario.is_active else 'deshabilitado'} correctamente.",
    )
    return redirect("lista_usuarios")