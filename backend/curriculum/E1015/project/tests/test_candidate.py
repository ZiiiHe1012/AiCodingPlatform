import pytest


def test_single_class_marker():
    @pytest.mark.xfail("base")
    class Base:
        pass

    assert Base.pytestmark[0].args == ("base",)
