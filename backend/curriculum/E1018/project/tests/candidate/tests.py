from django.db import models
from django.test import SimpleTestCase


class CandidateTests(SimpleTestCase):
    def test_explicit_choices(self):
        field = models.IntegerField(choices=[(2, 'Two'), (1, 'One')])
        self.assertEqual(list(field.get_choices(include_blank=False)), [(2, 'Two'), (1, 'One')])
