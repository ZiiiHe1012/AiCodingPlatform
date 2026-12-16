from django.db.models.fields.json import compile_json_path
from django.test import SimpleTestCase


class CandidateTests(SimpleTestCase):
    def test_intermediate_array_index(self):
        self.assertIn('[0]', compile_json_path(['items', '0', 'name']))
