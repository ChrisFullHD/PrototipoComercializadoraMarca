from decimal import Decimal

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.core.paginator import Paginator
from django.db.models import ProtectedError, Q
from django.db.models.deletion import RestrictedError
from django.http import HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect, render

from notificaciones.services import sincronizar_stock_producto
from usuarios.decorators import administrador_requerido
from usuarios.models import Perfil

from manejo_errores.middleware import preserve_error_response
from validators import barcode_lookup_values
from .forms import (
    CategoriaForm,
    LoteForm,
    ProductoForm,
)
from .models import (
    Categoria,
    Lote,
    Movimientos_Inventario,
    Producto,
)
from .services import changed_values, registrar_movimiento, snapshot_instance


def _adjuntar_cambios_movimientos(movimientos):
    etiquetas_campos = {
        "cantidad_disponible": "Cantidad disponible",
        "cantidad_inicial": "Cantidad inicial",
        "merma_acumulada": "Merma acumulada",
        "precio_compra_neto": "Precio de compra neto",
        "precio_venta_con_iva": "Precio de venta",
        "precio_venta_neto": "Precio de venta neto",
        "tipo_venta": "Modalidad de venta",
        "tipo_conservacion": "Conservación",
        "tipo_impuesto": "Impuesto",
        "codigo_barras": "Código de barras",
        "fecha_vencimiento": "Fecha de vencimiento",
        "numero_lote": "Número de lote",
    }
    estados = {
        **dict(Producto.EstadoProducto.choices),
        **dict(Lote.EstadoLote.choices),
    }
    for movimiento in movimientos:
        campos = dict.fromkeys(
            list(movimiento.valores_previos)
            + list(movimiento.valores_nuevos)
        )
        movimiento.cambios = []
        for campo in campos:
            anterior = movimiento.valores_previos.get(campo)
            nuevo = movimiento.valores_nuevos.get(campo)
            if anterior == nuevo:
                continue
            if campo == "estado":
                anterior = estados.get(anterior, anterior)
                nuevo = estados.get(nuevo, nuevo)
            movimiento.cambios.append(
                {
                    "campo": etiquetas_campos.get(
                        campo,
                        campo.replace("_", " ").capitalize(),
                    ),
                    "anterior": "—" if anterior is None or anterior == "" else anterior,
                    "nuevo": "—" if nuevo is None or nuevo == "" else nuevo,
                }
            )


