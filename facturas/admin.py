from django.contrib import admin

from .forms import FacturaForm
from .models import Factura


class FacturaAdminForm(FacturaForm):
    class Meta(FacturaForm.Meta):
        fields = "__all__"


class FacturaAdmin(admin.ModelAdmin):
    form = FacturaAdminForm


admin.site.register(Factura, FacturaAdmin)