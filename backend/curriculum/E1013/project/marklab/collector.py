"""Build a plugin hierarchy and produce a JSON-serializable collection plan."""
from .registry import Mark, get_unpacked_marks, store_mark


def collection_plan(declarations):
    classes = {}
    for name, parents, marks in declarations:
        bases = tuple(classes[parent] for parent in parents)
        cls = type(name, bases, {})
        for mark_name, value in marks:
            store_mark(cls, Mark(mark_name, value))
        classes[name] = cls

    plan = {}
    for name, cls in classes.items():
        plan[name] = [[mark.name, mark.value] for mark in get_unpacked_marks(cls)]
    return plan
