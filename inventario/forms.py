from django import forms
from django.core.exceptions import ValidationError

from validators import barcode_lookup_values, normalizar_imagen_cargada

from .models import Categoria, Lote, Producto


class CategoriaForm(forms.ModelForm):
    class Meta:
        model = Categoria
        fields = "__all__"


class ProductoForm(forms.ModelForm):
    imagen = forms.ImageField(
        required=False,
        label="Imagen del producto",
    )

    class Meta:
        model = Producto
        fields = "__all__"
        exclude = ("precio_venta_neto",)

    def clean_codigo_barras(self):
        codigo = (self.cleaned_data.get("codigo_barras") or "").strip()
        if not codigo:
            return None

        try:
            barcode_lookup_values(codigo)
        except ValueError as error:
            raise ValidationError(str(error)) from error
        return codigo

    def clean_imagen(self):
        return normalizar_imagen_cargada(self.cleaned_data.get("imagen"))


class LoteForm(forms.ModelForm):
    class Meta:
        model = Lote
        fields = "__all__"
        exclude = ("estado",)

    def clean(self):
        cleaned_data = super().clean()
        producto = cleaned_data.get("producto")
        cantidad_inicial = cleaned_data.get("cantidad_inicial")
        cantidad_disponible = cleaned_data.get("cantidad_disponible")
        merma = cleaned_data.get("merma_acumulada")

        if (
            producto
            and producto.tipo_venta == Producto.TipoVenta.UNIDAD
            and cantidad_inicial is not None
            and cantidad_inicial % 1 != 0
        ):
            self.add_error(
                "cantidad_inicial",
                "Los productos vendidos por unidad no pueden tener cantidades decimales.",
            )

        if (
            producto
            and producto.tipo_venta == Producto.TipoVenta.UNIDAD
            and cantidad_disponible is not None
            and cantidad_disponible % 1 != 0
        ):
            self.add_error(
                "cantidad_disponible",
                "Los productos vendidos por unidad no pueden tener cantidades decimales.",
            )

        if (
            cantidad_inicial is not None
            and cantidad_disponible is not None
            and cantidad_disponible > cantidad_inicial
        ):
            self.add_error(
                "cantidad_disponible",
                "La cantidad disponible no puede superar la cantidad inicial.",
            )

        if (
            cantidad_inicial is not None
            and cantidad_disponible is not None
            and merma is not None
            and cantidad_disponible + merma > cantidad_inicial
        ):
            self.add_error(
                "merma_acumulada",
                "La cantidad disponible más la merma no puede superar la cantidad inicial.",
            )