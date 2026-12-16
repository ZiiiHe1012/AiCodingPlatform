from xarray import Dataset


def test_coordinate_count():
    data = Dataset({'score': ('x', [2, 4])}, coords={'x': ['a', 'b']})
    result = data.reset_index('x')
    assert set(result.coords) == {'x'}
    assert list(result.data_vars) == ['score']
