from queries.models import DumbCategory
from django.test import SimpleTestCase


class CandidateTests(SimpleTestCase):
    def test_simple_union_keeps_original(self):
        left = DumbCategory.objects.filter(pk=1)
        before = str(left.query)
        combined = left | DumbCategory.objects.filter(pk=2)
        self.assertIn('OR', str(combined.query))
        self.assertEqual(str(left.query), before)
