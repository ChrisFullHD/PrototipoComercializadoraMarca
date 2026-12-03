from datetime import date
from decimal import Decimal, InvalidOperation
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.db.models import Q, Sum, F
from django.utils import timezone
from inventario.models import Producto_Unitario, Instancia_Producto_Peso
from usuarios.models import Perfil
from .models import Venta, Detalle_Venta, VentaFiada
from .forms import AnularVentaFiadaForm, RegistroVentaFiadaForm, VentaFiadaForm


class _StockInsuficiente(Exception):
    pass


def _calcular_saldo_fiado(venta_fiada):
    saldo = int(venta_fiada.monto_fiado) - int(venta_fiada.abono_inicial)
    return saldo if saldo > 0 else 0


def _restaurar_stock_venta(venta):
    for detalle in venta.detalles.all():
        if detalle.tipo_item == 'UNI':
            Producto_Unitario.objects.filter(pk=detalle.producto_id).update(
                unidades_stock=F('unidades_stock') + detalle.cantidad_unidades
            )
        elif detalle.tipo_item == 'PES' and detalle.instancia_peso_id is not None:
            Instancia_Producto_Peso.objects.filter(pk=detalle.instancia_peso_id).update(
                cantidad_kg=F('cantidad_kg') + detalle.cantidad_kg
            )


@login_required
def lista_ventas(request):
    q = request.GET.get('q', '').strip()
    ventas = Venta.objects.select_related('usuario').prefetch_related('detalles__producto').order_by('-fecha_hora')

    if q:
        medios_pago_coincidentes = [
            codigo
            for codigo, etiqueta in Venta.MEDIO_PAGO
            if q.lower() in etiqueta.lower() or etiqueta.lower() in q.lower()
        ]
        ventas = ventas.filter(
            Q(id__icontains=q)
            | Q(medio_pago__icontains=q)
            | Q(medio_pago__in=medios_pago_coincidentes)
            | Q(usuario__username__icontains=q)
            | Q(detalles__producto__nombre__icontains=q)
            | Q(detalles__producto__codigo_barras__icontains=q)
        ).distinct()

    total_recaudado = ventas.filter(estado_registro='ACT').aggregate(
        total=Sum('total_venta')
    )['total'] or 0
    return render(
        request,
        'ventas/venta_list.html',
        {
            'ventas': ventas,
            'q': q,
            'total_recaudado': total_recaudado,
        },
    )


@login_required
def detalle_venta(request, pk):
    venta = get_object_or_404(
        Venta.objects.select_related('usuario').prefetch_related('detalles__producto', 'detalles__instancia_peso'),
        pk=pk,
    )
    return render(request, 'ventas/venta_detail.html', {'venta': venta})


