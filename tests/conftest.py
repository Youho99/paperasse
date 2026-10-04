from datetime import date
from decimal import Decimal

import pytest

from paperasse import account, clients, documents


@pytest.fixture(autouse=True)
def tmp_data_dir(tmp_path, monkeypatch):
    """Every test gets its own empty data folder: real data is never touched."""
    monkeypatch.setenv("PAPERASSE_DATA_DIR", str(tmp_path / "data"))
    return tmp_path / "data"


@pytest.fixture
def my_account():
    acc = account.Account(
        name="Jeanne Exemple", address_line1="1 rue de la Paix", postcode="75002", city="Paris",
        siret="732 829 320 00074", bank_holder="Jeanne Exemple",
        iban="FR76 3000 6000 0112 3456 7890 189", bic="AGRIFRPP", email="jeanne@example.com",
    )
    account.save(acc)
    return acc


@pytest.fixture
def client_id():
    return clients.save(clients.Client(
        name="ACME SAS", address_line1="2 avenue des Tests", postcode="69001", city="Lyon",
        siren="732 829 320", vat_number="FR44732829320",
    ))


@pytest.fixture
def make_draft(my_account, client_id):
    def _make(amount="350", qty="1", kind="invoice"):
        doc = documents.Document(
            kind=kind, client_id=client_id, service_start=date(2026, 9, 1), service_end=date(2026, 9, 30),
            payment_days=30, lines=[documents.Line("Développement logiciel", Decimal(qty), "day", Decimal(amount))],
        )
        return documents.save_draft(doc)
    return _make
