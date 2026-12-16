"""Prime powers of a positive modulus, as (prime, exponent) pairs."""


def factor_powers(modulus):
    factors = []
    divisor = 2
    while divisor * divisor <= modulus:
        exponent = 0
        while modulus % divisor == 0:
            modulus //= divisor
            exponent += 1
        if exponent:
            factors.append((divisor, exponent))
        divisor = 3 if divisor == 2 else divisor + 2
    if modulus > 1:
        factors.append((modulus, 1))
    return factors
