import unittest
from marklab.collector import collection_plan
from marklab.registry import Mark, MarkDecorator, get_unpacked_marks, store_mark


class MarkerTests(unittest.TestCase):
    def test_function_keeps_decorators_and_order(self):
        def case():
            pass
        case.pytestmark = MarkDecorator(Mark('first', 'function'))
        store_mark(case, Mark('second', 'function'))
        self.assertEqual([m.name for m in get_unpacked_marks(case)], ['first', 'second'])

    def test_both_parents_contribute_after_child(self):
        spec = [
            ['Left', [], [['xfail', 'left']]],
            ['Right', [], [['xfail', 'right']]],
            ['Leaf', ['Left', 'Right'], [['xfail', 'leaf']]],
        ]
        self.assertEqual(collection_plan(spec)['Leaf'],
                         [['xfail', 'leaf'], ['xfail', 'left'], ['xfail', 'right']])

    def test_direct_mode_separates_inherited_marks_on_write(self):
        class Base:
            pytestmark = [Mark('owner', 'base')]
        class Child(Base):
            pass
        store_mark(Child, Mark('owner', 'child'))
        self.assertEqual(list(get_unpacked_marks(Child, consider_mro=False)), [Mark('owner', 'child')])
        self.assertEqual(Base.pytestmark, [Mark('owner', 'base')])
