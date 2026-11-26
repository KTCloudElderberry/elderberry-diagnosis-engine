from slo import availability, is_slo_met


def test_availability():
    assert availability(5, 10) == 0.5
    assert availability(5, 0) is None
    assert availability(0, 10) == 0.0


def test_is_slo_met():
    assert is_slo_met(0.95, 0.9) is True
    assert is_slo_met(0.85, 0.9) is False
    assert is_slo_met(None, 0.9) is False