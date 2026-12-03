from django import forms
from django.utils import timezone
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
        fields = ['medio_pago', 'total_venta']


class DetalleVentaForm(forms.ModelForm):
    class Meta:
        model = Detalle_Venta
        fields = [
            'producto',
            'instancia_peso',
            'tipo_item',
            'cantidad_unidades',
            'cantidad_kg',
            'precio_unitario',
            'subtotal',
        ]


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