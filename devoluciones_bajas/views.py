from datetime import date
from decimal import Decimal

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.http import JsonResponse
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import F, ProtectedError, Sum
from django.views.decorators.http import require_GET
from manejo_errores.middleware import preserve_error_response
from .models import ESTADO_LOTE_INACTIVO, Devolucion, Baja
from .forms import (
    AceptarDevolucionForm,
    DevolucionForms,
    BajaForms,
    detalles_devolucion_para_venta,
    etiqueta_venta_devolucion,
    ventas_disponibles_para_devolucion,
)
from usuarios.models import Perfil
from usuarios.decorators import administrador_requerido
from inventario.models import Lote, Producto
from inventario.services import registrar_movimiento, snapshot_instance
from ventas.models import Detalle_Venta, Venta
from django.contrib.auth.decorators import login_required

# Create your views here.

@login_required
@administrador_requerido(redirect_to='inicio')
def lista_devoluciones(request):
    devolucion = Paginator(
        Devolucion.objects.all().order_by('-pk'),
        10,
    ).get_page(request.GET.get('page'))
    return render(
        request,
        'devoluciones_bajas/devoluciones/devoluciones_list.html',
        {'object_list': devolucion, 'page_obj': devolucion},
    )

@login_required
@administrador_requerido(redirect_to='inicio')
def lista_bajas(request):
    baja = Paginator(
        Baja.objects.all().order_by('-pk'),
        10,
    ).get_page(request.GET.get('page'))
    return render(
        request,
        'devoluciones_bajas/bajas/bajas_list.html',
        {'object_list': baja, 'page_obj': baja},
    )

@login_required
@administrador_requerido(redirect_to='inicio')
@require_GET
def productos_de_venta_devolucion(request, venta_id):
    get_object_or_404(
        Venta.objects.filter(estado_registro='ACT'),
        pk=venta_id,
    )
    productos = [
        {
            'id': detalle.pk,
            'label': (
                f'{detalle.producto.nombre} '
                f'(lote {detalle.lote.numero_lote}, '
                f'compradas: {detalle.cantidad_unidades}, '
                f'disponibles para devolver: '
                f'{detalle.cantidad_disponible_devolucion})'
            ),
        }
        for detalle in detalles_devolucion_para_venta(venta_id)
    ]
    return JsonResponse({'productos': productos})


@login_required
@administrador_requerido(redirect_to='inicio')
@require_GET
def buscar_ventas_devolucion(request):
    ventas = ventas_disponibles_para_devolucion()
    fecha = request.GET.get('fecha', '').strip()
    nombre_producto = request.GET.get('producto', '').strip()

    if fecha:
        try:
            fecha = date.fromisoformat(fecha)
        except ValueError:
            return preserve_error_response(
                JsonResponse(
                    {'error': 'La fecha indicada no es válida.'},
                    status=400,
                )
            )
        ventas = ventas.filter(fecha_hora__date=fecha)

    if nombre_producto:
        ventas = ventas.filter(
            detalles__tipo_item='UNI',
            detalles__producto__tipo_venta=Producto.TipoVenta.UNIDAD,
            detalles__producto__nombre__icontains=nombre_producto,
        )

    resultados = []
    for venta in ventas:
        resultados.append(
            {
                'id': venta.pk,
                'label': etiqueta_venta_devolucion(venta),
            }
        )

    return JsonResponse({'ventas': resultados})


@login_required
@administrador_requerido(redirect_to='inicio')
def crear_devolucion(request):
    form = DevolucionForms(request.POST or None, request.FILES or None)
    if request.method == 'POST':
        if form.is_valid():
            motivo = form.cleaned_data['motivo']
            personalizado = form.cleaned_data['motivo_personalizado'].strip()

            if motivo == 'Otro':
                if not personalizado:
                    form.add_error(
                        'motivo_personalizado',
                        'Debe especificar el motivo personalizado.',
                    )
                else:
                    motivo = personalizado
            else:
                personalizado = ''
            if motivo != 'Otro' or personalizado:
                venta_seleccionada = form.cleaned_data['venta']
                detalle = form.cleaned_data['detalle_venta']
                cantidad = form.cleaned_data['cantidad']
                with transaction.atomic():
                    venta = Venta.objects.select_for_update().filter(
                        pk=venta_seleccionada.pk,
                        estado_registro='ACT',
                    ).first()
                    detalle = get_object_or_404(
                        Detalle_Venta.objects.select_for_update()
                        .select_related('producto', 'venta'),
                        pk=detalle.pk,
                    )
                    if not venta:
                        form.add_error(
                            'venta',
                            'La venta seleccionada ya no está disponible.',
                        )
                    elif detalle.venta_id != venta.pk:
                        form.add_error(
                            'detalle_venta',
                            'El producto seleccionado no pertenece a la venta elegida.',
                        )
                    elif (
                        detalle.tipo_item != 'UNI'
                        or detalle.producto.tipo_venta != Producto.TipoVenta.UNIDAD
                    ):
                        form.add_error(
                            'detalle_venta',
                            'Solo se pueden devolver productos vendidos por unidad.',
                        )
                    else:
                        ya_devuelta = (
                            Devolucion.objects.filter(detalle_venta=detalle)
                            .aggregate(total=Sum('cantidad'))['total']
                            or 0
                        )
                        if ya_devuelta + cantidad > detalle.cantidad_unidades:
                            form.add_error(
                                'cantidad',
                                'La cantidad total devuelta no puede superar la '
                                'cantidad comprada en este detalle de venta.',
                            )
                        else:
                            devolucion = form.save(commit=False)
                            devolucion.detalle_venta = detalle
                            devolucion.venta = detalle.venta
                            devolucion.producto = detalle.producto
                            devolucion.motivo = motivo
                            devolucion.estado = Devolucion.EstadoDevolucion.PENDIENTE
                            devolucion.save()
                            messages.success(
                                request,
                                'Devolución creada correctamente y quedó pendiente.',
                            )
                            return redirect('lista_devoluciones')
    return render(request, 'devoluciones_bajas/devoluciones/devoluciones_form.html', {'form': form, 'accion': 'Crear'})

