from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone
from decimal import Decimal, ROUND_HALF_UP
from inventario.models import Producto
from .models import Venta, Detalle_Venta, VentaFiada


class RegistroVentaFiadaForm(forms.Form):
    cliente_nombre = forms.CharField(max_length=100, strip=True)
    cliente_telefono = forms.CharField(max_length=20, required=False, strip=True)
    abono_inicial = forms.IntegerField(
        min_value=0,
        required=False,
        initial=0,
        widget=forms.NumberInput(attrs={'min': '0', 'step': '1'}),
    )
    fecha_vencimiento = forms.DateField(
        required=False,
        input_formats=['%Y-%m-%d'],
        widget=forms.DateInput(
            format='%Y-%m-%d',
            attrs={'type': 'date'},
        ),
    )
    detalle_fiado = forms.CharField(required=False, strip=True)

    def clean_abono_inicial(self):
        return self.cleaned_data.get('abono_inicial') or 0

    def clean_fecha_vencimiento(self):
        fecha = self.cleaned_data.get('fecha_vencimiento')
        if fecha and fecha < timezone.localdate():
            raise forms.ValidationError(
                'La fecha acordada de pago no puede ser anterior a hoy.'
            )
        return fecha


class VentaForm(forms.ModelForm):
    class Meta:
        model = Venta
        fields = ['medio_pago']


class DetalleVentaForm(forms.ModelForm):
    class Meta:
        model = Detalle_Venta
        fields = [
            'producto',
            'lote',
            'tipo_item',
            'cantidad_unidades',
            'cantidad_kg',
        ]

    def clean(self):
        cleaned_data = super().clean()
        producto = cleaned_data.get('producto')
        lote = cleaned_data.get('lote')
        tipo_item = cleaned_data.get('tipo_item')
        cantidad_unidades = cleaned_data.get('cantidad_unidades')
        cantidad_kg = cleaned_data.get('cantidad_kg')

        if producto and lote and lote.producto_id != producto.pk:
            self.add_error('lote', 'El lote seleccionado no corresponde al producto.')
            return cleaned_data

        if not producto or not tipo_item:
            return cleaned_data

        if tipo_item == 'UNI':
            if producto.tipo_venta != Producto.TipoVenta.UNIDAD:
                self.add_error(
                    'tipo_item',
                    'Este producto no está configurado para venderse por unidad.',
                )
            if not cantidad_unidades or cantidad_unidades <= 0:
                self.add_error(
                    'cantidad_unidades',
                    'La cantidad debe ser mayor a cero.',
                )
            if cantidad_kg:
                self.add_error(
                    'cantidad_kg',
                    'Un producto por unidad no puede tener una cantidad en kg.',
                )
            cantidad = Decimal(cantidad_unidades or 0)
        else:
            if producto.tipo_venta != Producto.TipoVenta.PESO:
                self.add_error(
                    'tipo_item',
                    'Este producto no está configurado para venderse por peso.',
                )
            if not cantidad_kg or cantidad_kg <= 0:
                self.add_error(
                    'cantidad_kg',
                    'El peso debe ser mayor a cero.',
                )
            if cantidad_unidades:
                self.add_error(
                    'cantidad_unidades',
                    'Un producto por peso no puede tener cantidad en unidades.',
                )
            cantidad = cantidad_kg or Decimal('0')

        if cantidad > 0:
            try:
                producto.validar_cantidad(cantidad)
            except ValidationError as error:
                campo_cantidad = (
                    'cantidad_unidades' if tipo_item == 'UNI' else 'cantidad_kg'
                )
                self.add_error(campo_cantidad, error)
                return cleaned_data

        precio = producto.precio_venta_con_iva
        self.instance.precio_unitario = precio
        self.instance.subtotal = int(
            (Decimal(precio) * cantidad).quantize(
                Decimal('1'),
                rounding=ROUND_HALF_UP,
            )
        )
        return cleaned_data


class VentaFiadaForm(forms.ModelForm):
    abono_hoy = forms.IntegerField(
        label='Abono de hoy',
        min_value=0,
        required=False,
        initial=0,
        widget=forms.NumberInput(attrs={'min': '0', 'step': '1'}),
    )

    class Meta:
        model = VentaFiada
        fields = [
            'cliente_nombre',
            'cliente_telefono',
            'fecha_vencimiento',
            'abono_inicial',
            'abono_hoy',
            'detalle',
        ]
        widgets = {
            'fecha_vencimiento': forms.DateInput(
                format='%Y-%m-%d',
                attrs={'type': 'date'},
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['abono_inicial'].disabled = True
        self.fields['abono_inicial'].label = 'Total abonado hasta ahora'

    def clean_abono_hoy(self):
        abono = self.cleaned_data.get('abono_hoy') or 0
        saldo_pendiente = max(
            0,
            self.instance.monto_fiado - self.instance.abono_inicial,
        )
        if abono > saldo_pendiente:
            raise forms.ValidationError(
                f'El abono de hoy no puede superar el saldo pendiente de ${saldo_pendiente}.'
            )
        return abono


class AnularVentaFiadaForm(forms.Form):
    motivo_anulacion = forms.CharField(
        label='Motivo de anulación',
        widget=forms.Textarea(attrs={'rows': 3, 'class': 'form-control'}),
        strip=True,
    )