@login_required
def registrar_venta(request):
    fecha_minima_vencimiento = timezone.localdate()
    productos_unidad = Producto_Unitario.objects.filter(unidades_stock__gt=0).order_by('nombre')
    instancias_peso = (
        Instancia_Producto_Peso.objects.select_related('producto', 'lote')
        .filter(cantidad_kg__gt=0)
        .order_by('producto__nombre', 'lote__fecha_vencimiento')
    )

    if request.method == 'POST':
        medio_pago = request.POST.get('medio_pago', 'EFE')
        medios_pago_validos = {codigo for codigo, _ in Venta.MEDIO_PAGO}
        if medio_pago not in medios_pago_validos:
            messages.error(request, 'Selecciona un medio de pago válido.')
            return redirect('registrar_venta')

        es_fiado = (medio_pago == 'FIA')

        fiado_form = None
        cliente_nombre = ''
        cliente_telefono = ''
        detalle_fiado = ''
        fecha_vencimiento = None
        abono_inicial = Decimal('0')

        if es_fiado:
            fiado_form = RegistroVentaFiadaForm(request.POST)
            if not fiado_form.is_valid():
                cantidades_unidad = dict(zip(
                    request.POST.getlist('producto_unidad_id'),
                    request.POST.getlist('cantidad_unidad'),
                ))
                cantidades_peso = dict(zip(
                    request.POST.getlist('instancia_peso_id'),
                    request.POST.getlist('cantidad_kg'),
                ))
                for producto in productos_unidad:
                    producto.cantidad_seleccionada = cantidades_unidad.get(
                        str(producto.pk),
                        '0',
                    )
                for instancia in instancias_peso:
                    instancia.cantidad_seleccionada = cantidades_peso.get(
                        str(instancia.pk),
                        '0',
                    )

                return render(
                    request,
                    'ventas/venta_form.html',
                    {
                        'productos_unidad': productos_unidad,
                        'instancias_peso': instancias_peso,
                        'medios_pago': Venta.MEDIO_PAGO,
                        'fecha_minima_vencimiento': fecha_minima_vencimiento,
                        'fiado_form': fiado_form,
                        'cliente_nombre': request.POST.get('cliente_nombre', ''),
                        'cliente_telefono': request.POST.get('cliente_telefono', ''),
                        'abono_inicial': request.POST.get('abono_inicial', '0'),
                        'fecha_vencimiento': request.POST.get('fecha_vencimiento', ''),
                        'detalle_fiado': request.POST.get('detalle_fiado', ''),
                        'medio_pago_seleccionado': medio_pago,
                    },
                )

            cliente_nombre = fiado_form.cleaned_data['cliente_nombre']
            cliente_telefono = fiado_form.cleaned_data['cliente_telefono']
            detalle_fiado = fiado_form.cleaned_data['detalle_fiado']
            fecha_vencimiento = fiado_form.cleaned_data['fecha_vencimiento']
            abono_inicial = Decimal(fiado_form.cleaned_data['abono_inicial'])

        items_data = []
        total_venta = 0

        # Procesar productos por unidad enviados desde el formulario
        producto_ids = request.POST.getlist('producto_unidad_id')
        cantidades_unidad = request.POST.getlist('cantidad_unidad')

        for prod_id, cant_str in zip(producto_ids, cantidades_unidad):
            if not prod_id or not cant_str:
                continue
            try:
                cantidad = int(cant_str)
            except ValueError:
                messages.error(request, 'La cantidad en unidades debe ser un número entero válido.')
                return redirect('registrar_venta')

            if cantidad <= 0:
                continue

            producto = get_object_or_404(Producto_Unitario, pk=prod_id)
            subtotal = int(producto.precio_venta_unidad * cantidad)
            total_venta += subtotal
            items_data.append({
                'tipo_item': 'UNI',
                'producto': producto,
                'instancia_peso': None,
                'cantidad_unidades': cantidad,
                'cantidad_kg': Decimal('0.0000'),
                'precio_unitario': producto.precio_venta_unidad,
                'subtotal': subtotal,
            })

        # Procesar productos por peso enviados desde el formulario
        instancia_ids = request.POST.getlist('instancia_peso_id')
        cantidades_kg = request.POST.getlist('cantidad_kg')

        for inst_id, kg_str in zip(instancia_ids, cantidades_kg):
            if not inst_id or not kg_str:
                continue
            try:
                kg = Decimal(kg_str.replace(',', '.'))
            except (InvalidOperation, ValueError):
                messages.error(request, 'El peso ingresado no es válido.')
                return redirect('registrar_venta')

            if not kg.is_finite():
                messages.error(request, 'El peso ingresado no es válido.')
                return redirect('registrar_venta')

            if kg <= Decimal('0'):
                continue

            instancia = get_object_or_404(
                Instancia_Producto_Peso.objects.select_related('producto'),
                pk=inst_id,
            )
            subtotal = int(round(Decimal(instancia.precio_kg) * kg))
            total_venta += subtotal
            items_data.append({
                'tipo_item': 'PES',
                'producto': instancia.producto,
                'instancia_peso': instancia,
                'cantidad_unidades': 0,
                'cantidad_kg': kg,
                'precio_unitario': instancia.precio_kg,
                'subtotal': subtotal,
            })

        if not items_data:
            messages.error(request, 'Debes agregar al menos un producto con cantidad válida para registrar la venta.')
            return redirect('registrar_venta')

        try:
            with transaction.atomic():
                venta = Venta.objects.create(
                    usuario=request.user,
                    medio_pago=medio_pago,
                    total_venta=total_venta,
                )

                for item in items_data:
                    if item['tipo_item'] == 'UNI':
                        stock_actualizado = Producto_Unitario.objects.filter(
                            pk=item['producto'].pk,
                            unidades_stock__gte=item['cantidad_unidades'],
                        ).update(
                            unidades_stock=F('unidades_stock') - item['cantidad_unidades']
                        )
                    else:
                        stock_actualizado = Instancia_Producto_Peso.objects.filter(
                            pk=item['instancia_peso'].pk,
                            cantidad_kg__gte=item['cantidad_kg'],
                        ).update(
                            cantidad_kg=F('cantidad_kg') - item['cantidad_kg']
                        )

                    if stock_actualizado != 1:
                        raise _StockInsuficiente

                    Detalle_Venta.objects.create(
                        venta=venta,
                        producto=item['producto'],
                        instancia_peso=item['instancia_peso'],
                        tipo_item=item['tipo_item'],
                        cantidad_unidades=item['cantidad_unidades'],
                        cantidad_kg=item['cantidad_kg'],
                        precio_unitario=item['precio_unitario'],
                        subtotal=item['subtotal'],
                    )

                if es_fiado:
                    monto_total = Decimal(str(venta.total_venta))
                    abono_aplicado = min(abono_inicial, monto_total)
                    if abono_aplicado < 0:
                        abono_aplicado = Decimal('0')

                    if abono_aplicado >= monto_total and monto_total > 0:
                        estado_fiado = 'PAG'
                    elif abono_aplicado > 0:
                        estado_fiado = 'PAR'
                    else:
                        estado_fiado = 'PEN'

                    VentaFiada.objects.create(
                        venta=venta,
                        fecha_venta=date.today(),
                        cliente_nombre=cliente_nombre,
                        cliente_telefono=cliente_telefono,
                        monto_fiado=monto_total,
                        abono_inicial=abono_aplicado,
                        fecha_vencimiento=fecha_vencimiento,
                        estado=estado_fiado,
                        detalle=detalle_fiado,
                        usuario=request.user,
                    )
        except _StockInsuficiente:
            messages.error(request, 'Stock insuficiente')
            return redirect('registrar_venta')

        messages.success(request, f'Venta #{venta.id} registrada correctamente por ${venta.total_venta}.')
        return redirect('detalle_venta', pk=venta.id)

    return render(
        request,
        'ventas/venta_form.html',
        {
            'productos_unidad': productos_unidad,
            'instancias_peso': instancias_peso,
            'medios_pago': Venta.MEDIO_PAGO,
            'fecha_minima_vencimiento': fecha_minima_vencimiento,
        },
    )


