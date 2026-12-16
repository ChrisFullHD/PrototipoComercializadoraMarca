from decimal import Decimal, InvalidOperation, ROUND_DOWN, ROUND_HALF_UP
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.db.models import F, Q, Sum
from django.utils import timezone
from inventario.models import Lote, Producto
from inventario.services import registrar_movimiento, snapshot_instance
from notificaciones.services import sincronizar_stock_producto
from usuarios.models import Perfil
from .models import Venta, Detalle_Venta, VentaFiada
from .forms import AnularVentaFiadaForm, RegistroVentaFiadaForm, VentaFiadaForm


class _StockInsuficiente(Exception):
    pass


class _DatosVentaInvalidos(Exception):
    pass


def _es_administrador(user):
    return Perfil.objects.filter(
        user=user,
        rol__nombre='Administrador',
    ).exists()


def _calcular_saldo_fiado(venta_fiada):
    saldo = int(venta_fiada.monto_fiado) - int(venta_fiada.abono_inicial)
    return saldo if saldo > 0 else 0


def _calcular_ajuste_redondeo(total, medio_pago):
    if medio_pago != 'EFE':
        return 0

    resto = total % 10
    if resto <= 5:
        return -resto
    return 10 - resto


def _restaurar_stock_venta(venta, perfil):
    productos_afectados = {}
    for detalle in venta.detalles.select_related('producto'):
        lote = Lote.objects.select_for_update().get(pk=detalle.lote_id)
        valores_previos = snapshot_instance(lote)
        cantidad = (
            Decimal(detalle.cantidad_unidades)
            if detalle.tipo_item == 'UNI'
            else detalle.cantidad_kg
        )
        nuevo_estado = (
            Lote.EstadoLote.APROBADO
            if lote.estado == Lote.EstadoLote.AGOTADO
            else lote.estado
        )
        cantidad_nueva = Decimal(lote.cantidad_disponible) + cantidad
        Lote.objects.filter(pk=lote.pk).update(
            cantidad_disponible=F('cantidad_disponible') + cantidad,
            estado=nuevo_estado,
        )
        valores_nuevos = dict(valores_previos)
        valores_nuevos.update(
            cantidad_disponible=format(cantidad_nueva, 'f'),
            estado=nuevo_estado,
        )
        registrar_movimiento(
            perfil=perfil,
            producto=detalle.producto,
            lote=lote,
            operacion='VAN',
            cantidad=cantidad,
            valores_previos=valores_previos,
            valores_nuevos=valores_nuevos,
            origen_tipo='VENTA',
            origen_id=venta.pk,
        )
        productos_afectados[detalle.producto_id] = detalle.producto

    for producto in productos_afectados.values():
        sincronizar_stock_producto(producto)


def _productos_disponibles():
    hoy = timezone.localdate()
    lotes_vendibles = (
        Q(lotes__estado=Lote.EstadoLote.APROBADO)
        & Q(lotes__cantidad_disponible__gt=0)
        & (
            Q(lotes__fecha_vencimiento__isnull=True)
            | Q(lotes__fecha_vencimiento__gte=hoy)
        )
    )
    return (
        Producto.objects.filter(estado=Producto.EstadoProducto.ACTIVO)
        .annotate(
            stock_disponible=Sum(
                'lotes__cantidad_disponible',
                filter=lotes_vendibles,
            )
        )
        .filter(stock_disponible__gt=0)
        .order_by('nombre')
    )


def _contexto_formulario_venta(request, fiado_form=None):
    productos = list(_productos_disponibles())
    cantidades_unidad = dict(zip(
        request.POST.getlist('producto_unidad_id'),
        request.POST.getlist('cantidad_unidad'),
    )) if request.method == 'POST' else {}
    cantidades_peso = dict(zip(
        request.POST.getlist('producto_peso_id'),
        request.POST.getlist('cantidad_kg'),
    )) if request.method == 'POST' else {}

    productos_unidad = [
        producto for producto in productos
        if producto.tipo_venta == Producto.TipoVenta.UNIDAD
    ]
    productos_peso = [
        producto for producto in productos
        if producto.tipo_venta == Producto.TipoVenta.PESO
    ]
    for producto in productos_unidad:
        producto.cantidad_seleccionada = cantidades_unidad.get(
            str(producto.pk),
            '0',
        )
    for producto in productos_peso:
        producto.cantidad_seleccionada = cantidades_peso.get(
            str(producto.pk),
            '0',
        )

    contexto = {
        'productos_unidad': productos_unidad,
        'productos_peso': productos_peso,
        'medios_pago': (
            Venta.MEDIO_PAGO
            if _es_administrador(request.user)
            else tuple(
                (codigo, etiqueta)
                for codigo, etiqueta in Venta.MEDIO_PAGO
                if codigo != 'FIA'
            )
        ),
        'fecha_minima_vencimiento': timezone.localdate(),
    }
    if fiado_form is not None:
        contexto.update({
            'fiado_form': fiado_form,
            'cliente_nombre': request.POST.get('cliente_nombre', ''),
            'cliente_telefono': request.POST.get('cliente_telefono', ''),
            'abono_inicial': request.POST.get('abono_inicial', '0'),
            'fecha_vencimiento': request.POST.get('fecha_vencimiento', ''),
            'detalle_fiado': request.POST.get('detalle_fiado', ''),
            'medio_pago_seleccionado': request.POST.get('medio_pago', 'EFE'),
        })
    return contexto


