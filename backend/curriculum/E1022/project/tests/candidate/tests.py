from django.http import HttpResponse
from django.middleware.security import SecurityMiddleware
from django.test import RequestFactory
from django.test import SimpleTestCase


class CandidateTests(SimpleTestCase):
    def test_synchronous_response(self):
        response = HttpResponse('ok')
        middleware = SecurityMiddleware(lambda request: response)
        self.assertIs(middleware(RequestFactory().get('/', secure=True)), response)