def _render_form(
    request,
    form_class,
    page_title,
    cancel_url,
    template_name,
    instance=None,
    barcode_reader=False,
    help_section=None,
    help_titulo=None,
):
    valores_previos = (
        snapshot_instance(instance)
        if instance is not None and instance.pk
        else {}
    )
    tipo_venta_anterior = (
        instance.tipo_venta
        if isinstance(instance, Producto) and instance.pk
        else None
    )
    producto_anterior_id = (
        instance.producto_id
        if isinstance(instance, Lote) and instance.pk
        else None
    )
    form = form_class(
        request.POST or None,
        request.FILES or None,
        instance=instance,
    )
    if request.method == "POST":
        if form.is_valid():
            with transaction.atomic():
                obj = form.save()
                valores_nuevos = snapshot_instance(obj)
                if isinstance(obj, Lote):
                    es_nuevo = not valores_previos
                    if es_nuevo:
                        anteriores, nuevos = {}, valores_nuevos
                    else:
                        anteriores, nuevos = changed_values(
                            valores_previos,
                            valores_nuevos,
                        )
                    if es_nuevo or anteriores:
                        cantidad_anterior = Decimal(
                            valores_previos.get(
                                "cantidad_disponible",
                                "0.0000",
                            )
                        )
                        cantidad_nueva = Decimal(obj.cantidad_disponible)
                        diferencia_stock = cantidad_nueva - cantidad_anterior
                        operacion = (
                            "LAG"
                            if es_nuevo
                            else (
                                "AJI"
                                if diferencia_stock > 0
                                else "AJO"
                                if diferencia_stock < 0
                                else "LMO"
                            )
                        )
                        registrar_movimiento(
                            perfil=Perfil.objects.filter(
                                user=request.user
                            ).first(),
                            producto=obj.producto,
                            lote=obj,
                            operacion=operacion,
                            cantidad=(
                                cantidad_nueva
                                if es_nuevo
                                else abs(diferencia_stock)
                            ),
                            valores_previos=anteriores,
                            valores_nuevos=nuevos,
                            origen_tipo="LOTE",
                            origen_id=obj.pk,
                        )
                    # Notificaciones: sincroniza el stock al guardar o mover un lote
                    producto_ids = {obj.producto_id}
                    if producto_anterior_id is not None:
                        producto_ids.add(producto_anterior_id)
                    for producto in Producto.objects.filter(pk__in=producto_ids):
                        sincronizar_stock_producto(producto)
                elif isinstance(obj, Producto):
                    es_nuevo = not valores_previos
                    if es_nuevo:
                        anteriores, nuevos = {}, valores_nuevos
                    else:
                        anteriores, nuevos = changed_values(
                            valores_previos,
                            valores_nuevos,
                        )
                    if es_nuevo or anteriores:
                        estado_cambiado = "estado" in anteriores
                        registrar_movimiento(
                            perfil=Perfil.objects.filter(
                                user=request.user
                            ).first(),
                            producto=obj,
                            operacion=(
                                "PRC"
                                if es_nuevo
                                else "PRE"
                                if estado_cambiado
                                else "PRM"
                            ),
                            valores_previos=anteriores,
                            valores_nuevos=nuevos,
                            origen_tipo="PRODUCTO",
                            origen_id=obj.pk,
                        )
                    if (
                        tipo_venta_anterior is not None
                        and tipo_venta_anterior != obj.tipo_venta
                    ):
                        # Notificaciones: actualiza el aviso si cambia el tipo de venta.
                        sincronizar_stock_producto(obj)
            messages.success(request, f"{page_title} correctamente.")
            return redirect(cancel_url)

        for field_name, errores in form.errors.items():
            for error in errores:
                if field_name == "__all__":
                    messages.error(request, str(error))
                else:
                    field = form.fields[field_name]
                    messages.error(
                        request,
                        f"{field.label or field_name}: {error}",
                    )

    return render(
        request,
        template_name,
        {
            "form": form,
            "page_title": page_title,
            "cancel_url": cancel_url,
            "barcode_reader": barcode_reader,
            "help_section": help_section,
            "help_titulo": help_titulo,
        },
    )


def _confirm_delete(
    request,
    obj,
    cancel_url,
    success_message,
    error_message,
    deleted_instance_count=0,
):
    if request.method == "POST":
        try:
            obj.delete()
        except (ProtectedError, RestrictedError):
            messages.error(request, error_message)
        else:
            messages.success(request, success_message)
        return redirect(cancel_url)

    return render(
        request,
        "producto/confirm_delete.html",
        {
            "object": obj,
            "form": forms.Form(),
            "cancel_url": cancel_url,
            "deleted_instance_count": deleted_instance_count,
        },
    )


@login_required
def lista_productos(request):
    q = request.GET.get("q", "").strip()
    productos = (
        Producto.objects.select_related("categoria")
        .prefetch_related("lotes")
        .order_by("nombre")
    )

    if q:
        modalidades = [
            codigo
            for codigo, etiqueta in Producto.TipoVenta.choices
            if q.lower() in etiqueta.lower() or etiqueta.lower() in q.lower()
        ]
        conservaciones = [
            codigo
            for codigo, etiqueta in Producto.TipoConservacion.choices
            if q.lower() in etiqueta.lower() or etiqueta.lower() in q.lower()
        ]
        impuestos = [
            codigo
            for codigo, etiqueta in Producto.TipoImpuesto.choices
            if q.lower() in etiqueta.lower() or etiqueta.lower() in q.lower()
        ]
        estados = [
            codigo
            for codigo, etiqueta in Producto.EstadoProducto.choices
            if q.lower() in etiqueta.lower() or etiqueta.lower() in q.lower()
        ]
        productos = productos.filter(
            Q(nombre__icontains=q)
            | Q(codigo_barras__icontains=q)
            | Q(categoria__nombre__icontains=q)
            | Q(tipo_venta__icontains=q)
            | Q(tipo_venta__in=modalidades)
            | Q(tipo_conservacion__icontains=q)
            | Q(tipo_conservacion__in=conservaciones)
            | Q(tipo_impuesto__icontains=q)
            | Q(tipo_impuesto__in=impuestos)
            | Q(estado__icontains=q)
            | Q(estado__in=estados)
        ).distinct()

    page_obj = Paginator(productos, 20).get_page(request.GET.get("page"))

    return render(
        request,
        "producto/producto_list.html",
        {
            "productos": page_obj,
            "page_obj": page_obj,
            "q": q,
        },
    )


