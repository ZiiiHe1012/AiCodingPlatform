import unittest
from modroots.solver import nthroot_mod


class RootTests(unittest.TestCase):
    def test_existing_prime_case(self):
        self.assertEqual(nthroot_mod(11, 4, 19), 8)
        self.assertEqual(nthroot_mod(11, 4, 19, True), [8, 11])

    def test_zero_from_a_multiple_of_prime(self):
        self.assertEqual(nthroot_mod(17 * 17, 5, 17), 0)

    def test_composite_with_multiple_roots(self):
        self.assertEqual(nthroot_mod(16, 5, 36, True), [4, 22])

    def test_small_moduli_against_definition(self):
        for modulus in range(2, 24):
            for n in range(1, 6):
                for a in range(-1, modulus):
                    expected = [r for r in range(modulus) if pow(r, n, modulus) == a % modulus]
                    self.assertEqual(nthroot_mod(a, n, modulus, True), expected, (a, n, modulus))
                    self.assertEqual(nthroot_mod(a, n, modulus), min(expected, default=None))
