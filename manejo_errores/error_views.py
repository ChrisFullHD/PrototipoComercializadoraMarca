from django.http import HttpResponse
from django.template.loader import render_to_string


ERROR_DETAILS = {
    400: (
        'Solicitud no válida',
        'No pudimos procesar la solicitud. Revisa los datos e inténtalo nuevamente.',
    ),
    403: (
        'Acceso denegado',
        'No tienes permiso para acceder a esta página o realizar esta acción.',
    ),
    404: (
        'Página no encontrada',
        'No encontramos la página solicitada. Revisa la dirección o vuelve al inicio.',
    ),
    500: (
        'Ocurrió un problema interno',
        'No pudimos completar la solicitud. Inténtalo nuevamente más tarde.',
    ),
}


def _render_error(status_code, title, message):
    content = render_to_string(
        'errores/base_error.html',
        {
            'error_code': status_code,
            'error_title': title,
            'error_message': message,
        },
    )
    response = HttpResponse(content, status=status_code)
    response._cm_error_page = True
    return response


def generic_error(request, status_code):
    return _render_error(
        status_code,
        'Se ha producido un error',
        'No pudimos completar la solicitud. Inténtalo nuevamente más tarde.',
    )


def error_page_for_status(request, status_code):
    if status_code in ERROR_DETAILS:
        title, message = ERROR_DETAILS[status_code]
        return _render_error(status_code, title, message)
    return generic_error(request, status_code)


def bad_request(request, exception):
    return error_page_for_status(request, 400)


def permission_denied(request, exception):
    return error_page_for_status(request, 403)


def page_not_found(request, exception):
    return error_page_for_status(request, 404)


def server_error(request):
    return error_page_for_status(request, 500)
