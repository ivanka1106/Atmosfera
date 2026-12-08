from django.utils import translation
class UkrainianMiddleware:
    def __init__(self, get_response): self.get_response = get_response
    def __call__(self, request):
        with translation.override('uk'):
            request.LANGUAGE_CODE = 'uk'
            return self.get_response(request)
