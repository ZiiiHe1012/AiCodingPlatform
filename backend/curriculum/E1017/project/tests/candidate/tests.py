from queries.models import DumbCategory
from django.test import SimpleTestCase


class CandidateTests(SimpleTestCase):
    def test_union_projection(self):
        first = DumbCategory.objects.values_list('pk', flat=True)
        other = DumbCategory.objects.filter(pk=1).values_list('pk', flat=True)
        self.assertTrue(first.union(other).ordered is False)
