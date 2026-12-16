from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from usuarios.decorators import administrador_requerido, es_administrador

from .forms import FacturaForm
from .models import Factura


@login_required
@administrador_requerido(
    redirect_to="lista_ventas",
    message="Solo un administrador puede consultar facturas.",
)
def lista_facturas(request):
    q = request.GET.get("q", "").strip()
    administrador = es_administrador(request.user)
    mostrar_inactivas = (
        administrador and request.GET.get("mostrar_inactivas") == "1"
    )
    facturas = Factura.objects.select_related("proveedor").order_by(
        "-fecha_emision", "-fecha_registro"
    )

    if not mostrar_inactivas:
        facturas = facturas.filter(activo=True)
    if q:
        facturas = facturas.filter(
            Q(numero_factura__icontains=q)
            | Q(proveedor__razon_social__icontains=q)
            | Q(proveedor__nombre_fantasia__icontains=q)
        )

    return render(
        request,
        "factura/factura_list.html",
        {
            "facturas": facturas,
            "q": q,
            "es_administrador": administrador,
            "mostrar_inactivas": mostrar_inactivas,
        },
    )


@login_required
@administrador_requerido(
    redirect_to="lista_ventas",
    message="Solo un administrador puede consultar facturas.",
)
def detalle_factura(request, pk):
    facturas = Factura.objects.select_related("proveedor")
    if not es_administrador(request.user):
        facturas = facturas.filter(activo=True)

    factura = get_object_or_404(facturas, pk=pk)
    return render(request, "factura/factura_detail.html", {"factura": factura})


@login_required
@administrador_requerido(
    redirect_to="lista_facturas",
    message="Solo un administrador puede gestionar facturas.",
)
def crear_factura(request):
    form = FacturaForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Factura creada correctamente.")
        return redirect("lista_facturas")

    return render(
        request,
        "factura/factura_form.html",
        {"form": form, "accion": "Crear"},
    )


@login_required
@administrador_requerido(
    redirect_to="lista_facturas",
    message="Solo un administrador puede gestionar facturas.",
)
def editar_factura(request, pk):
    factura = get_object_or_404(Factura, pk=pk)
    form = FacturaForm(
        request.POST or None,
        request.FILES or None,
        instance=factura,
    )
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Factura actualizada correctamente.")
        return redirect("lista_facturas")

    return render(
        request,
        "factura/factura_form.html",
        {"form": form, "accion": "Editar", "factura": factura},
    )


@login_required
@administrador_requerido(
    redirect_to="lista_facturas",
    message="Solo un administrador puede gestionar facturas.",
)
def eliminar_factura(request, pk):
    factura = get_object_or_404(Factura, pk=pk)
    if request.method == "POST":
        factura.delete()
        messages.success(request, "Factura eliminada permanentemente.")
        return redirect("lista_facturas")

    return render(
        request,
        "factura/factura_delete.html",
        {"factura": factura},
    )
