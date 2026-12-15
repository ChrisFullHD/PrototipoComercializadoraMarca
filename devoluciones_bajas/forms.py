from django import forms
from django.db.models import F, Prefetch, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from inventario.models import Lote, Producto
from ventas.models import Detalle_Venta, Venta
from .models import ESTADO_LOTE_INACTIVO, Baja, Devolucion


def detalles_devolucion_para_venta(venta_id):
    return (
        Detalle_Venta.objects.filter(
            venta_id=venta_id,
            venta__estado_registro="ACT",
            tipo_item="UNI",
            producto__tipo_venta=Producto.TipoVenta.UNIDAD,
        )
        .annotate(
            cantidad_devuelta=Coalesce(
                Sum("devoluciones__cantidad"),
                Value(0),
            )
        )
        .annotate(
            cantidad_disponible_devolucion=(
                F("cantidad_unidades") - F("cantidad_devuelta")
            )
        )
        .filter(cantidad_disponible_devolucion__gt=0)
        .select_related("venta", "producto", "lote")
        .order_by("producto__nombre", "pk")
    )


def ventas_disponibles_para_devolucion():
    detalles_unitarios = (
        Detalle_Venta.objects.filter(
            tipo_item="UNI",
            producto__tipo_venta=Producto.TipoVenta.UNIDAD,
        )
        .select_related("producto")
    )
    return (
        Venta.objects.filter(
            estado_registro="ACT",
            detalles__tipo_item="UNI",
            detalles__producto__tipo_venta=Producto.TipoVenta.UNIDAD,
        )
        .prefetch_related(
            Prefetch("detalles", queryset=detalles_unitarios)
        )
        .distinct()
        .order_by("-fecha_hora", "-pk")
    )


def etiqueta_venta_devolucion(venta):
    cantidad_productos = sum(
        detalle.cantidad_unidades for detalle in venta.detalles.all()
    )
    fecha_hora = timezone.localtime(venta.fecha_hora).strftime("%d/%m/%Y %H:%M")
    return (
        f"Venta #{venta.pk} — cantidad de productos: {cantidad_productos} — "
        f"monto: ${venta.total_venta} — {fecha_hora}"
    )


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
    venta = forms.ModelChoiceField(
        queryset=Venta.objects.none(),
        label="Venta",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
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
        fields = ["venta", "detalle_venta", "cantidad", "motivo"]
        labels = {
            "venta": "Venta",
            "detalle_venta": "Producto de la venta",
            "cantidad": "Cantidad devuelta",
        }
        widgets = {
            "detalle_venta": forms.Select(attrs={"class": "form-select"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["venta"].queryset = ventas_disponibles_para_devolucion()
        self.fields["venta"].label_from_instance = etiqueta_venta_devolucion
        self.fields["detalle_venta"].required = True
        self.fields["detalle_venta"].queryset = Detalle_Venta.objects.none()
        venta_id = (
            self.data.get(self.add_prefix("venta"))
            if self.is_bound
            else self.initial.get("venta", self.instance.venta_id)
        )
        try:
            venta_id = int(venta_id)
        except (TypeError, ValueError):
            venta_id = None
        if venta_id:
            self.fields["detalle_venta"].queryset = (
                detalles_devolucion_para_venta(venta_id)
            )
        else:
            self.fields["detalle_venta"].widget.attrs["disabled"] = True
        self.fields["detalle_venta"].label_from_instance = (
            lambda detalle: (
                f"{detalle.producto.nombre} "
                f"(lote {detalle.lote.numero_lote}, "
                f"compradas: {detalle.cantidad_unidades}, "
                f"disponibles para devolver: "
                f"{detalle.cantidad_disponible_devolucion})"
            )
        )

    def clean(self):
        cleaned_data = super().clean()
        venta = cleaned_data.get("venta")
        detalle = cleaned_data.get("detalle_venta")
        cantidad = cleaned_data.get("cantidad")
        if not venta or not detalle:
            return cleaned_data

        if detalle.venta_id != venta.pk:
            self.add_error(
                "detalle_venta",
                "El producto seleccionado no pertenece a la venta elegida.",
            )
            return cleaned_data

        if not cantidad:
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
