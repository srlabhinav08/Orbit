from orbit.analysis import _num

def test_numeric_normalization():
    assert _num("12.5") == 12.5
    assert _num("bad") is None
