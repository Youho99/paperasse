"""'Taux & seuils': figures that change over time, with step-by-step instructions to check them."""
from datetime import date

import streamlit as st

from paperasse import account, figures, official, rules
from paperasse.money import fmt_eur

LEGAL_RATE_URL = "https://www.service-public.fr/particuliers/vosdroits/F783"
URSSAF_SIMULATOR_URL = "https://mon-entreprise.urssaf.fr/simulateurs/auto-entrepreneur"
VAT_URL = "https://www.service-public.fr/professionnels-entreprises/vosdroits/F21746"
MICRO_URL = "https://www.service-public.fr/professionnels-entreprises/vosdroits/F32353"


def _status(ok: bool, text: str) -> None:
    st.markdown(f":green[:material/check_circle: {text}]" if ok else f":orange[:material/warning: {text}]")


def render():
    st.title("Taux & seuils")
    st.caption("Ces chiffres changent avec la loi (chaque semestre ou chaque année). Paperasse est livré avec des "
               "valeurs vérifiées ; ici tu peux les compléter ou les corriger sans toucher au code.")
    today = date.today()
    for message in figures.stale(today):
        st.warning(message, icon=":material/update:")
    _legal_rate_card(today)
    _urssaf_card(today)
    _thresholds_card(today)


def _legal_rate_card(today: date) -> None:
    with st.container(border=True):
        st.markdown("#### :material/percent: Taux de l'intérêt légal")
        st.caption("Sert à calculer les pénalités de retard (3 fois ce taux) dans les relances. Publié chaque "
                   "semestre : fin juin pour le 2e semestre, fin décembre pour le 1er.")
        rate, known = figures.legal_rate(today)
        year, sem = figures.semester_of(today)
        _status(known, f"Semestre en cours ({sem}/{year}) : {rate:.2f} %" if known
                else f"Semestre en cours ({sem}/{year}) : non renseigné, dernier taux connu utilisé ({rate:.2f} %)")
        st.dataframe(
            [{"Semestre": f"{s}{'er' if s == 1 else 'e'} semestre {y}", "Taux": f"{r:.2f} %",
              "Pénalités (×3)": f"{r * rules.LATE_PENALTY_MULTIPLIER:.2f} %", "Source": src}
             for (y, s), (r, src) in sorted(figures.legal_rates().items(), reverse=True)],
            hide_index=True, width="stretch",
        )
        with st.expander("Marche à suivre", icon=":material/help:", expanded=not known):
            st.markdown(
                f"1. Ouvre la page officielle [Calcul de l'intérêt légal (service-public.fr)]({LEGAL_RATE_URL}).\n"
                "2. Repère le tableau des taux et le semestre voulu.\n"
                "3. Prends le taux **« pour tous les autres cas »** (toi, tu es un professionnel), "
                "**pas** celui des particuliers (créancier personne physique).\n"
                "4. Saisis-le ci-dessous. Exemple : 2e semestre 2026 → **2,75 %**."
            )
        with st.form("legal_rate"):
            c1, c2, c3 = st.columns(3)
            y = c1.number_input("Année", 2020, 2100, year)
            s = c2.selectbox("Semestre", [1, 2], index=sem - 1, format_func=lambda v: f"{v}{'er' if v == 1 else 'e'}")
            r = c3.number_input("Taux (%)", 0.0, 20.0, 0.0, 0.01, format="%.2f")
            if st.form_submit_button("Enregistrer", type="primary", icon=":material/save:"):
                if r <= 0:
                    st.error("Indique un taux supérieur à 0.")
                else:
                    figures.set_legal_rate(int(y), int(s), float(r))
                    st.toast("Taux enregistré", icon=":material/check:")
                    st.rerun()


def _urssaf_card(today: date) -> None:
    acc = account.load()
    cat = rules.CATEGORIES[acc.category]
    with st.container(border=True):
        st.markdown("#### :material/assured_workload: Taux de cotisations URSSAF")
        verified = figures.verified_year("urssaf")
        _status(verified >= today.year, f"Vérifiés pour {verified}")
        st.markdown(f"Catégorie : **{cat.label}** · cotisations sociales **{acc.social_rate:.1f} %** · "
                    f"formation pro. **{acc.cfp_rate:.1f} %**"
                    + (f" · versement libératoire **{acc.vl_rate:.1f} %**" if acc.versement_liberatoire else ""))
        with st.expander("Marche à suivre", icon=":material/help:", expanded=verified < today.year):
            st.markdown(
                f"1. Ouvre le [simulateur officiel de l'URSSAF]({URSSAF_SIMULATOR_URL}) (ou ton espace "
                "autoentrepreneur.urssaf.fr, rubrique taux).\n"
                "2. Choisis ton activité (pour toi : *libérale non réglementée*, BNC) et regarde le détail des "
                "cotisations : taux de cotisations sociales, de formation professionnelle (CFP) et, si tu l'as "
                "choisi, du versement libératoire.\n"
                "3. Si un taux a changé, corrige-le dans **Mon compte → URSSAF → Modifier**.\n"
                "4. Reviens ici et clique sur « Taux vérifiés »."
            )
        _official_check(acc, today)
        if st.button(f"Taux vérifiés pour {today.year}", icon=":material/task_alt:", key="verify_urssaf",
                     disabled=verified >= today.year):
            figures.mark_verified("urssaf", today.year)
            st.toast("Taux marqués comme vérifiés", icon=":material/check:")
            st.rerun()


