"""Checksum validation for French/EU business identifiers (catches typos before they reach an invoice)."""
import re


def digits(value: str) -> str:
    return re.sub(r"\D", "", value or "")


def luhn_ok(number: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(number)):
        n = int(ch)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def is_valid_siren(value: str) -> bool:
    d = digits(value)
    return len(d) == 9 and luhn_ok(d)


def is_valid_siret(value: str) -> bool:
    d = digits(value)
    if len(d) != 14:
        return False
    # La Poste SIRETs use a different rule (sum of digits divisible by 5)
    if d.startswith("356000000"):
        return sum(int(c) for c in d) % 5 == 0
    return luhn_ok(d)


def normalize_iban(value: str) -> str:
    return re.sub(r"\s", "", value or "").upper()


def is_valid_iban(value: str) -> bool:
    iban = normalize_iban(value)
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{10,30}", iban):
        return False
    rearranged = iban[4:] + iban[:4]
    numeric = "".join(str(int(ch, 36)) for ch in rearranged)
    return int(numeric) % 97 == 1


def is_valid_bic(value: str) -> bool:
    return bool(re.fullmatch(r"[A-Z]{4}[A-Z]{2}[A-Z0-9]{2}([A-Z0-9]{3})?", (value or "").strip().upper()))


def is_valid_fr_vat(value: str) -> bool:
    """French VAT number: FR + 2-char key + SIREN."""
    v = re.sub(r"\s", "", value or "").upper()
    m = re.fullmatch(r"FR(\d{2})(\d{9})", v)
    if not m:
        return False
    key, siren = int(m.group(1)), int(m.group(2))
    return key == (12 + 3 * (siren % 97)) % 97


def format_siret(value: str) -> str:
    d = digits(value)
    return f"{d[:3]} {d[3:6]} {d[6:9]} {d[9:]}" if len(d) == 14 else value


def format_siren(value: str) -> str:
    d = digits(value)
    return f"{d[:3]} {d[3:6]} {d[6:]}" if len(d) == 9 else value


def format_iban(value: str) -> str:
    iban = normalize_iban(value)
    return " ".join(iban[i:i + 4] for i in range(0, len(iban), 4))
