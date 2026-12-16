from django.db.models import Value
from aggregation.models import Author
from django.test import SimpleTestCase


class CandidateTests(SimpleTestCase):
    def test_annotation_survives_filter(self):
        query = Author.objects.annotate(rank=Value(1))
        filtered = query.filter(rank=1)
        self.assertIn('rank', filtered.query.annotations)
        self.assertIn('rank', query.query.annotations)
