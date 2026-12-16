from django.db import models
from django.test import SimpleTestCase


class CandidateTests(SimpleTestCase):
    def test_ordinary_relation(self):
        field = models.OneToOneField('app.Document', on_delete=models.CASCADE)
        self.assertFalse(field.remote_field.parent_link)