def _thresholds_card(today: date) -> None:
    acc = account.load()
    cat = figures.category(acc.category)
    defaults = rules.CATEGORIES[acc.category]
    with st.container(border=True):
        st.markdown("#### :material/trending_up: Seuils de chiffre d'affaires")
        verified = figures.verified_year("thresholds")
        _status(verified >= today.year, f"Vérifiés pour {verified}")
        st.dataframe(
            [{"Seuil": label, "Valeur": fmt_eur(getattr(cat, key)),
              "Source": "toi" if getattr(cat, key) != getattr(defaults, key) else "Paperasse"}
             for key, label in figures.THRESHOLD_FIELDS.items()],
            hide_index=True, width="stretch",
        )
        with st.expander("Marche à suivre", icon=":material/help:", expanded=verified < today.year):
            st.markdown(
                f"1. **Franchise de TVA** : ouvre [Franchise en base de TVA (service-public.fr)]({VAT_URL}). "
                "Pour des prestations de services, relève le seuil « de base » et le seuil « majoré » "
                "(2026 : 37 500 € et 41 250 €).\n"
                f"2. **Plafond micro** : ouvre [Dépassement des seuils (service-public.fr)]({MICRO_URL}). "
                "Pour des prestations de services, relève le plafond (2026 : 83 600 €).\n"
                "3. Si un chiffre a changé, corrige-le ci-dessous.\n"
                "4. Clique sur « Seuils vérifiés »."
            )
        with st.form("thresholds"):
            cols = st.columns(len(figures.THRESHOLD_FIELDS))
            values = {key: col.number_input(label, 0, 1_000_000, int(getattr(cat, key)), 100)
                      for col, (key, label) in zip(cols, figures.THRESHOLD_FIELDS.items())}
            if st.form_submit_button("Enregistrer les seuils", icon=":material/save:"):
                figures.set_thresholds(acc.category, values)
                st.toast("Seuils enregistrés", icon=":material/check:")
                st.rerun()
        if st.button(f"Seuils vérifiés pour {today.year}", icon=":material/task_alt:", key="verify_thresholds",
                     disabled=verified >= today.year):
            figures.mark_verified("thresholds", today.year)
            st.toast("Seuils marqués comme vérifiés", icon=":material/check:")
            st.rerun()


def _official_check(acc: account.Account, today: date) -> None:
    """Compare with the URSSAF's open-source rules (one download, only on click)."""
    if st.button("Comparer avec les règles officielles de l'URSSAF", icon=":material/cloud_sync:",
                 help="Télécharge les règles open source du simulateur mon-entreprise.urssaf.fr."):
        try:
            version, data = official.download()
            st.session_state["official"] = (official.figures_on(data, today, version),
                                            official.figures_on(data, date(today.year + 1, 1, 1), version))
        except (OSError, ValueError) as err:
            st.error(f"Comparaison impossible ({err}). Utilise la marche à suivre manuelle.")
    if "official" not in st.session_state:
        return
    now, next_year = st.session_state["official"]
    cat = acc.category
    rows = [
        ("Cotisations sociales", f"{acc.social_rate:.1f} %", f"{now.social_rate[cat]:.1f} %",
         f"{next_year.social_rate[cat]:.1f} %"),
        ("Plafond micro", fmt_eur(figures.category(cat).micro_ceiling), fmt_eur(now.micro_ceiling[cat]),
         fmt_eur(next_year.micro_ceiling[cat])),
    ]
    st.dataframe([{"Chiffre": r[0], "Dans Paperasse": r[1], "URSSAF aujourd'hui": r[2],
                   f"URSSAF au 01/01/{today.year + 1}": r[3]} for r in rows], hide_index=True, width="stretch")
    st.caption(f"Source : règles modele-social v{now.version}. La CFP, le versement libératoire et les seuils de "
               "TVA n'y figurent pas sous une forme lisible : vérifie-les avec la marche à suivre.")
    same = (abs(acc.social_rate - now.social_rate[cat]) < 0.05
            and figures.category(cat).micro_ceiling == now.micro_ceiling[cat])
    if same:
        st.success("Tes chiffres correspondent aux règles officielles.", icon=":material/check_circle:")
    elif st.button("Appliquer les valeurs officielles d'aujourd'hui", type="primary", icon=":material/done_all:"):
        acc.social_rate = now.social_rate[cat]
        account.save(acc)
        c = figures.category(cat)
        figures.set_thresholds(cat, {"vat_threshold": c.vat_threshold, "vat_threshold_high": c.vat_threshold_high,
                                     "micro_ceiling": now.micro_ceiling[cat]})
        st.session_state.pop("official", None)
        st.toast("Chiffres officiels appliqués", icon=":material/check:")
        st.rerun()
