from sympy import MatrixSymbol


def test_matrix_sum():
    a = MatrixSymbol('A', 2, 3)
    b = MatrixSymbol('B', 2, 3)
    assert str(a + b) == 'A + B'
