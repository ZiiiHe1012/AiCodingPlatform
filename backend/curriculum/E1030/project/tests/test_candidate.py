from unittest.mock import patch

from sympy import S
from sympy.stats import Arcsin, Uniform, cdf
from sympy.stats.crv import SingleContinuousDistribution


def test_arcsin_without_general_integration():
    distribution = Arcsin("X", -2, 4)
    with patch.object(SingleContinuousDistribution, "compute_cdf",
                      side_effect=AssertionError("Arcsin CDF still falls back to general integration")):
        assert cdf(distribution)(1) == S.Half


def test_uniform_midpoint():
    assert cdf(Uniform("U", 1, 5))(3) == S.Half
