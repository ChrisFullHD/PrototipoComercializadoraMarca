from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventario", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="lote",
            name="estado",
            field=models.CharField(
                choices=[
                    ("APR", "Aprobado / Disponible"),
                    ("CUA", "En cuarentena"),
                    ("AGO", "Agotado"),
                    ("MER", "Dado de baja por merma"),
                    ("INA", "Inactivo"),
                ],
                default="APR",
                editable=False,
                max_length=3,
                verbose_name="Estado",
            ),
        ),
        migrations.AlterField(
            model_name="movimientos_inventario",
            name="operacion",
            field=models.CharField(
                choices=[
                    ("AGR", "Agrega / Ingreso de lote"),
                    ("VEN", "Venta"),
                    ("MER", "Merma / Descarte"),
                    ("MOD", "Modificación / Ajuste manual"),
                    ("CAM", "Cambia estado (Activo/Inactivo/Cuarentena)"),
                    ("PRC", "Producto creado"),
                    ("PRM", "Producto modificado"),
                    ("PRE", "Estado de producto cambiado"),
                    ("LAG", "Lote agregado"),
                    ("LMO", "Lote modificado"),
                    ("LST", "Estado de lote cambiado"),
                    ("DEV", "Stock repuesto por devolución"),
                    ("VAN", "Stock repuesto por anulación de venta"),
                    ("AJI", "Ajuste manual de stock: entrada"),
                    ("AJO", "Ajuste manual de stock: salida"),
                ],
                max_length=3,
            ),
        ),
        migrations.AddField(
            model_name="movimientos_inventario",
            name="valores_previos",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name="movimientos_inventario",
            name="valores_nuevos",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name="movimientos_inventario",
            name="origen_tipo",
            field=models.CharField(blank=True, default="", max_length=20),
        ),
        migrations.AddField(
            model_name="movimientos_inventario",
            name="origen_id",
            field=models.PositiveBigIntegerField(blank=True, null=True),
        ),
    ]
