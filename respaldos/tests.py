from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from usuarios.models import Perfil, Rol
from .forms import RestoreDatabaseForm
from .models import Respaldos


class RespaldoPageTests(TestCase):
    def setUp(self):
        self.admin_role, _ = Rol.objects.get_or_create(nombre='Administrador')
        self.employee_role, _ = Rol.objects.get_or_create(nombre='Empleado')

        self.admin = User.objects.create_user(username='backup-admin', password='test-pass')
        Perfil.objects.create(user=self.admin, rol=self.admin_role)

        self.employee = User.objects.create_user(username='backup-employee', password='test-pass')
        Perfil.objects.create(user=self.employee, rol=self.employee_role)

    def test_administrator_can_view_backup_page(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('lista_respaldos'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Respaldos de base de datos')
        self.assertContains(response, 'SQLite')

    @patch('respaldos.views._list_snapshots')
    def test_backup_history_is_paginated_by_ten(self, list_snapshots):
        list_snapshots.return_value = [
            {
                'filename': f'database-backup-20261213-1000{index:02d}-a1b2c3d4.sqlite3',
                'storage_path': f'respaldos/backup-{index}.sqlite3',
                'size': 1024,
                'modified': None,
            }
            for index in range(11)
        ]
        self.client.force_login(self.admin)

        first_page = self.client.get(reverse('lista_respaldos'))
        second_page = self.client.get(
            reverse('lista_respaldos'),
            {'page': 2},
        )

        self.assertEqual(len(first_page.context['respaldos']), 10)
        self.assertEqual(first_page.context['page_obj'].paginator.count, 11)
        self.assertEqual(second_page.context['page_obj'].number, 2)
        self.assertEqual(len(second_page.context['respaldos']), 1)
        self.assertContains(first_page, 'Página 1 de 2')
        self.assertContains(second_page, 'Página 2 de 2')

    def test_employee_cannot_view_backup_page(self):
        self.client.force_login(self.employee)
        response = self.client.get(reverse('lista_respaldos'))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], '/')

    def test_employee_is_redirected_from_every_backup_action(self):
        self.client.force_login(self.employee)
        requests = (
            ('get', reverse('lista_respaldos')),
            ('post', reverse('crear_respaldo')),
            (
                'get',
                reverse(
                    'descargar_respaldo',
                    args=['database-backup-20261213-100000-a1b2c3d4.sqlite3'],
                ),
            ),
            ('post', reverse('restaurar_respaldo')),
        )

        for method, url in requests:
            with self.subTest(method=method, url=url):
                response = getattr(self.client, method)(url)
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response['Location'], reverse('inicio'))

    def test_user_without_profile_is_redirected_instead_of_getting_404(self):
        user = User.objects.create_user(
            username='backup-user-without-profile',
            password='test-pass',
        )
        self.client.force_login(user)

        response = self.client.get(reverse('lista_respaldos'))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], reverse('inicio'))

    def test_restore_form_rejects_csv_files(self):
        archivo = SimpleUploadedFile(
            'export.csv',
            b'id,nombre\n1,producto',
            content_type='text/csv',
        )
        form = RestoreDatabaseForm(
            data={'confirmar': 'on'},
            files={'respaldo': archivo},
        )

        self.assertFalse(form.is_valid())
        self.assertIn('respaldo', form.errors)

    def test_restore_form_requires_confirmation(self):
        archivo = SimpleUploadedFile(
            'backup.sqlite3',
            b'SQLite format 3\x00',
            content_type='application/octet-stream',
        )
        form = RestoreDatabaseForm(files={'respaldo': archivo})

        self.assertFalse(form.is_valid())
        self.assertIn('confirmar', form.errors)

    def test_backup_storage_uses_protected_download_route(self):
        storage = Respaldos._meta.get_field('respaldo').storage

        self.assertEqual(
            storage.url('respaldos/database-backup-20261211-111000-a1b2c3d4.sqlite3'),
            '/respaldos/descargar/database-backup-20261211-111000-a1b2c3d4.sqlite3/',
        )