@login_required
def lista_ventas_fiadas(request):
    q = request.GET.get('q', '').strip()
    fiadas = VentaFiada.objects.select_related('usuario', 'venta').order_by('-fecha_venta', '-id')

    if q:
        filtros = Q(cliente_nombre__icontains=q) | Q(cliente_telefono__icontains=q)
        if q.isdigit():
            filtros |= Q(id=int(q))
        fiadas = fiadas.filter(filtros)

    fiadas_con_saldo = []
    total_pendiente = 0
    ventas_por_cobrar = 0
    clientes_deudores = set()

    for f in fiadas:
        saldo = _calcular_saldo_fiado(f)
        fiadas_con_saldo.append({
            'obj': f,
            'saldo_pendiente': saldo,
        })
        if f.estado_registro == 'ACT' and f.estado != 'PAG' and saldo > 0:
            total_pendiente += saldo
            ventas_por_cobrar += 1
            clientes_deudores.add(f.cliente_nombre.strip().lower())

    return render(
        request,
        'ventas/venta_fiada_list.html',
        {
            'fiadas_con_saldo': fiadas_con_saldo,
            'q': q,
            'total_pendiente': total_pendiente,
            'ventas_por_cobrar': ventas_por_cobrar,
            'clientes_deudores_count': len(clientes_deudores),
        },
    )


