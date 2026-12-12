import csv
from datetime import timedelta
from decimal import Decimal
from io import BytesIO, StringIO

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from inventario.models import Categoria, Producto_Unitario
from usuarios.models import Perfil, Rol
from ventas.models import Detalle_Venta, Venta


class ReportesTests(TestCase):
    def setUp(self):
        admin_role, _ = Rol.objects.get_or_create(nombre='Administrador')
        employee_role, _ = Rol.objects.get_or_create(nombre='Empleado')

        self.admin = User.objects.create_user(
            username='reports-admin',
            password='test-pass',
        )
        Perfil.objects.create(user=self.admin, rol=admin_role)
        self.employee = User.objects.create_user(
            username='reports-employee',
            password='test-pass',
        )
        Perfil.objects.create(user=self.employee, rol=employee_role)

        category = Categoria.objects.create(nombre='Abarrotes')
        self.product = Producto_Unitario.objects.create(
            codigo_barras='123456',
            nombre='Producto de prueba',
            categoria=category,
            unidades_stock=4,
            peso_kg=Decimal('1.0000'),
            precio_compra_unidad=600,
            precio_venta_unidad=1000,
        )
        self.sale = Venta.objects.create(
            usuario=self.admin,
            medio_pago='EFE',
            total_venta=1000,
        )
        Detalle_Venta.objects.create(
            venta=self.sale,
            producto=self.product,
            tipo_item='UNI',
            cantidad_unidades=1,
            precio_unitario=1000,
            subtotal=1000,
        )

    def test_administrator_can_view_reports_and_period_summary(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('reportes_estadisticas'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Productos más vendidos')
        self.assertContains(response, 'Stock de productos')
        self.assertContains(response, '40,00%')

    def test_employee_is_redirected_from_reports(self):
        self.client.force_login(self.employee)
        response = self.client.get(reverse('reportes_estadisticas'))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], reverse('inicio'))

    def test_csv_export_uses_selected_sales_period(self):
        older_sale = Venta.objects.create(
            usuario=self.admin,
            medio_pago='EFE',
            total_venta=2000,
        )
        Venta.objects.filter(pk=older_sale.pk).update(
            fecha_hora=timezone.now() - timedelta(days=2),
        )

        self.client.force_login(self.admin)
        response = self.client.get(
            reverse('exportar_reporte'),
            {
                'reporte': 'ventas',
                'formato': 'csv',
                'fecha': timezone.localdate().isoformat(),
            },
        )

        content = response.content.decode('utf-8-sig')
        rows = list(csv.reader(StringIO(content)))
        self.assertEqual(response.status_code, 200)
        exported_ids = {row[0] for row in rows[1:]}
        self.assertIn(str(self.sale.pk), exported_ids)
        self.assertNotIn(str(older_sale.pk), exported_ids)
        self.assertIn('text/csv', response['Content-Type'])

    def test_xlsx_export_returns_excel_file(self):
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse('exportar_reporte'),
            {'reporte': 'stock', 'formato': 'xlsx'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content.startswith(b'PK'))
        self.assertIn('.xlsx', response['Content-Disposition'])

    def test_sales_report_margin_is_rounded_to_two_decimals(self):
        Venta.objects.all().delete()
        self.product.precio_compra_unidad = 2
        self.product.save(update_fields=['precio_compra_unidad'])
        sale = Venta.objects.create(
            usuario=self.admin,
            medio_pago='EFE',
            total_venta=7,
        )
        Detalle_Venta.objects.create(
            venta=sale,
            producto=self.product,
            tipo_item='UNI',
            cantidad_unidades=1,
            precio_unitario=7,
            subtotal=7,
        )
        self.client.force_login(self.admin)

        csv_response = self.client.get(
            reverse('exportar_reporte'),
            {'reporte': 'total_ventas', 'formato': 'csv'},
        )
        csv_rows = list(csv.reader(StringIO(csv_response.content.decode('utf-8-sig'))))
        margen_index = csv_rows[0].index('Margen (%)')
        self.assertNotIn('¿Se pudo calcular el margen?', csv_rows[0])
        self.assertFalse(any('ítems por peso' in header for header in csv_rows[0]))
        self.assertEqual(csv_rows[1][margen_index], '71.43')

        xlsx_response = self.client.get(
            reverse('exportar_reporte'),
            {'reporte': 'total_ventas', 'formato': 'xlsx'},
        )
        workbook = load_workbook(BytesIO(xlsx_response.content), data_only=True)
        worksheet = workbook.active
        headers = [cell.value for cell in worksheet[1]]
        margen_index = headers.index('Margen (%)') + 1
        self.assertNotIn('¿Se pudo calcular el margen?', headers)
        self.assertFalse(any('ítems por peso' in header for header in headers))
        self.assertEqual(worksheet.cell(row=2, column=margen_index).value, 71.43)

    def test_sales_report_omits_margin_when_it_cannot_be_calculated(self):
        self.product.peso_kg = Decimal('0')
        self.product.save(update_fields=['peso_kg'])
        Detalle_Venta.objects.filter(venta=self.sale).update(
            tipo_item='PES',
            cantidad_unidades=0,
            cantidad_kg=Decimal('1.0000'),
        )
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse('exportar_reporte'),
            {'reporte': 'total_ventas', 'formato': 'csv'},
        )

        rows = list(csv.reader(StringIO(response.content.decode('utf-8-sig'))))
        margen_index = rows[0].index('Margen (%)')
        self.assertEqual(rows[1][margen_index], '')
        self.assertFalse(any('ítems por peso' in header for header in rows[0]))

    def test_all_reports_export_as_csv_and_xlsx(self):
        self.client.force_login(self.admin)
        reportes = (
            'panel',
            'ventas',
            'detalle_ventas',
            'total_ventas',
            'productos_mas_vendidos',
            'stock',
            'resumen_stock',
        )

        for reporte in reportes:
            for formato in ('csv', 'xlsx'):
                with self.subTest(reporte=reporte, formato=formato):
                    response = self.client.get(
                        reverse('exportar_reporte'),
                        {'reporte': reporte, 'formato': formato},
                    )

                    self.assertEqual(response.status_code, 200)
                    if formato == 'xlsx':
                        self.assertTrue(response.content.startswith(b'PK'))
                    else:
                        self.assertIn('text/csv', response['Content-Type'])

    def test_export_rejects_unknown_report_or_format(self):
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse('exportar_reporte'),
            {'reporte': 'desconocido', 'formato': 'csv'},
        )

        self.assertEqual(response.status_code, 400)
