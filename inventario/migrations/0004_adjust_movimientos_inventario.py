import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventario", "0003_movimientos_inventario"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="movimientos_inventario",
            name="nombre_perfil_historico",
        ),
        migrations.RemoveField(
            model_name="movimientos_inventario",
            name="nombre_producto_historico",
        ),
        migrations.AlterField(
            model_name="movimientos_inventario",
            name="perfil",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                to="usuarios.perfil",
            ),
        ),
        migrations.AlterField(
            model_name="movimientos_inventario",
            name="producto",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                to="inventario.producto_unitario",
            ),
        ),
        migrations.AlterField(
            model_name="movimientos_inventario",
            name="operacion",
            field=models.CharField(
                choices=[
                    ("Agrega", "Agrega"),
                    ("Modifica", "Modifica"),
                    ("Cambia estado", "Cambia estado"),
                ],
                editable=False,
                max_length=13,
            ),
        ),
    ]
