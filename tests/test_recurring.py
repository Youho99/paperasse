from datetime import date
from decimal import Decimal

from paperasse import documents, recurring

OCT_4 = date(2026, 10, 4)


def _rule(client_id, **kw):
    return recurring.save_rule(recurring.Rule(client_id=client_id, description="Maintenance", unit_price=Decimal("350"), **kw))


def test_rule_reminds_previous_month_and_prefills_draft(my_account, client_id):
    _rule(client_id)
    [item] = recurring.due(OCT_4)
    assert (item.period, item.start, item.end) == ("2026-09", date(2026, 9, 1), date(2026, 9, 30))
    doc = documents.get(recurring.create_draft(item))
    assert doc.is_draft and doc.total == Decimal("350.00") and doc.service_start == date(2026, 9, 1)
    assert recurring.due(OCT_4) == []


def test_deleting_draft_brings_reminder_back(my_account, client_id):
    _rule(client_id)
    doc_id = recurring.create_draft(recurring.due(OCT_4)[0])
    documents.delete_draft(doc_id)
    assert len(recurring.due(OCT_4)) == 1


def test_skip_and_remind_day_and_pause(my_account, client_id):
    rule_id = _rule(client_id, remind_day=10)
    assert recurring.due(OCT_4) == []  # too early in the month
    [item] = recurring.due(date(2026, 10, 12))
    recurring.skip(item)
    assert recurring.due(date(2026, 10, 12)) == []
    rule = recurring.list_rules()[0]
    rule.active = False
    recurring.save_rule(rule)
    assert recurring.due(date(2026, 11, 12)) == []
    assert rule.id == rule_id


def test_mark_sent(make_draft):
    doc = documents.issue(make_draft(), date(2026, 10, 3))
    assert doc.sent_on is None
    documents.mark_sent(doc.id, date(2026, 10, 4))
    assert documents.get(doc.id).sent_on == date(2026, 10, 4)
    documents.unmark_sent(doc.id)
    assert documents.get(doc.id).sent_on is None
