from django.contrib import admin
from .models import Categoria, Lote, Producto

admin.site.register(Categoria)
admin.site.register(Lote)
admin.site.register(Producto)