def _leer_cantidades_producto(post_data, campo_ids, campo_cantidades, tipo_item):
    ids = post_data.getlist(campo_ids)
    cantidades = post_data.getlist(campo_cantidades)
    if len(ids) != len(cantidades):
        raise _DatosVentaInvalidos(
            'No se pudieron leer correctamente los productos seleccionados.'
        )

    seleccionados = {}
    for producto_id, cantidad_texto in zip(ids, cantidades):
        if not producto_id and not cantidad_texto:
            continue
        if not producto_id:
            raise _DatosVentaInvalidos('Falta identificar un producto seleccionado.')
        try:
            producto_pk = int(producto_id)
        except (TypeError, ValueError):
            raise _DatosVentaInvalidos('Uno de los productos seleccionados no es válido.')

        if not cantidad_texto:
            continue
        try:
            cantidad = (
                Decimal(int(cantidad_texto))
                if tipo_item == 'UNI'
                else Decimal(cantidad_texto.replace(',', '.'))
            )
        except (InvalidOperation, TypeError, ValueError):
            mensaje = (
                'La cantidad en unidades debe ser un número entero válido.'
                if tipo_item == 'UNI'
                else 'El peso ingresado no es válido.'
            )
            raise _DatosVentaInvalidos(mensaje)

        if not cantidad.is_finite() or cantidad < 0:
            raise _DatosVentaInvalidos('La cantidad debe ser un número válido no negativo.')
        if tipo_item == 'PES' and cantidad != cantidad.quantize(Decimal('0.0001')):
            raise _DatosVentaInvalidos(
                'El peso no puede tener más de cuatro decimales.'
            )
        if cantidad == 0:
            continue
        seleccionados[producto_pk] = (
            seleccionados.get(producto_pk, Decimal('0')) + cantidad
        )
    return seleccionados


def _obtener_lotes_para_venta(producto):
    lotes = Lote.objects.select_for_update().filter(
        producto=producto,
        estado=Lote.EstadoLote.APROBADO,
        cantidad_disponible__gt=0,
    ).filter(
        Q(fecha_vencimiento__isnull=True)
        | Q(fecha_vencimiento__gte=timezone.localdate())
    )
    if producto.tipo_conservacion == Producto.TipoConservacion.PERECEDERO:
        return lotes.order_by(
            F('fecha_vencimiento').asc(nulls_last=True),
            'fecha_ingreso',
            'pk',
        )
    return lotes.order_by('fecha_ingreso', 'pk')


