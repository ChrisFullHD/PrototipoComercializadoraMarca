from django import forms
from django.db.models import F, Sum

from inventario.models import Lote, Producto
from ventas.models import Detalle_Venta
from .models import ESTADO_LOTE_INACTIVO, Baja, Devolucion


class BajaForms(forms.ModelForm):
    MOTIVOS = [
        ("", "Seleccione un motivo"),
        ("Producto vencido", "Producto vencido"),
        ("Producto dañado", "Producto dañado"),
        ("Defecto de fabricación", "Defecto de fabricación"),
        ("Merma o pérdida", "Merma o pérdida"),
        ("Producto retirado por seguridad", "Producto retirado por seguridad"),
        ("Otro", "Otro"),
    ]

    motivo = forms.ChoiceField(
        choices=MOTIVOS,
        label="Motivo",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    motivo_personalizado = forms.CharField(
        label="Motivo personalizado",
        required=False,
        max_length=200,
        widget=forms.TextInput(
            attrs={"class": "form-control", "placeholder": "Ingrese el motivo"}
        ),
    )

    class Meta:
        model = Baja
        fields = ["lote", "motivo"]
        labels = {"lote": "Lote"}
        widgets = {"lote": forms.Select(attrs={"class": "form-select"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["lote"].required = True
        self.fields["lote"].queryset = Lote.objects.exclude(
            estado=ESTADO_LOTE_INACTIVO
        ).select_related("producto")


class DevolucionForms(forms.ModelForm):
    MOTIVOS = [
        ("", "Seleccione un motivo"),
        ("Producto defectuoso", "Producto defectuoso"),
        ("Producto incompleto", "Producto incompleto"),
        ("Cliente rechazó el producto", "Cliente rechazó el producto"),
        ("Producto equivocado", "Producto equivocado"),
        ("Devolución por garantía", "Devolución por garantía"),
        ("Otro", "Otro"),
    ]

    motivo = forms.ChoiceField(
        choices=MOTIVOS,
        label="Motivo",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    motivo_personalizado = forms.CharField(
        label="Motivo personalizado",
        required=False,
        max_length=200,
        widget=forms.TextInput(
            attrs={"class": "form-control", "placeholder": "Ingrese el motivo"}
        ),
    )
    cantidad = forms.IntegerField(
        min_value=1,
        widget=forms.NumberInput(attrs={"class": "form-control", "min": "1", "step": "1"}),
    )

    class Meta:
        model = Devolucion
        fields = ["detalle_venta", "cantidad", "motivo"]
        labels = {
            "detalle_venta": "Producto de la venta",
            "cantidad": "Cantidad devuelta",
        }
        widgets = {
            "detalle_venta": forms.Select(attrs={"class": "form-select"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["detalle_venta"].required = True
        self.fields["detalle_venta"].queryset = (
            Detalle_Venta.objects.filter(
                tipo_item="UNI",
                producto__tipo_venta=Producto.TipoVenta.UNIDAD,
                venta__estado_registro="ACT",
            )
            .select_related("venta", "producto", "lote")
            .order_by("-venta_id", "producto__nombre", "pk")
        )
        self.fields["detalle_venta"].label_from_instance = (
            lambda detalle: (
                f"Venta #{detalle.venta_id} — {detalle.producto.nombre} "
                f"(lote {detalle.lote.numero_lote}, "
                f"{detalle.cantidad_unidades} unidades)"
            )
        )

    def clean(self):
        cleaned_data = super().clean()
        detalle = cleaned_data.get("detalle_venta")
        cantidad = cleaned_data.get("cantidad")
        if not detalle or not cantidad:
            return cleaned_data

        if (
            detalle.tipo_item != "UNI"
            or detalle.producto.tipo_venta != Producto.TipoVenta.UNIDAD
        ):
            self.add_error(
                "detalle_venta",
                "Solo se pueden devolver productos vendidos por unidad.",
            )
            return cleaned_data

        ya_devuelta = (
            Devolucion.objects.filter(detalle_venta=detalle)
            .aggregate(total=Sum("cantidad"))["total"]
            or 0
        )
        if ya_devuelta + cantidad > detalle.cantidad_unidades:
            self.add_error(
                "cantidad",
                "La cantidad total devuelta no puede superar la cantidad comprada "
                "en este detalle de venta.",
            )
        return cleaned_data


class AceptarDevolucionForm(forms.Form):
    restituir_stock = forms.BooleanField(
        required=False,
        label="¿Restituir el stock?",
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )
    lote = forms.ModelChoiceField(
        queryset=Lote.objects.none(),
        required=False,
        label="Lote al que se restituye",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    cantidad = forms.IntegerField(
        required=False,
        min_value=1,
        label="Cantidad a restituir",
        widget=forms.NumberInput(
            attrs={"class": "form-control", "min": "1", "step": "1"}
        ),
    )

    def __init__(self, *args, devolucion, **kwargs):
        super().__init__(*args, **kwargs)
        self.devolucion = devolucion
        self.fields["lote"].queryset = (
            Lote.objects.filter(
                producto_id=devolucion.producto_id,
                cantidad_disponible__lt=F("cantidad_inicial"),
            )
            .select_related("producto")
            .order_by("numero_lote")
        )
        self.fields["lote"].label_from_instance = (
            lambda lote: (
                f"{lote.numero_lote} — disponible {lote.cantidad_disponible} "
                f"de {lote.cantidad_inicial}"
            )
        )

    def clean(self):
        cleaned_data = super().clean()
        if not cleaned_data.get("restituir_stock"):
            return cleaned_data

        lote = cleaned_data.get("lote")
        cantidad = cleaned_data.get("cantidad")
        if not lote or not cantidad:
            raise forms.ValidationError(
                "Selecciona un lote y una cantidad para restituir el stock."
            )
        if lote.producto_id != self.devolucion.producto_id:
            self.add_error("lote", "El lote debe pertenecer al producto devuelto.")
            return cleaned_data
        if cantidad > self.devolucion.cantidad:
            self.add_error(
                "cantidad",
                "No se puede restituir más unidades que las devueltas.",
            )
        espacio_disponible = lote.cantidad_inicial - lote.cantidad_disponible
        if cantidad > espacio_disponible:
            self.add_error(
                "cantidad",
                "La cantidad restituida no puede superar el espacio disponible "
                "hasta la cantidad inicial del lote.",
            )
        return cleaned_data
