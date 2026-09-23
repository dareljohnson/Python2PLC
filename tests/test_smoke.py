import p2plc


def test_version_is_exposed() -> None:
    assert p2plc.__version__ == "0.1.0"