def _registrar_detalles_y_descontar_stock(venta, producto, tipo_item, cantidad, precio, perfil):
    subtotal_total = int(
        (Decimal(precio) * cantidad).quantize(
            Decimal('1'),
            rounding=ROUND_HALF_UP,
        )
    )
    lotes_y_cantidades = []
    restante = cantidad

    for lote in _obtener_lotes_para_venta(producto):
        if restante <= 0:
            break
        disponible = Decimal(lote.cantidad_disponible)
        cantidad_lote = min(restante, disponible)
        actualizacion = {
            'cantidad_disponible': F('cantidad_disponible') - cantidad_lote,
        }
        if cantidad_lote == disponible:
            actualizacion['estado'] = Lote.EstadoLote.AGOTADO
        stock_actualizado = Lote.objects.filter(
            pk=lote.pk,
            estado=Lote.EstadoLote.APROBADO,
            cantidad_disponible__gte=cantidad_lote,
        ).update(**actualizacion)
        if stock_actualizado != 1:
            raise _StockInsuficiente
        lotes_y_cantidades.append((lote, cantidad_lote))
        restante -= cantidad_lote

    if restante > 0:
        raise _StockInsuficiente

    subtotal_restante = subtotal_total
    for indice, (lote, cantidad_lote) in enumerate(lotes_y_cantidades):
        if indice == len(lotes_y_cantidades) - 1:
            subtotal = subtotal_restante
        else:
            subtotal = int(
                (
                    Decimal(subtotal_total)
                    * cantidad_lote
                    / cantidad
                ).quantize(Decimal('1'), rounding=ROUND_DOWN)
            )
            subtotal_restante -= subtotal

        detalle = Detalle_Venta.objects.create(
            venta=venta,
            producto=producto,
            lote=lote,
            tipo_item=tipo_item,
            cantidad_unidades=(
                int(cantidad_lote) if tipo_item == 'UNI' else 0
            ),
            cantidad_kg=(
                cantidad_lote if tipo_item == 'PES' else Decimal('0.0000')
            ),
            precio_unitario=precio,
            subtotal=subtotal,
        )
        cantidad_anterior = Decimal(lote.cantidad_disponible)
        cantidad_nueva = cantidad_anterior - cantidad_lote
        valores_previos = snapshot_instance(lote)
        valores_nuevos = dict(valores_previos)
        valores_nuevos.update(
            cantidad_disponible=format(cantidad_nueva, 'f'),
            estado=(
                Lote.EstadoLote.AGOTADO
                if cantidad_nueva == 0
                else lote.estado
            ),
        )
        registrar_movimiento(
            perfil=perfil,
            producto=producto,
            lote=lote,
            operacion='VEN',
            cantidad=cantidad_lote,
            valores_previos=valores_previos,
            valores_nuevos=valores_nuevos,
            origen_tipo='DETALLE_VENTA',
            origen_id=detalle.pk,
        )
    sincronizar_stock_producto(producto)
    return subtotal_total


@login_required
def lista_ventas(request):
    q = request.GET.get('q', '').strip()
    ventas = Venta.objects.select_related('usuario').prefetch_related('detalles__producto').order_by('-fecha_hora')
    es_administrador = _es_administrador(request.user)
    if not es_administrador:
        ventas = ventas.filter(usuario=request.user).exclude(
            medio_pago='FIA'
        ).exclude(venta_fiada__isnull=False)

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

    page_obj = Paginator(ventas, 20).get_page(request.GET.get('page'))

    return render(
        request,
        'ventas/venta_list.html',
        {
            'ventas': page_obj,
            'page_obj': page_obj,
            'q': q,
            'es_administrador': es_administrador,
        },
    )


@login_required
def detalle_venta(request, pk):
    ventas = Venta.objects.select_related('usuario').prefetch_related(
        'detalles__producto',
        'detalles__lote',
    )
    if not _es_administrador(request.user):
        ventas = ventas.filter(usuario=request.user)
    venta = get_object_or_404(ventas, pk=pk)
    es_venta_fiada = (
        venta.medio_pago == 'FIA'
        or VentaFiada.objects.filter(venta_id=venta.pk).exists()
    )
    if es_venta_fiada and not _es_administrador(request.user):
        messages.error(request, 'No tienes permisos para consultar ventas fiadas.')
        return redirect('lista_ventas')
    return render(request, 'ventas/venta_detail.html', {'venta': venta})


