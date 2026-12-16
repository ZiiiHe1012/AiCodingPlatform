from datetime import timedelta

from django.db.models import DurationField, Value
from django.test import SimpleTestCase


class CandidateTests(SimpleTestCase):
    def test_explicit_duration(self):
        value = Value(timedelta(hours=1), output_field=DurationField())
        self.assertIsInstance(value.output_field, DurationField)
