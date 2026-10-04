from datetime import date

from paperasse import figures, rules


def test_legal_rate_override_and_staleness():
    assert figures.legal_rate(date(2026, 10, 4)) == (2.75, True)
    rate, known = figures.legal_rate(date(2027, 2, 1))
    assert not known and rate == 2.75  # falls back to the latest known rate
    assert any("1er semestre 2027" in m for m in figures.stale(date(2027, 2, 1)))
    figures.set_legal_rate(2027, 1, 3.1)
    assert figures.legal_rate(date(2027, 2, 1)) == (3.1, True)
    assert figures.legal_rates()[(2027, 1)] == (3.1, "toi")
    assert not any("intérêt légal" in m for m in figures.stale(date(2027, 2, 1)))


def test_thresholds_override_and_yearly_check():
    assert figures.category("bnc").vat_threshold == rules.CATEGORIES["bnc"].vat_threshold
    figures.set_thresholds("bnc", {"vat_threshold": 38_000, "vat_threshold_high": 41_250, "micro_ceiling": 83_600})
    assert figures.category("bnc").vat_threshold == 38_000
    assert figures.stale(date(2026, 10, 4)) == []
    assert len(figures.stale(date(2027, 1, 5))) == 3  # new year: legal rate, URSSAF and thresholds to check
    figures.mark_verified("urssaf", 2027)
    figures.mark_verified("thresholds", 2027)
    figures.set_legal_rate(2027, 1, 3.0)
    assert figures.stale(date(2027, 1, 5)) == []
