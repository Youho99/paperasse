"""Maintainer check: compare the defaults in paperasse/rules.py with the URSSAF's official open-source rules.

Usage:  python scripts/check_rules.py
Exit code 0 when everything matches, 1 when rules.py needs an update (the report says what), 2 on error.
Also run monthly by .github/workflows/check-rules.yml, which opens an issue when something differs.
"""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from paperasse import official, rules  # noqa: E402


def main() -> int:
    try:
        version, data = official.download()
        today = date.today()
        checks = [(today, official.figures_on(data, today, version)),
                  (date(today.year + 1, 1, 1), official.figures_on(data, date(today.year + 1, 1, 1), version))]
    except (OSError, ValueError) as err:
        print(f"ERROR: could not read the official rules: {err}")
        return 2

    diffs = []
    for on, fig in checks:
        for key, cat in rules.CATEGORIES.items():
            if abs(cat.social_rate - fig.social_rate[key]) > 0.001:
                diffs.append(f"| {on} | {key} | social_rate | {cat.social_rate} | {fig.social_rate[key]} |")
            if cat.micro_ceiling != fig.micro_ceiling[key]:
                diffs.append(f"| {on} | {key} | micro_ceiling | {cat.micro_ceiling} | {fig.micro_ceiling[key]} |")

    print(f"Official rules: modele-social v{version}")
    if not diffs:
        print("OK: rules.py matches the official figures (today and next January 1st).")
        return 0
    print("rules.py differs from the official figures:\n")
    print("| Date | Category | Field | rules.py | Official |\n|---|---|---|---|---|")
    print("\n".join(diffs))
    print("\nUpdate paperasse/rules.py (and DEFAULTS_YEAR), run the tests, commit.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