@login_required
def registrar_venta(request):
    if request.method != 'POST':
        return render(
            request,
            'ventas/venta_form.html',
            _contexto_formulario_venta(request),
        )

    medio_pago = request.POST.get('medio_pago', 'EFE')
    medios_pago_validos = {codigo for codigo, _ in Venta.MEDIO_PAGO}
    if medio_pago not in medios_pago_validos:
        messages.error(request, 'Selecciona un medio de pago válido.')
        return redirect('registrar_venta')

    if medio_pago == 'FIA' and not _es_administrador(request.user):
        messages.error(request, 'Solo un administrador puede registrar ventas fiadas.')
        return redirect('registrar_venta')

    es_fiado = medio_pago == 'FIA'
    fiado_form = RegistroVentaFiadaForm(request.POST) if es_fiado else None
    if fiado_form is not None and not fiado_form.is_valid():
        return render(
            request,
            'ventas/venta_form.html',
            _contexto_formulario_venta(request, fiado_form),
        )

    try:
        cantidades_unidad = _leer_cantidades_producto(
            request.POST,
            'producto_unidad_id',
            'cantidad_unidad',
            'UNI',
        )
        cantidades_peso = _leer_cantidades_producto(
            request.POST,
            'producto_peso_id',
            'cantidad_kg',
            'PES',
        )
    except _DatosVentaInvalidos as error:
        messages.error(request, str(error))
        return redirect('registrar_venta')

    cantidades_por_producto = {}
    for producto_id, cantidad in cantidades_unidad.items():
        cantidades_por_producto[producto_id] = ('UNI', cantidad)
    for producto_id, cantidad in cantidades_peso.items():
        if producto_id in cantidades_por_producto:
            messages.error(
                request,
                'Un producto no puede venderse por unidad y por peso en la misma selección.',
            )
            return redirect('registrar_venta')
        cantidades_por_producto[producto_id] = ('PES', cantidad)

    if not cantidades_por_producto:
        messages.error(
            request,
            'Debes agregar al menos un producto con cantidad válida para registrar la venta.',
        )
        return redirect('registrar_venta')

    try:
        with transaction.atomic():
            productos = {
                producto.pk: producto
                for producto in Producto.objects.select_for_update().filter(
                    pk__in=cantidades_por_producto,
                    estado=Producto.EstadoProducto.ACTIVO,
                )
            }
            if len(productos) != len(cantidades_por_producto):
                raise _DatosVentaInvalidos(
                    'Uno de los productos seleccionados ya no está disponible.'
                )

            for producto_id, (tipo_item, cantidad) in cantidades_por_producto.items():
                producto = productos[producto_id]
                tipo_esperado = (
                    Producto.TipoVenta.UNIDAD
                    if tipo_item == 'UNI'
                    else Producto.TipoVenta.PESO
                )
                if producto.tipo_venta != tipo_esperado:
                    raise _DatosVentaInvalidos(
                        f'El producto "{producto.nombre}" no se vende de esa forma.'
                    )
                try:
                    producto.validar_cantidad(cantidad)
                except ValidationError as error:
                    raise _DatosVentaInvalidos('; '.join(error.messages))

            perfil = Perfil.objects.filter(user=request.user).first()
            venta = Venta.objects.create(
                usuario=request.user,
                medio_pago=medio_pago,
                total_venta=0,
            )
            total_venta = 0
            for producto_id, (tipo_item, cantidad) in cantidades_por_producto.items():
                producto = productos[producto_id]
                precio = producto.precio_venta_con_iva
                total_venta += _registrar_detalles_y_descontar_stock(
                    venta,
                    producto,
                    tipo_item,
                    cantidad,
                    precio,
                    perfil,
                )

            venta.total_venta = total_venta
            venta.ajuste_redondeo = _calcular_ajuste_redondeo(
                total_venta,
                medio_pago,
            )
            venta.save(update_fields=['total_venta', 'ajuste_redondeo'])

            if es_fiado:
                if total_venta < 1:
                    raise _DatosVentaInvalidos(
                        'No se puede registrar un fiado con total menor a $1.'
                    )
                monto_total = Decimal(total_venta)
                abono_inicial = Decimal(fiado_form.cleaned_data['abono_inicial'])
                abono_aplicado = min(abono_inicial, monto_total)
                if abono_aplicado >= monto_total:
                    estado_fiado = 'PAG'
                elif abono_aplicado > 0:
                    estado_fiado = 'PAR'
                else:
                    estado_fiado = 'PEN'

                VentaFiada.objects.create(
                    venta=venta,
                    fecha_venta=timezone.localdate(),
                    cliente_nombre=fiado_form.cleaned_data['cliente_nombre'],
                    cliente_telefono=fiado_form.cleaned_data['cliente_telefono'],
                    monto_fiado=monto_total,
                    abono_inicial=abono_aplicado,
                    fecha_vencimiento=fiado_form.cleaned_data['fecha_vencimiento'],
                    estado=estado_fiado,
                    detalle=fiado_form.cleaned_data['detalle_fiado'],
                    usuario=request.user,
                )
    except _StockInsuficiente:
        messages.error(request, 'Stock insuficiente para uno o más productos.')
        return redirect('registrar_venta')
    except _DatosVentaInvalidos as error:
        messages.error(request, str(error))
        return redirect('registrar_venta')

    messages.success(request, f'Venta #{venta.id} registrada correctamente.')
    return redirect('detalle_venta', pk=venta.id)


@login_required
def lista_ventas_fiadas(request):
    if not _es_administrador(request.user):
        messages.error(request, 'Solo un administrador puede consultar ventas fiadas.')
        return redirect('lista_ventas')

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
    if not _es_administrador(request.user):
        messages.error(request, 'Solo un administrador puede consultar ventas fiadas.')
        return redirect('lista_ventas')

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
                    'detalles__lote',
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
                    _restaurar_stock_venta(venta, perfil)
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
        Venta.objects.prefetch_related('detalles__producto', 'detalles__lote'),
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
                                'detalles__lote',
                            ),
                            pk=fiada.venta_id,
                        )
                        if venta.estado_registro != 'ANU':
                            _restaurar_stock_venta(venta, perfil)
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