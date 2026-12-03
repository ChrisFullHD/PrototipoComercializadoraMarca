from django import forms

from validators import normalizar_imagen_cargada

from .models import Factura


class FacturaForm(forms.ModelForm):
    imagen_factura = forms.ImageField(label="Imagen de la factura")

    class Meta:
        model = Factura
        fields = (
            "imagen_factura",
            "numero_factura",
            "proveedor",
            "fecha_emision",
            "fecha_vencimiento",
            "monto_total",
            "observaciones",
            "activo",
        )
        widgets = {
            "fecha_emision": forms.DateInput(
                format="%Y-%m-%d",
                attrs={"type": "date"},
            ),
            "fecha_vencimiento": forms.DateInput(
                format="%Y-%m-%d",
                attrs={"type": "date"},
            ),
            "observaciones": forms.Textarea(attrs={"rows": 4}),
        }

    def clean_imagen_factura(self):
        return normalizar_imagen_cargada(self.cleaned_data.get("imagen_factura"))