@login_required
@administrador_requerido(redirect_to='inicio')
def crear_baja(request):
    form = BajaForms(request.POST or None, request.FILES or None)
    if request.method == 'POST':
        if form.is_valid():
            motivo = form.cleaned_data['motivo']
            personalizado = form.cleaned_data['motivo_personalizado'].strip()

            if motivo == 'Otro':
                if not personalizado:
                    form.add_error(
                        'motivo_personalizado',
                        'Debe especificar el motivo personalizado.',
                    )
                else:
                    motivo = personalizado
            else:
                personalizado = ''
            if motivo != 'Otro' or personalizado:
                with transaction.atomic():
                    lote = get_object_or_404(
                        Lote.objects.select_for_update().select_related('producto'),
                        pk=form.cleaned_data['lote'].pk,
                    )
                    if lote.estado == ESTADO_LOTE_INACTIVO:
                        form.add_error('lote', 'Este lote ya está dado de baja.')
                    else:
                        valores_previos = snapshot_instance(lote)
                        lote.estado = ESTADO_LOTE_INACTIVO
                        lote.save(update_fields=['estado'])
                        valores_nuevos = snapshot_instance(lote)
                        baja = form.save(commit=False)
                        baja.lote = lote
                        baja.producto = lote.producto
                        baja.motivo = motivo
                        baja.save()
                        perfil = Perfil.objects.filter(user=request.user).first()
                        registrar_movimiento(
                            perfil=perfil,
                            producto=lote.producto,
                            lote=lote,
                            operacion='LST',
                            cantidad=lote.cantidad_disponible,
                            valores_previos=valores_previos,
                            valores_nuevos=valores_nuevos,
                            origen_tipo='BAJA',
                            origen_id=baja.pk,
                        )
                        messages.success(
                            request,
                            'El lote fue dado de baja y quedó registrado.',
                        )
                        return redirect('lista_bajas')
    return render(request, 'devoluciones_bajas/bajas/bajas_form.html', {'form': form, 'accion': 'Crear'})


