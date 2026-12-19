"""Course baseline for the nthroot_mod zero-residue and composite-modulus defects."""
from .factors import factor_powers


def nthroot_mod(a, n, modulus, all_roots=False):
    if type(a) is not int or type(n) is not int or type(modulus) is not int or n < 1 or modulus < 2:
        raise ValueError("expected integer a, positive integer n and modulus >= 2")
    if factor_powers(modulus) != [(modulus, 1)]:
        raise NotImplementedError("composite modulus")
    roots = [x for x in range(1, modulus) if pow(x, n, modulus) == a % modulus]
    if all_roots:
        return roots
    return min(roots, default=None)
