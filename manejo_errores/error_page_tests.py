from django.core.exceptions import PermissionDenied, SuspiciousOperation
from django.http import HttpResponse, JsonResponse
from django.test import SimpleTestCase, override_settings
from django.urls import path

from .middleware import preserve_error_response


def raise_bad_request(request):
    raise SuspiciousOperation


def raise_permission_denied(request):
    raise PermissionDenied


def raise_server_error(request):
    raise RuntimeError('Test server error')


def return_unhandled_error_status(request):
    return HttpResponse('Original response', status=418, headers={'X-Test': 'kept'})


def return_preserved_error_response(request):
    return preserve_error_response(
        JsonResponse({'error': 'Invalid input'}, status=400)
    )


urlpatterns = [
    path('bad-request/', raise_bad_request),
    path('forbidden/', raise_permission_denied),
    path('server-error/', raise_server_error),
    path('unhandled-status/', return_unhandled_error_status),
    path('preserved-error/', return_preserved_error_response),
]

handler400 = 'manejo_errores.error_views.bad_request'
handler403 = 'manejo_errores.error_views.permission_denied'
handler404 = 'manejo_errores.error_views.page_not_found'
handler500 = 'manejo_errores.error_views.server_error'


@override_settings(
    DEBUG=False,
    ROOT_URLCONF='manejo_errores.error_page_tests',
)
class ErrorPageTests(SimpleTestCase):
    def test_bad_request_shows_friendly_message_and_code(self):
        response = self.client.get('/bad-request/')

        self.assertEqual(response.status_code, 400)
        self.assertContains(response, 'No pudimos procesar la solicitud', status_code=400)
        self.assertContains(response, '(400)', status_code=400)

    def test_permission_error_shows_friendly_message_and_code(self):
        response = self.client.get('/forbidden/')

        self.assertEqual(response.status_code, 403)
        self.assertContains(response, 'No tienes permiso', status_code=403)
        self.assertContains(response, '(403)', status_code=403)

    def test_missing_page_shows_friendly_message_and_code(self):
        response = self.client.get('/missing-page/')

        self.assertEqual(response.status_code, 404)
        self.assertContains(response, 'No encontramos la página', status_code=404)
        self.assertContains(response, '(404)', status_code=404)

    @override_settings(ROOT_URLCONF='ComercializadoraMarca.urls')
    def test_project_urlconf_uses_the_error_template(self):
        response = self.client.get('/this-page-does-not-exist/')

        self.assertEqual(response.status_code, 404)
        self.assertContains(response, '(404)', status_code=404)

    @override_settings(
        DEBUG=True,
        ROOT_URLCONF='ComercializadoraMarca.urls',
        ALLOWED_HOSTS=['testserver'],
    )
    def test_project_404_uses_custom_template_in_debug_mode(self):
        response = self.client.get('/missing-while-debugging/')

        self.assertEqual(response.status_code, 404)
        self.assertContains(response, 'No encontramos la página', status_code=404)
        self.assertContains(response, '(404)', status_code=404)

    def test_server_error_shows_friendly_message_and_code(self):
        self.client.raise_request_exception = False
        response = self.client.get('/server-error/')

        self.assertEqual(response.status_code, 500)
        self.assertContains(response, 'No pudimos completar la solicitud', status_code=500)
        self.assertContains(response, '(500)', status_code=500)

    def test_unhandled_status_uses_generic_error_page_and_preserves_status(self):
        response = self.client.get('/unhandled-status/')

        self.assertEqual(response.status_code, 418)
        self.assertContains(response, 'Se ha producido un error', status_code=418)
        self.assertContains(response, '(418)', status_code=418)
        self.assertEqual(response['X-Test'], 'kept')

    def test_preserved_error_response_keeps_its_original_content(self):
        response = self.client.get('/preserved-error/')

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {'error': 'Invalid input'})