@login_required
@administrador_requerido(redirect_to='inicio')
def aceptar_devolucion(request, pk):
    devolucion = get_object_or_404(
        Devolucion.objects.select_related('detalle_venta', 'producto', 'venta'),
        pk=pk,
    )
    form = AceptarDevolucionForm(
        request.POST or None,
        devolucion=devolucion,
    )
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            venta = get_object_or_404(
                Venta.objects.select_for_update(),
                pk=devolucion.venta_id,
            )
            devolucion = get_object_or_404(
                Devolucion.objects.select_for_update().select_related(
                    'detalle_venta',
                    'producto',
                ),
                pk=pk,
            )
            if devolucion.estado != Devolucion.EstadoDevolucion.PENDIENTE:
                messages.error(request, 'Esta devolución ya fue procesada.')
                return redirect('lista_devoluciones')
            if (
                not devolucion.detalle_venta_id
                or devolucion.detalle_venta.venta_id != venta.pk
                or devolucion.producto.tipo_venta != Producto.TipoVenta.UNIDAD
                or devolucion.detalle_venta.tipo_item != 'UNI'
            ):
                messages.error(
                    request,
                    'La devolución no corresponde a un producto válido de esa venta.',
                )
                return redirect('lista_devoluciones')

            devoluciones_venta = Devolucion.objects.filter(
                detalle_venta=devolucion.detalle_venta
            ).aggregate(total=Sum('cantidad'))['total'] or 0
            if devoluciones_venta > devolucion.detalle_venta.cantidad_unidades:
                form.add_error(
                    None,
                    'La cantidad devuelta supera la cantidad comprada.',
                )
            monto_devolucion = (
                devolucion.cantidad * devolucion.detalle_venta.precio_unitario
            )
            if monto_devolucion > venta.total_venta:
                form.add_error(
                    None,
                    'El monto de la devolución supera el total vigente de la venta.',
                )

            lote = None
            cantidad_restituir = 0
            if form.cleaned_data.get('restituir_stock'):
                lote = form.cleaned_data['lote']
                cantidad_restituir = form.cleaned_data['cantidad']
                lote = get_object_or_404(
                    Lote.objects.select_for_update(),
                    pk=lote.pk,
                )
                espacio_disponible = (
                    lote.cantidad_inicial - lote.cantidad_disponible
                )
                if lote.producto_id != devolucion.producto_id:
                    form.add_error(
                        'lote',
                        'El lote debe pertenecer al producto devuelto.',
                    )
                if (
                    cantidad_restituir > devolucion.cantidad
                    or cantidad_restituir > espacio_disponible
                ):
                    form.add_error(
                        'cantidad',
                        'La cantidad debe caber en el lote y no superar las unidades '
                        'devueltas.',
                    )

            if form.errors:
                return render(
                    request,
                    'devoluciones_bajas/devoluciones/devoluciones_aceptar.html',
                    {'form': form, 'object': devolucion},
                )

            venta.total_venta -= monto_devolucion
            venta.save(update_fields=['total_venta'])
            if lote is not None:
                valores_previos = snapshot_instance(lote)
                nuevo_estado = (
                    Lote.EstadoLote.APROBADO
                    if lote.estado == Lote.EstadoLote.AGOTADO
                    else lote.estado
                )
                cantidad_nueva = (
                    Decimal(lote.cantidad_disponible)
                    + Decimal(cantidad_restituir)
                )
                Lote.objects.filter(pk=lote.pk).update(
                    cantidad_disponible=F('cantidad_disponible')
                    + cantidad_restituir,
                    estado=nuevo_estado,
                )
                valores_nuevos = dict(valores_previos)
                valores_nuevos.update(
                    cantidad_disponible=format(cantidad_nueva, 'f'),
                    estado=nuevo_estado,
                )
                perfil = Perfil.objects.filter(user=request.user).first()
                registrar_movimiento(
                    perfil=perfil,
                    producto=devolucion.producto,
                    lote=lote,
                    operacion='DEV',
                    cantidad=cantidad_restituir,
                    valores_previos=valores_previos,
                    valores_nuevos=valores_nuevos,
                    origen_tipo='DEVOLUCION',
                    origen_id=devolucion.pk,
                )
                devolucion.lote_restitucion = lote
                devolucion.cantidad_restituida = cantidad_restituir
            devolucion.estado = Devolucion.EstadoDevolucion.ACEPTADA
            devolucion.save(
                update_fields=[
                    'estado',
                    'lote_restitucion',
                    'cantidad_restituida',
                ]
            )
        messages.success(
            request,
            f'Devolución aceptada. Se descontaron ${monto_devolucion} de la venta.',
        )
        return redirect('lista_devoluciones')

    return render(
        request,
        'devoluciones_bajas/devoluciones/devoluciones_aceptar.html',
        {'form': form, 'object': devolucion},
    )

@login_required
@administrador_requerido(redirect_to='inicio')
def detalle_devolucion(request, pk):
    devolucion = get_object_or_404(Devolucion,pk=pk)
    return render(request, 'devoluciones_bajas/devoluciones/devoluciones_detail.html', {'object': devolucion})

@login_required
@administrador_requerido(redirect_to='inicio')
def detalle_baja(request, pk):
    baja = get_object_or_404(Baja, pk=pk)
    return render(request, 'devoluciones_bajas/bajas/bajas_detail.html', {'object': baja})

@login_required 
@administrador_requerido(redirect_to='inicio')
def eliminar_devolucion(request, pk):
    devolucion = get_object_or_404(Devolucion, pk=pk)

    if devolucion.estado == Devolucion.EstadoDevolucion.ACEPTADA:
        messages.error(
            request,
            'No se puede eliminar una devolución aceptada porque ya modificó '
            'el total de la venta.',
        )
        return redirect('detalle_devolucion', pk=pk)

    if request.method == 'POST':
        try:
            devolucion.delete()
            messages.success(request, 'Devolución eliminada correctamente.')
            return redirect('lista_devoluciones')
        except ProtectedError:
            messages.error(request, 'No se puede eliminar la devolución porque está asociada a otros registros.')
    return render(request, 'devoluciones_bajas/devoluciones/devoluciones_delete.html', {'object': devolucion})

@login_required
@administrador_requerido(redirect_to='inicio')
def eliminar_baja(request,pk):
    baja = get_object_or_404(Baja, pk=pk)

    if request.method == 'POST':
        try:
            baja.delete()
            messages.success(request, 'Baja de producto eliminada correctamente.')
            return redirect('lista_bajas')
        except ProtectedError:
            messages.error(request, 'No se puede eliminar la baja porque está asociada a otros registros.')
            return redirect('detalle_baja', pk=pk)
    return render(request, 'devoluciones_bajas/bajas/bajas_delete.html', {'object': baja})