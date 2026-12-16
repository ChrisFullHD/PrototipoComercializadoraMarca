from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from inventario.models import Categoria, Lote, Producto
from usuarios.models import Perfil, Rol
from ventas.models import Detalle_Venta, Venta
from .models import Baja, Devolucion


class DevolucionesBajasTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username="admin",
            password="test-password",
        )
        rol = Rol.objects.create(nombre="Administrador")
        Perfil.objects.create(user=self.admin, rol=rol)
        self.client.force_login(self.admin)

        self.categoria = Categoria.objects.create(nombre="Alimentos")
        self.producto = Producto.objects.create(
            nombre="Manzana",
            categoria=self.categoria,
            tipo_venta=Producto.TipoVenta.UNIDAD,
            precio_venta_con_iva=100,
        )
        self.lote = Lote.objects.create(
            producto=self.producto,
            numero_lote="L-001",
            cantidad_inicial=10,
            cantidad_disponible=7,
        )
        self.venta = Venta.objects.create(
            usuario=self.admin,
            total_venta=300,
        )
        self.detalle = Detalle_Venta.objects.create(
            venta=self.venta,
            producto=self.producto,
            lote=self.lote,
            tipo_item="UNI",
            cantidad_unidades=3,
            precio_unitario=100,
            subtotal=300,
        )

    def _crear_devolucion(self, cantidad=2):
        return Devolucion.objects.create(
            detalle_venta=self.detalle,
            cantidad=cantidad,
            motivo="Producto defectuoso",
        )

    def test_listados_devoluciones_y_bajas_tienen_maximo_diez_registros(self):
        for _ in range(11):
            self._crear_devolucion(cantidad=1)
            Baja.objects.create(
                producto=self.producto,
                lote=self.lote,
                motivo="Producto dañado",
            )

        response_devoluciones = self.client.get(reverse("lista_devoluciones"))
        response_bajas = self.client.get(reverse("lista_bajas"))
        self.assertEqual(len(response_devoluciones.context["object_list"]), 10)
        self.assertEqual(len(response_bajas.context["object_list"]), 10)
        self.assertEqual(
            response_devoluciones.context["page_obj"].paginator.count,
            11,
        )
        self.assertEqual(
            response_bajas.context["page_obj"].paginator.count,
            11,
        )

        response_devoluciones = self.client.get(
            reverse("lista_devoluciones"),
            {"page": 2},
        )
        response_bajas = self.client.get(
            reverse("lista_bajas"),
            {"page": 2},
        )
        self.assertEqual(response_devoluciones.context["page_obj"].number, 2)
        self.assertEqual(response_bajas.context["page_obj"].number, 2)
        self.assertEqual(len(response_devoluciones.context["object_list"]), 1)
        self.assertEqual(len(response_bajas.context["object_list"]), 1)

    def test_registra_solo_cantidades_compradas_y_deja_pendiente(self):
        url = reverse("crear_devolucion")
        response = self.client.post(
            url,
            {
                "venta": self.venta.pk,
                "detalle_venta": self.detalle.pk,
                "cantidad": 2,
                "motivo": "Producto defectuoso",
            },
        )
        self.assertRedirects(response, reverse("lista_devoluciones"))
        devolucion = Devolucion.objects.get()
        self.assertEqual(devolucion.venta, self.venta)
        self.assertEqual(devolucion.producto, self.producto)
        self.assertEqual(devolucion.estado, Devolucion.EstadoDevolucion.PENDIENTE)

        response = self.client.post(
            url,
            {
                "venta": self.venta.pk,
                "detalle_venta": self.detalle.pk,
                "cantidad": 2,
                "motivo": "Producto incompleto",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Devolucion.objects.count(), 1)

    def test_productos_cargados_corresponden_a_venta_y_solo_incluyen_unidades(self):
        otro_producto = Producto.objects.create(
            nombre="Pera",
            categoria=self.categoria,
            tipo_venta=Producto.TipoVenta.UNIDAD,
            precio_venta_con_iva=120,
        )
        otro_lote = Lote.objects.create(
            producto=otro_producto,
            numero_lote="L-002",
            cantidad_inicial=10,
            cantidad_disponible=10,
        )
        otro_detalle = Detalle_Venta.objects.create(
            venta=self.venta,
            producto=otro_producto,
            lote=otro_lote,
            tipo_item="UNI",
            cantidad_unidades=2,
            precio_unitario=120,
            subtotal=240,
        )
        producto_peso = Producto.objects.create(
            nombre="Papa",
            categoria=self.categoria,
            tipo_venta=Producto.TipoVenta.PESO,
            precio_venta_con_iva=1000,
        )
        lote_peso = Lote.objects.create(
            producto=producto_peso,
            numero_lote="P-001",
            cantidad_inicial=10,
            cantidad_disponible=10,
        )
        Detalle_Venta.objects.create(
            venta=self.venta,
            producto=producto_peso,
            lote=lote_peso,
            tipo_item="PES",
            cantidad_kg=Decimal("2.0000"),
            precio_unitario=1000,
            subtotal=2000,
        )

        response = self.client.get(
            reverse("productos_de_venta_devolucion", args=[self.venta.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {item["id"] for item in response.json()["productos"]},
            {self.detalle.pk, otro_detalle.pk},
        )

    def test_choice_de_venta_muestra_id_cantidad_monto_y_fecha_hora(self):
        response = self.client.get(reverse("crear_devolucion"))
        opciones = dict(response.context["form"].fields["venta"].choices)
        etiqueta = opciones[self.venta.pk]
        fecha_hora = timezone.localtime(self.venta.fecha_hora).strftime(
            "%d/%m/%Y %H:%M"
        )

        self.assertIn(f"Venta #{self.venta.pk}", etiqueta)
        self.assertIn("cantidad de productos: 3", etiqueta)
        self.assertIn("monto: $300", etiqueta)
        self.assertIn(fecha_hora, etiqueta)

    def test_busca_ventas_por_fecha_y_nombre_del_producto(self):
        producto_pera = Producto.objects.create(
            nombre="Pera verde",
            categoria=self.categoria,
            tipo_venta=Producto.TipoVenta.UNIDAD,
            precio_venta_con_iva=150,
        )
        lote_pera = Lote.objects.create(
            producto=producto_pera,
            numero_lote="L-002",
            cantidad_inicial=10,
            cantidad_disponible=10,
        )
        venta_pera = Venta.objects.create(
            usuario=self.admin,
            total_venta=150,
        )
        Detalle_Venta.objects.create(
            venta=venta_pera,
            producto=producto_pera,
            lote=lote_pera,
            tipo_item="UNI",
            cantidad_unidades=1,
            precio_unitario=150,
            subtotal=150,
        )
        venta_antigua = Venta.objects.create(
            usuario=self.admin,
            total_venta=100,
        )
        Detalle_Venta.objects.create(
            venta=venta_antigua,
            producto=self.producto,
            lote=self.lote,
            tipo_item="UNI",
            cantidad_unidades=1,
            precio_unitario=100,
            subtotal=100,
        )
        Venta.objects.filter(pk=venta_antigua.pk).update(
            fecha_hora=timezone.now() - timedelta(days=2)
        )

        response = self.client.get(
            reverse("buscar_ventas_devolucion"),
            {
                "fecha": timezone.localdate().isoformat(),
                "producto": "pera",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [venta["id"] for venta in response.json()["ventas"]],
            [venta_pera.pk],
        )
        self.assertIn(
            "cantidad de productos: 1",
            response.json()["ventas"][0]["label"],
        )
        self.assertIn("monto: $150", response.json()["ventas"][0]["label"])

        response = self.client.get(
            reverse("buscar_ventas_devolucion"),
            {"producto": "MANZANA"},
        )
        self.assertEqual(
            {venta["id"] for venta in response.json()["ventas"]},
            {self.venta.pk, venta_antigua.pk},
        )

    def test_no_permite_seleccionar_producto_de_otra_venta(self):
        otra_venta = Venta.objects.create(
            usuario=self.admin,
            total_venta=300,
        )

        response = self.client.post(
            reverse("crear_devolucion"),
            {
                "venta": otra_venta.pk,
                "detalle_venta": self.detalle.pk,
                "cantidad": 1,
                "motivo": "Producto defectuoso",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Devolucion.objects.exists())

    def test_no_permite_devolucion_de_producto_vendido_por_peso(self):
        producto_peso = Producto.objects.create(
            nombre="Papa",
            categoria=self.categoria,
            tipo_venta=Producto.TipoVenta.PESO,
            precio_venta_con_iva=1000,
        )
        lote_peso = Lote.objects.create(
            producto=producto_peso,
            numero_lote="P-001",
            cantidad_inicial=10,
            cantidad_disponible=8,
        )
        detalle_peso = Detalle_Venta.objects.create(
            venta=self.venta,
            producto=producto_peso,
            lote=lote_peso,
            tipo_item="PES",
            cantidad_kg=Decimal("2.0000"),
            precio_unitario=1000,
            subtotal=2000,
        )

        response = self.client.post(
            reverse("crear_devolucion"),
            {
                "venta": self.venta.pk,
                "detalle_venta": detalle_peso.pk,
                "cantidad": 1,
                "motivo": "Producto defectuoso",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Devolucion.objects.exists())

    def test_aceptar_descuenta_venta_y_restituye_al_lote_del_producto(self):
        devolucion = self._crear_devolucion()
        response = self.client.post(
            reverse("aceptar_devolucion", args=[devolucion.pk]),
            {
                "restituir_stock": "on",
                "lote": self.lote.pk,
                "cantidad": 2,
            },
        )

        self.assertRedirects(response, reverse("lista_devoluciones"))
        devolucion.refresh_from_db()
        self.venta.refresh_from_db()
        self.lote.refresh_from_db()
        self.assertEqual(devolucion.estado, Devolucion.EstadoDevolucion.ACEPTADA)
        self.assertEqual(self.venta.total_venta, 100)
        self.assertEqual(self.lote.cantidad_disponible, Decimal("9.0000"))
        self.assertEqual(devolucion.cantidad_restituida, 2)

        response = self.client.post(
            reverse("eliminar_devolucion", args=[devolucion.pk]),
        )
        self.assertRedirects(
            response,
            reverse("detalle_devolucion", args=[devolucion.pk]),
        )
        self.assertTrue(Devolucion.objects.filter(pk=devolucion.pk).exists())
        self.venta.refresh_from_db()
        self.assertEqual(self.venta.total_venta, 100)

    def test_no_restituye_stock_en_lote_de_otro_producto(self):
        devolucion = self._crear_devolucion()
        otro_producto = Producto.objects.create(
            nombre="Pera",
            categoria=self.categoria,
            tipo_venta=Producto.TipoVenta.UNIDAD,
            precio_venta_con_iva=120,
        )
        otro_lote = Lote.objects.create(
            producto=otro_producto,
            numero_lote="L-002",
            cantidad_inicial=10,
            cantidad_disponible=5,
        )

        response = self.client.post(
            reverse("aceptar_devolucion", args=[devolucion.pk]),
            {
                "restituir_stock": "on",
                "lote": otro_lote.pk,
                "cantidad": 1,
            },
        )

        self.assertEqual(response.status_code, 200)
        devolucion.refresh_from_db()
        self.venta.refresh_from_db()
        self.assertEqual(devolucion.estado, Devolucion.EstadoDevolucion.PENDIENTE)
        self.assertEqual(self.venta.total_venta, 300)

    def test_dar_de_baja_inactiva_el_lote_y_crea_registro(self):
        response = self.client.post(
            reverse("crear_baja"),
            {
                "lote": self.lote.pk,
                "motivo": "Producto dañado",
            },
        )

        self.assertRedirects(response, reverse("lista_bajas"))
        self.lote.refresh_from_db()
        baja = Baja.objects.get()
        self.assertEqual(self.lote.estado, "INA")
        self.assertEqual(baja.lote, self.lote)
        self.assertEqual(baja.producto, self.producto)

    def test_usuario_normal_puede_crear_listar_y_ver_devolucion_sin_aceptarla(self):
        empleado = User.objects.create_user(
            username="empleado",
            password="test-password",
        )
        rol_empleado, _ = Rol.objects.get_or_create(nombre="Empleado")
        Perfil.objects.create(user=empleado, rol=rol_empleado)
        self.client.force_login(empleado)

        self.assertEqual(
            self.client.get(reverse("crear_devolucion")).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(reverse("buscar_ventas_devolucion")).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(
                reverse("productos_de_venta_devolucion", args=[self.venta.pk])
            ).status_code,
            200,
        )

        response = self.client.post(
            reverse("crear_devolucion"),
            {
                "venta": self.venta.pk,
                "detalle_venta": self.detalle.pk,
                "cantidad": 1,
                "motivo": "Producto defectuoso",
            },
        )
        self.assertRedirects(response, reverse("lista_devoluciones"))
        devolucion = Devolucion.objects.get()

        response = self.client.get(reverse("lista_devoluciones"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            f'href="{reverse("detalle_devolucion", args=[devolucion.pk])}"',
        )
        self.assertNotContains(
            response,
            f'href="{reverse("aceptar_devolucion", args=[devolucion.pk])}"',
        )

        response = self.client.get(
            reverse("detalle_devolucion", args=[devolucion.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(
            response,
            f'href="{reverse("eliminar_devolucion", args=[devolucion.pk])}"',
        )

        response = self.client.get(
            reverse("aceptar_devolucion", args=[devolucion.pk])
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("inicio"))

    def test_usuario_normal_sigue_sin_acceso_a_bajas_ni_eliminar_devolucion(self):
        empleado = User.objects.create_user(
            username="empleado",
            password="test-password",
        )
        rol_empleado, _ = Rol.objects.get_or_create(nombre="Empleado")
        Perfil.objects.create(user=empleado, rol=rol_empleado)
        devolucion = self._crear_devolucion()
        self.client.force_login(empleado)

        routes = (
            ("lista_bajas", ()),
            ("crear_baja", ()),
            ("detalle_baja", (999999,)),
            ("eliminar_baja", (999999,)),
            ("eliminar_devolucion", (devolucion.pk,)),
        )
        for route_name, args in routes:
            with self.subTest(route=route_name):
                response = self.client.get(reverse(route_name, args=args))
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response["Location"], reverse("inicio"))

    def test_administrador_ve_la_accion_para_aceptar_devolucion(self):
        devolucion = self._crear_devolucion()

        response = self.client.get(reverse("lista_devoluciones"))

        self.assertContains(
            response,
            f'href="{reverse("aceptar_devolucion", args=[devolucion.pk])}"',
        )
