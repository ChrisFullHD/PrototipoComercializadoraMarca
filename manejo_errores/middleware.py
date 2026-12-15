from .error_views import error_page_for_status


def preserve_error_response(response):
    response._cm_preserve_error_response = True
    return response


class GenericErrorPageMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if (
            response.status_code < 400
            or getattr(response, '_cm_error_page', False)
            or getattr(response, '_cm_preserve_error_response', False)
        ):
            return response

        error_response = error_page_for_status(request, response.status_code)
        for header, value in response.headers.items():
            if header.lower() not in {'content-type', 'content-length'}:
                error_response[header] = value
        error_response.cookies.update(response.cookies)
        return error_response
