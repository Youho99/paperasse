from datetime import date
from decimal import Decimal

from paperasse import documents, reminders


def test_penalties_and_levels(make_draft):
    doc = documents.issue(make_draft(amount="1000"), date(2026, 7, 1))  # due 31/07/2026
    today = date(2026, 10, 4)  # 65 days late
    p = reminders.penalties(doc, today)
    assert p.days_late == 65 and p.rate == 8.25 and p.rate_known
    assert p.interest == Decimal("14.69")  # 1000 * 8.25% * 65/365
    assert p.recovery_fee == Decimal("40")
    assert reminders.suggested_level(doc, today) == 3
    text = reminders.draft(doc, 3, today).body
    assert "1 054,69 €" in text and "mets en demeure" in text


def test_reminder_history_does_not_count_as_sent(make_draft):
    doc = documents.issue(make_draft(), date(2026, 8, 1))
    reminders.record(doc.id, 1, date(2026, 9, 5))
    assert reminders.history(doc.id) == [(1, date(2026, 9, 5))]
    assert documents.get(doc.id).sent_on is None
    assert reminders.suggested_level(doc, date(2026, 9, 6)) == 2