@login_required
def editar_venta_fiada(request, pk):
    perfil = get_object_or_404(Perfil, user=request.user)
    if perfil.rol.nombre != 'Administrador':
        messages.error(request, 'No tienes permisos para acceder a esta página.')
        return redirect('lista_ventas_fiadas')

    if request.method == 'POST':
        with transaction.atomic():
            fiada = get_object_or_404(
                VentaFiada.objects.select_for_update(),
                pk=pk,
            )
            if fiada.estado_registro == 'ANU':
                messages.error(request, 'No se puede modificar una venta fiada anulada.')
                return redirect('detalle_venta_fiada', pk=fiada.pk)

            form = VentaFiadaForm(request.POST, instance=fiada)
            if form.is_valid():
                fiada_editada = form.save(commit=False)
                fiada_editada.abono_inicial += form.cleaned_data['abono_hoy'] or 0
                if fiada_editada.abono_inicial >= fiada_editada.monto_fiado:
                    fiada_editada.estado = 'PAG'
                elif fiada_editada.abono_inicial > 0:
                    fiada_editada.estado = 'PAR'
                else:
                    fiada_editada.estado = 'PEN'
                fiada_editada.save()
                messages.success(request, 'Venta fiada actualizada correctamente.')
                return redirect('lista_ventas_fiadas')
    else:
        fiada = get_object_or_404(VentaFiada, pk=pk)
        if fiada.estado_registro == 'ANU':
            messages.error(request, 'No se puede modificar una venta fiada anulada.')
            return redirect('detalle_venta_fiada', pk=fiada.pk)
        form = VentaFiadaForm(instance=fiada)

    saldo_pendiente = _calcular_saldo_fiado(fiada)
    return render(
        request,
        'ventas/venta_fiada_form.html',
        {
            'form': form,
            'accion': 'Editar',
            'fiada': fiada,
            'saldo_pendiente': saldo_pendiente,
        },
    )


@login_required
def detalle_venta_fiada(request, pk):
    fiada = get_object_or_404(VentaFiada.objects.select_related('usuario', 'venta'), pk=pk)
    saldo_pendiente = _calcular_saldo_fiado(fiada)
    return render(
        request,
        'ventas/venta_fiada_detail.html',
        {'obj': fiada, 'saldo_pendiente': saldo_pendiente},
    )


