from django.db.migrations import AlterUniqueTogether
from django.db.migrations.optimizer import MigrationOptimizer
from django.test import SimpleTestCase


class CandidateTests(SimpleTestCase):
    def test_consecutive_constraints(self):
        first = AlterUniqueTogether('Entry', {('owner', 'name')})
        second = AlterUniqueTogether('Entry', {('owner', 'slug')})
        self.assertEqual(MigrationOptimizer().optimize([first, second], 'app'), [second])
