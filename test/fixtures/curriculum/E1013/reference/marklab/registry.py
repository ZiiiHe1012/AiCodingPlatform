"""Reference implementation for the teaching project."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Mark:
    name: str
    value: str


@dataclass(frozen=True)
class MarkDecorator:
    mark: Mark


def get_unpacked_marks(obj, *, consider_mro=True):
    if isinstance(obj, type):
        owners = obj.__mro__ if consider_mro else (obj,)
        declared = [owner.__dict__.get("pytestmark", []) for owner in owners]
    else:
        declared = [getattr(obj, "pytestmark", [])]
    result = []
    for value in declared:
        for item in value if isinstance(value, list) else [value]:
            mark = getattr(item, "mark", item)
            if not isinstance(mark, Mark):
                raise TypeError(f"expected Mark, received {mark!r}")
            result.append(mark)
    return result


def store_mark(obj, mark):
    if not isinstance(mark, Mark):
        raise TypeError("expected Mark")
    obj.pytestmark = [*get_unpacked_marks(obj, consider_mro=False), mark]