@login_required
def anular_venta(request, pk):
    perfil = get_object_or_404(Perfil, user=request.user)
    if perfil.rol.nombre != 'Administrador':
        messages.error(request, 'No tienes permisos para acceder a esta página.')
        return redirect('lista_ventas')

    if request.method == 'POST':
        venta_cancelada = False
        fiada_asociada_id = None
        with transaction.atomic():
            venta = get_object_or_404(
                Venta.objects.select_for_update().prefetch_related(
                    'detalles__producto',
                    'detalles__instancia_peso',
                ),
                pk=pk,
            )
            if venta.estado_registro == 'ANU':
                messages.info(request, f'La venta #{pk} ya estaba anulada.')
            else:
                fiada_asociada_id = VentaFiada.objects.filter(
                    venta_id=venta.pk
                ).values_list('pk', flat=True).first()
                if fiada_asociada_id is None:
                    _restaurar_stock_venta(venta)
                    venta.estado_registro = 'ANU'
                    venta.anulada_por = request.user
                    venta.fecha_anulacion = timezone.now()
                    venta.save(update_fields=[
                        'estado_registro',
                        'anulada_por',
                        'fecha_anulacion',
                    ])
                    venta_cancelada = True

        if fiada_asociada_id is not None:
            messages.error(
                request,
                'Esta venta está asociada a un fiado. Anúlalo desde ventas fiadas para registrar el motivo.',
            )
            return redirect('detalle_venta_fiada', pk=fiada_asociada_id)

        if not venta_cancelada:
            return redirect('detalle_venta', pk=pk)

        messages.success(request, f'Venta #{pk} anulada y stock actualizado correctamente.')
        return redirect('lista_ventas')

    venta = get_object_or_404(
        Venta.objects.prefetch_related('detalles__producto', 'detalles__instancia_peso'),
        pk=pk,
    )
    if venta.estado_registro == 'ANU':
        messages.info(request, f'La venta #{pk} ya está anulada.')
        return redirect('detalle_venta', pk=pk)
    if VentaFiada.objects.filter(venta_id=venta.pk).exists():
        fiada = VentaFiada.objects.get(venta_id=venta.pk)
        messages.error(
            request,
            'Esta venta está asociada a un fiado. Anúlalo desde ventas fiadas para registrar el motivo.',
        )
        return redirect('detalle_venta_fiada', pk=fiada.pk)

    return render(request, 'ventas/venta_anular.html', {'obj': venta})


@login_required
def anular_venta_fiada(request, pk):
    perfil = get_object_or_404(Perfil, user=request.user)
    if perfil.rol.nombre != 'Administrador':
        messages.error(request, 'No tienes permisos para acceder a esta página.')
        return redirect('lista_ventas_fiadas')

    fiada = get_object_or_404(VentaFiada, pk=pk)
    if fiada.estado_registro == 'ANU':
        messages.info(request, f'La venta fiada #{pk} ya está anulada.')
        return redirect('detalle_venta_fiada', pk=pk)

    form = AnularVentaFiadaForm(
        request.POST if request.method == 'POST' else None
    )
    if request.method == 'POST':
        if form.is_valid():
            fiada_anulada = False
            with transaction.atomic():
                fiada = get_object_or_404(
                    VentaFiada.objects.select_for_update(),
                    pk=pk,
                )
                if fiada.estado_registro == 'ANU':
                    messages.info(request, f'La venta fiada #{pk} ya estaba anulada.')
                else:
                    if fiada.venta_id is not None:
                        venta = get_object_or_404(
                            Venta.objects.select_for_update().prefetch_related(
                                'detalles__producto',
                                'detalles__instancia_peso',
                            ),
                            pk=fiada.venta_id,
                        )
                        if venta.estado_registro != 'ANU':
                            _restaurar_stock_venta(venta)
                            venta.estado_registro = 'ANU'
                            venta.anulada_por = request.user
                            venta.fecha_anulacion = timezone.now()
                            venta.save(update_fields=[
                                'estado_registro',
                                'anulada_por',
                                'fecha_anulacion',
                            ])

                    fiada.estado_registro = 'ANU'
                    fiada.anulada_por = request.user
                    fiada.fecha_anulacion = timezone.now()
                    fiada.motivo_anulacion = form.cleaned_data['motivo_anulacion']
                    fiada.save(update_fields=[
                        'estado_registro',
                        'anulada_por',
                        'fecha_anulacion',
                        'motivo_anulacion',
                    ])
                    fiada_anulada = True

            if fiada_anulada:
                messages.success(request, f'Venta fiada #{pk} anulada correctamente.')
                return redirect('lista_ventas_fiadas')
            return redirect('detalle_venta_fiada', pk=pk)

    return render(
        request,
        'ventas/venta_fiada_anular.html',
        {'obj': fiada, 'form': form},
    )