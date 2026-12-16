from django.db.models import Prefetch
from prefetch_related.models import Author
from django.test import SimpleTestCase


class CandidateTests(SimpleTestCase):
    def test_preserve_slice(self):
        query = Author.objects.order_by('pk')[1:3]
        lookup = Prefetch('authors', queryset=query)
        self.assertEqual((lookup.queryset.query.low_mark, lookup.queryset.query.high_mark), (1, 3))