@login_required
@administrador_requerido
def lista_movimientos_inventario(request):
    q = request.GET.get("q", "").strip()
    movimientos = (
        Movimientos_Inventario.objects.select_related(
            "perfil__user",
            "producto",
            "lote",
        )
        .all()
        .order_by("-fecha_hora", "-pk")
    )

    if q:
        operaciones = [
            codigo
            for codigo, etiqueta in Movimientos_Inventario.TIPO_OPERACION
            if q.lower() in etiqueta.lower() or etiqueta.lower() in q.lower()
        ]
        movimientos = movimientos.filter(
            Q(producto__nombre__icontains=q)
            | Q(producto__codigo_barras__icontains=q)
            | Q(lote__numero_lote__icontains=q)
            | Q(perfil__user__username__icontains=q)
            | Q(operacion__icontains=q)
            | Q(operacion__in=operaciones)
            | Q(origen_tipo__icontains=q)
        ).distinct()

    page_obj = Paginator(movimientos, 20).get_page(
        request.GET.get("page")
    )
    _adjuntar_cambios_movimientos(page_obj)
    return render(
        request,
        "movimientos_inventario/movimientos_inventario_list.html",
        {
            "movimientos": page_obj,
            "page_obj": page_obj,
            "q": q,
        },
    )


@login_required
@administrador_requerido
def detalle_movimiento_inventario(request, pk):
    movimiento = get_object_or_404(
        Movimientos_Inventario.objects.select_related(
            "perfil__user",
            "producto",
            "lote",
        ),
        pk=pk,
    )
    _adjuntar_cambios_movimientos([movimiento])
    return render(
        request,
        "movimientos_inventario/movimientos_inventario_detail.html",
        {"movimiento": movimiento},
    )


def buscar_producto_codigo(request):
    if request.method != "GET":
        return preserve_error_response(HttpResponseNotAllowed(["GET"]))

    codigo = request.GET.get("codigo", "").strip()
    try:
        lookup_values = barcode_lookup_values(codigo)
    except ValueError as error:
        return render(
            request,
            "producto/barcode_result.html",
            {"estado": "invalido", "mensaje": str(error), "codigo": codigo},
        )

    producto = (
        Producto.objects.filter(codigo_barras__in=lookup_values)
        .select_related("categoria")
        .first()
    )
    if producto is None:
        return render(
            request,
            "producto/barcode_result.html",
            {
                "estado": "no_encontrado",
                "mensaje": "No hay un producto registrado con ese código.",
                "codigo": codigo,
            },
        )

    return render(
        request,
        "producto/barcode_result.html",
        {
            "estado": "encontrado",
            "mensaje": "Producto encontrado.",
            "codigo": codigo,
            "producto": producto,
        },
    )


@login_required
@administrador_requerido
def crear_producto(request):
    return _render_form(
        request,
        ProductoForm,
        "Agregar un Producto",
        "lista_productos",
        "producto/producto_form.html",
        barcode_reader=True,
        help_section="productos",
        help_titulo="productos",
    )


@login_required
@administrador_requerido
def editar_producto(request, pk):
    producto = get_object_or_404(Producto, pk=pk)
    return _render_form(
        request,
        ProductoForm,
        "Modificar datos de un Producto",
        "lista_productos",
        "producto/producto_form.html",
        instance=producto,
        barcode_reader=True,
        help_section="productos",
        help_titulo="productos",
    )


