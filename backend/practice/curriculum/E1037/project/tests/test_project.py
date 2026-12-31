import copy
import unittest
from inbox import accepted


class InboxTests(unittest.TestCase):
    def test_retry_within_tenant_keeps_first(self):
        events = [{"tenant": "a", "id": "1", "payload": "first"}, {"tenant": "a", "id": "1", "payload": "retry"}]
        before = copy.deepcopy(events)
        self.assertEqual(accepted(events), events[:1])
        self.assertEqual(events, before)

    def test_same_id_in_different_tenants_is_independent(self):
        events = [{"tenant": "a", "id": "1", "payload": "A"}, {"tenant": "b", "id": "1", "payload": "B"}]
        self.assertEqual(accepted(events), events)

    def test_empty(self):
        self.assertEqual(accepted([]), [])
