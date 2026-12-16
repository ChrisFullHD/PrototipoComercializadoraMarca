import csv
from datetime import timedelta
from decimal import Decimal
from io import BytesIO, StringIO

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from devoluciones_bajas.models import Devolucion
from inventario.models import Categoria, Lote, Producto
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
        self.product = Producto.objects.create(
            codigo_barras='123456',
            nombre='Producto de prueba',
            categoria=category,
            tipo_venta=Producto.TipoVenta.UNIDAD,
            tipo_impuesto=Producto.TipoImpuesto.IVA_0,
            precio_compra_neto=Decimal('600.00'),
            precio_venta_con_iva=1000,
        )
        self.lot = Lote.objects.create(
            producto=self.product,
            numero_lote='LOTE-1',
            cantidad_inicial=Decimal('10.0000'),
            cantidad_disponible=Decimal('4.0000'),
        )
        self.sale = Venta.objects.create(
            usuario=self.admin,
            medio_pago='EFE',
            total_venta=1000,
        )
        Detalle_Venta.objects.create(
            venta=self.sale,
            producto=self.product,
            lote=self.lot,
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

    def test_employee_is_redirected_from_all_administrative_statistics(self):
        self.client.force_login(self.employee)
        route_names = (
            'panel_estadisticas',
            'ventas_totales',
            'productos_mayor_rotacion',
            'stock_productos',
            'reportes_estadisticas',
            'exportar_reporte',
        )

        for route_name in route_names:
            with self.subTest(route=route_name):
                response = self.client.get(reverse(route_name))
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response['Location'], reverse('inicio'))

    def test_sales_statistics_exclude_annulled_sales(self):
        Venta.objects.create(
            usuario=self.admin,
            medio_pago='EFE',
            total_venta=3000,
            estado_registro='ANU',
        )
        self.client.force_login(self.admin)
        response = self.client.get(reverse('ventas_totales'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['cantidad_ventas'], 1)
        self.assertEqual(response.context['total_ventas'], 1000)

    def test_panel_gains_deduct_accepted_returns_and_restore_restocked_cost(self):
        self.client.force_login(self.admin)
        devolucion = Devolucion.objects.create(
            detalle_venta=Detalle_Venta.objects.get(venta=self.sale),
            cantidad=1,
            motivo='Producto defectuoso',
        )

        pending_response = self.client.get(reverse('panel_estadisticas'))
        self.assertEqual(pending_response.context['ganancia_estimada'], Decimal('400'))

        devolucion.estado = Devolucion.EstadoDevolucion.ACEPTADA
        devolucion.save(update_fields=['estado'])
        Venta.objects.filter(pk=self.sale.pk).update(total_venta=0)

        accepted_response = self.client.get(reverse('panel_estadisticas'))
        self.assertEqual(accepted_response.context['total_ventas'], 0)
        self.assertEqual(accepted_response.context['ganancia_estimada'], Decimal('-600'))

        devolucion.cantidad_restituida = 1
        devolucion.save(update_fields=['cantidad_restituida'])
        restocked_response = self.client.get(reverse('panel_estadisticas'))
        self.assertEqual(restocked_response.context['ganancia_estimada'], Decimal('0'))

    def test_paginated_statistics_lists_show_at_most_ten_results(self):
        for index in range(10):
            Venta.objects.create(
                usuario=self.admin,
                medio_pago='EFE',
                total_venta=100 + index,
            )
            producto = Producto.objects.create(
                codigo_barras=f'PAG-{index}',
                nombre=f'Producto paginado {index}',
                categoria=self.product.categoria,
                tipo_venta=Producto.TipoVenta.UNIDAD,
                tipo_impuesto=Producto.TipoImpuesto.IVA_0,
            )
            lote = Lote.objects.create(
                producto=producto,
                numero_lote=f'LOTE-PAG-{index}',
                cantidad_inicial=Decimal('12.0000'),
                cantidad_disponible=Decimal('12.0000'),
            )
            Detalle_Venta.objects.create(
                venta=self.sale,
                producto=producto,
                lote=lote,
                tipo_item='UNI',
                cantidad_unidades=1,
                precio_unitario=100,
                subtotal=100,
            )

        self.client.force_login(self.admin)
        route_names = (
            ('ventas_totales', 'ventas'),
            ('productos_mayor_rotacion', 'productos'),
            ('stock_productos', 'productos'),
        )
        for route_name, context_key in route_names:
            with self.subTest(route=route_name):
                first_page = self.client.get(reverse(route_name))
                second_page = self.client.get(reverse(route_name), {'page': 2})

                self.assertEqual(first_page.context['page_obj'].number, 1)
                self.assertEqual(len(first_page.context[context_key]), 10)
                self.assertEqual(second_page.context['page_obj'].number, 2)
                self.assertEqual(len(second_page.context[context_key]), 1)
                self.assertContains(first_page, 'Página 1 de 2')
                self.assertContains(second_page, 'Página 2 de 2')

    def test_csv_export_uses_selected_sales_period(self):
        older_sale = Venta.objects.create(
            usuario=self.admin,
            medio_pago='EFE',
            total_venta=2000,
        )
        Venta.objects.filter(pk=older_sale.pk).update(
            fecha_hora=timezone.now() - timedelta(days=2),
        )
        annulled_sale = Venta.objects.create(
            usuario=self.admin,
            medio_pago='EFE',
            total_venta=3000,
            estado_registro='ANU',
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
        self.assertNotIn(str(annulled_sale.pk), exported_ids)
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
        self.product.precio_compra_neto = Decimal('2.00')
        self.product.save(update_fields=['precio_compra_neto'])
        sale = Venta.objects.create(
            usuario=self.admin,
            medio_pago='EFE',
            total_venta=7,
        )
        Detalle_Venta.objects.create(
            venta=sale,
            producto=self.product,
            lote=self.lot,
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

    def test_sales_report_calculates_margin_for_weight_sales_without_reference_weight(self):
        self.product.tipo_venta = Producto.TipoVenta.PESO
        self.product.save(update_fields=['tipo_venta'])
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
        self.assertEqual(rows[1][margen_index], '40.00')
        self.assertFalse(any('ítems por peso' in header for header in rows[0]))

    def test_sales_report_margin_uses_net_sales_when_product_has_iva(self):
        self.product.tipo_impuesto = Producto.TipoImpuesto.IVA_19
        self.product.save(update_fields=['tipo_impuesto'])
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse('exportar_reporte'),
            {'reporte': 'total_ventas', 'formato': 'csv'},
        )

        rows = list(csv.reader(StringIO(response.content.decode('utf-8-sig'))))
        margen_index = rows[0].index('Margen (%)')
        ganancia_index = rows[0].index('Ganancia estimada')
        self.assertEqual(rows[1][margen_index], '28.60')
        self.assertEqual(rows[1][ganancia_index], '240.34')

    def test_stock_export_aggregates_lot_stock_by_sale_modality(self):
        weight_product = Producto.objects.create(
            codigo_barras='789012',
            nombre='Producto por peso',
            categoria=self.product.categoria,
            tipo_venta=Producto.TipoVenta.PESO,
            tipo_impuesto=Producto.TipoImpuesto.IVA_0,
            precio_compra_neto=Decimal('300.00'),
            precio_venta_con_iva=500,
        )
        Lote.objects.create(
            producto=weight_product,
            numero_lote='LOTE-PESO',
            cantidad_inicial=Decimal('5.0000'),
            cantidad_disponible=Decimal('2.5000'),
        )
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse('exportar_reporte'),
            {'reporte': 'stock', 'formato': 'csv'},
        )

        rows = list(csv.reader(StringIO(response.content.decode('utf-8-sig'))))
        headers = rows[0]
        weight_row = next(row for row in rows[1:] if row[1] == 'Producto por peso')
        self.assertEqual(weight_row[headers.index('Modalidad de venta')], 'Por Peso (Kilogramos)')
        self.assertEqual(weight_row[headers.index('Unidades disponibles')], '0')
        self.assertEqual(
            Decimal(weight_row[headers.index('Stock por peso (kg)')]),
            Decimal('2.5'),
        )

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