@login_required
@administrador_requerido
def cambiar_estado_producto(request, pk):
    producto = get_object_or_404(Producto, pk=pk)
    if request.method == "POST":
        nuevo_estado = request.POST.get("estado")
        if nuevo_estado not in {
            Producto.EstadoProducto.ACTIVO,
            Producto.EstadoProducto.INACTIVO,
        }:
            messages.error(request, "Selecciona un estado válido.")
            return redirect("lista_productos")

        valores_previos = snapshot_instance(producto)
        producto.estado = nuevo_estado
        with transaction.atomic():
            producto.save(update_fields=["estado"])
            valores_nuevos = snapshot_instance(producto)
            anteriores, nuevos = changed_values(
                valores_previos,
                valores_nuevos,
            )
            if anteriores:
                registrar_movimiento(
                    perfil=Perfil.objects.filter(
                        user=request.user
                    ).first(),
                    producto=producto,
                    operacion="PRE",
                    valores_previos=anteriores,
                    valores_nuevos=nuevos,
                    origen_tipo="PRODUCTO",
                    origen_id=producto.pk,
                )
        messages.success(
            request,
            f'Producto "{producto.nombre}" '
            f"{'activado' if nuevo_estado == Producto.EstadoProducto.ACTIVO else 'desactivado'}.",
        )
    return redirect("lista_productos")


@login_required
def lista_categorias(request):
    q = request.GET.get("q", "").strip()
    categorias = Categoria.objects.all().order_by("nombre")

    if q:
        categorias = categorias.filter(nombre__icontains=q)

    page_obj = Paginator(categorias, 20).get_page(request.GET.get("page"))

    return render(
        request,
        "categoria/categoria_list.html",
        {
            "categorias": page_obj,
            "page_obj": page_obj,
            "q": q,
        },
    )


@login_required
@administrador_requerido
def crear_categoria(request):
    return _render_form(
        request,
        CategoriaForm,
        "Categoría agregada",
        "lista_categorias",
        "categoria/categoria_form.html",
        help_section="categorias",
        help_titulo="categorías",
    )


@login_required
@administrador_requerido
def editar_categoria(request, pk):
    categoria = get_object_or_404(Categoria, pk=pk)
    return _render_form(
        request,
        CategoriaForm,
        "Categoría modificada",
        "lista_categorias",
        "categoria/categoria_form.html",
        instance=categoria,
        help_section="categorias",
        help_titulo="categorías",
    )


@login_required
@administrador_requerido
def eliminar_categoria(request, pk):
    categoria = get_object_or_404(Categoria, pk=pk)
    return _confirm_delete(
        request,
        categoria,
        "lista_categorias",
        "Categoría eliminada",
        "No se puede eliminar la categoría porque tiene productos asociados.",
    )


@login_required
def lista_lotes(request):
    q = request.GET.get("q", "").strip()
    lotes = (
        Lote.objects.select_related("producto", "proveedor")
        .all()
        .order_by("-fecha_ingreso", "-pk")
    )

    if q:
        estados = [
            codigo
            for codigo, etiqueta in Lote.EstadoLote.choices
            if q.lower() in etiqueta.lower() or etiqueta.lower() in q.lower()
        ]
        lotes = lotes.filter(
            Q(numero_lote__icontains=q)
            | Q(producto__nombre__icontains=q)
            | Q(producto__codigo_barras__icontains=q)
            | Q(proveedor__nombre_fantasia__icontains=q)
            | Q(proveedor__razon_social__icontains=q)
            | Q(proveedor__rut__icontains=q)
            | Q(estado__icontains=q)
            | Q(estado__in=estados)
        ).distinct()

    page_obj = Paginator(lotes, 20).get_page(request.GET.get("page"))

    return render(
        request,
        "lote/lote_list.html",
        {
            "lotes": page_obj,
            "page_obj": page_obj,
            "q": q,
        },
    )


@login_required
@administrador_requerido
def crear_lote(request):
    return _render_form(
        request,
        LoteForm,
        "Lote agregado",
        "lista_lotes",
        "lote/lote_form.html",
        help_section="lotes",
        help_titulo="lotes",
    )


@login_required
@administrador_requerido
def editar_lote(request, pk):
    lote = get_object_or_404(Lote, pk=pk)
    return _render_form(
        request,
        LoteForm,
        "Lote modificado",
        "lista_lotes",
        "lote/lote_form.html",
        instance=lote,
        help_section="lotes",
        help_titulo="lotes",
    )