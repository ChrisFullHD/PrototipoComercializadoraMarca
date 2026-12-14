import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("devoluciones_bajas", "0001_initial"),
        ("ventas", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="baja",
            name="producto",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="bajas",
                to="inventario.producto",
            ),
        ),
        migrations.AddField(
            model_name="baja",
            name="lote",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="bajas",
                to="inventario.lote",
            ),
        ),
        migrations.AlterField(
            model_name="devolucion",
            name="producto",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="devoluciones",
                to="inventario.producto",
            ),
        ),
        migrations.AddField(
            model_name="devolucion",
            name="cantidad",
            field=models.PositiveIntegerField(default=1),
        ),
        migrations.AddField(
            model_name="devolucion",
            name="cantidad_restituida",
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="devolucion",
            name="detalle_venta",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="devoluciones",
                to="ventas.detalle_venta",
            ),
        ),
        migrations.AddField(
            model_name="devolucion",
            name="estado",
            field=models.CharField(
                choices=[("PEN", "Pendiente"), ("ACE", "Aceptada")],
                default="PEN",
                editable=False,
                max_length=3,
            ),
        ),
        migrations.AddField(
            model_name="devolucion",
            name="lote_restitucion",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="devoluciones_restituidas",
                to="inventario.lote",
            ),
        ),
        migrations.AddField(
            model_name="devolucion",
            name="venta",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="devoluciones",
                to="ventas.venta",
            ),
        ),
    ]
