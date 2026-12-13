from sympy.ntheory.residue_ntheory import nthroot_mod


def test_existing_prime_modulus():
    assert nthroot_mod(1801, 11, 2663) == 44
