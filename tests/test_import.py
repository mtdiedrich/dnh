import dnh

def test_version_exists():
    assert hasattr(dnh, '__version__')