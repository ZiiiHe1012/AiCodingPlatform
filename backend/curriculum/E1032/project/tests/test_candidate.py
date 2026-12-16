from sympy import MatrixSymbol, ZeroMatrix


def test_zero_product_shape():
    a = MatrixSymbol('A', 2, 3)
    assert (a * ZeroMatrix(3, 4)).shape == (2, 4)
