from django.db import models

# Create your models here.
class Proveedor(models.Model):
    
    TIPO_CONTRIBUYENTE =[
        ('EMP', 'Empresa'),
        ('PER', 'Persona Natural'),
    ]

    TIPO_CUENTA = [
        ('CC', 'Cuenta Corriente'),
        ('CV', 'Cuenta Vista / Cuenta Rut'),
        ('CA', 'Cuenta de ahorro'),
        ('CE', 'Cuenta Electrónica'),
    ]
    GIROS_SII = [
        ('463011', '463011 - Venta al por mayor de frutas y verduras'),
        ('463012', '463012 - Venta al por mayor de carne y productos cárnicos'),
        ('463014', '463014 - Venta al por mayor de productos de confitería'),
        ('463019', '463019 - Venta al por mayor de huevos, lácteos, abarrotes y de otros alimentos N.C.P.'),
        ('463020', '463020 - Venta al por mayor de bebidas alcohólicas y no alcohólicas'),
        ('464909', '464909 - Venta al por mayor de otros enseres domésticos N.C.P.'),
        ('107100', '107100 - Elaboración de productos de panadería y pastelería'),
        ('101020', '101020 - Elaboración y conservación de carne y productos cárnicos'),
        ('110401', '110401 - Elaboración de bebidas no alcohólicas'),
        ('202300', '202300 - Fabricación de jabones y detergentes, preparados para limpiar, perfumes y preparados de tocador'),
    ]
    nombre_fantasia = models.CharField(max_length=100, verbose_name='Nombre', unique=True, blank=True, null=True)
    razon_social = models.CharField(max_length=100, verbose_name='Razón Social', unique=True)
    rut = models.CharField(max_length=12, verbose_name='RUT', unique=True)
    descripcion = models.TextField(verbose_name='Descripcion')
    telefono = models.CharField(max_length=20, verbose_name='Teléfono')
    giro_sii = models.CharField(max_length=6, choices=GIROS_SII, verbose_name='Giro SII')
    direccion_tributaria = models.CharField(max_length=100, verbose_name='Dirección Tributaria')
    comuna = models.CharField(max_length=100, verbose_name='Comuna')
    email = models.EmailField(max_length=100, verbose_name='Email', unique=True)
    banco = models.CharField(max_length=100, verbose_name='Banco')
    numero_cuenta = models.CharField(max_length=20, verbose_name='Número de Cuenta')
    tipo_contribuyente = models.CharField(max_length=3, choices=TIPO_CONTRIBUYENTE, default='EMP')
    tipo_cuenta = models.CharField(max_length=2, choices=TIPO_CUENTA, default='CC')
    

    def __str__(self):
        return f'{self.razon_social} - {self.telefono}'