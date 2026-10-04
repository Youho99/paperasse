from datetime import date

from paperasse import account


def test_acre_end_and_rates():
    acc = account.Account(category="bnc", social_rate=25.6, cfp_rate=0.2, acre=True, activity_start="2026-08-15")
    assert acc.acre_end() == date(2027, 6, 30)  # Q3 2026 start -> end of Q2 2027
    assert acc.acre_reduction() == 0.25  # started after 01/07/2026
    assert round(acc.rate_on(date(2026, 9, 1)), 2) == round(25.6 * 0.75 + 0.2, 2)
    assert acc.rate_on(date(2027, 7, 1)) == acc.total_rate
    acc.activity_start = "2026-01-10"
    assert acc.acre_end() == date(2026, 12, 31) and acc.acre_reduction() == 0.5
    acc.acre = False
    assert acc.acre_end() is None and acc.rate_on(date(2026, 3, 1)) == acc.total_rate
