from django.db.models.deletion import Collector
from django.test import SimpleTestCase


class CandidateTests(SimpleTestCase):
    def test_empty_collection(self):
        collector = Collector(using='default')
        self.assertEqual(collector.fast_deletes, [])
