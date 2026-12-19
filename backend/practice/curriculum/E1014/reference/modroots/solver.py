"""Reference implementation. Lift locally and combine coprime components by CRT."""
from .factors import factor_powers


def prime_power_roots(a, n, p, exponent):
    power = p
    roots = [r for r in range(p) if pow(r, n, p) == a % p]
    for _ in range(1, exponent):
        next_power = power * p
        lifted = []
        for root in roots:
            slope = n * pow(root, n - 1, p) % p
            error = (pow(root, n, next_power) - a % next_power) // power
            if slope:
                digit = -error * pow(slope, -1, p) % p
                lifted.append(root + digit * power)
            elif error % p == 0:
                lifted.extend(root + digit * power for digit in range(p))
        roots = lifted
        power = next_power
    return roots


def nthroot_mod(a, n, modulus, all_roots=False):
    if type(a) is not int or type(n) is not int or type(modulus) is not int or n < 1 or modulus < 2:
        raise ValueError("expected integer a, positive integer n and modulus >= 2")
    roots, covered = [0], 1
    for p, exponent in factor_powers(modulus):
        power = p ** exponent
        local = prime_power_roots(a, n, p, exponent)
        if not local:
            roots = []
            break
        inverse = pow(covered, -1, power)
        roots = [left + covered * ((right - left) * inverse % power)
                 for left in roots for right in local]
        covered *= power
    if all_roots:
        return sorted(roots)
    return min(roots, default=None)
