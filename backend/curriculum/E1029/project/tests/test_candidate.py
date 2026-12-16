from sympy.combinatorics import Permutation


def test_inverse_preserves_mapping():
    cycle = Permutation([1, 2, 0])
    assert (~cycle)(cycle(1)) == 1
