"""Charts (Altair, bundled with Streamlit). Single-series charts: one hue, no legend, tooltips on hover."""
from datetime import date
from decimal import Decimal

import altair as alt
import pandas as pd
import streamlit as st

from paperasse.money import fmt_eur

from paperasse import figures, ledger

COLOR = "#6366F1"
# Vega expressions for French formatting (Vega's default locale is English)
EURO_AXIS = "replace(format(datum.value, ',.0f'), /,/g, ' ') + ' €'"
MONTH_AXIS = ("['janv.','févr.','mars','avr.','mai','juin','juil.','août','sept.','oct.','nov.','déc.']"
              "[month(datum.value)]")
MONTHS_SHORT = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]


def monthly_turnover(year: int, height: int = 260) -> None:
    totals = [Decimal("0")] * 12
    for e in ledger.entries(year):
        totals[e.date.month - 1] += e.amount
    df = pd.DataFrame({"Mois": MONTHS_SHORT, "CA": [float(t) for t in totals], "order": range(12),
                       "Montant": [fmt_eur(t) for t in totals]})
    chart = alt.Chart(df).mark_bar(color=COLOR, cornerRadiusTopLeft=4, cornerRadiusTopRight=4,
                                   width=alt.RelativeBandSize(0.6)).encode(
        x=alt.X("Mois:N", sort=alt.SortField("order"), title=None, axis=alt.Axis(labelAngle=0, ticks=False)),
        y=alt.Y("CA:Q", title=None, axis=alt.Axis(labelExpr=EURO_AXIS, gridOpacity=0.3, domain=False, ticks=False)),
        tooltip=[alt.Tooltip("Mois:N"), alt.Tooltip("Montant:N", title="CA encaissé")],
    ).properties(height=height)
    st.altair_chart(chart, width="stretch", alt=f"Chiffre d'affaires encaissé par mois en {year}")


def build_cumulative_vs_threshold(year: int, category: str, height: int = 260) -> alt.LayerChart:
    """Running total of cashed turnover against the VAT franchise threshold."""
    entries = ledger.entries(year)
    today = date.today()
    last_day = today if year == today.year else date(year, 12, 31)
    days = pd.date_range(date(year, 1, 1), last_day, freq="D")
    daily = pd.Series(0.0, index=days)
    for e in entries:
        if e.date <= last_day:
            daily[pd.Timestamp(e.date)] += float(e.amount)
    df = pd.DataFrame({"Date": days, "Cumul": daily.cumsum().values})
    df["Montant"] = [fmt_eur(v) for v in df["Cumul"]]
    df["Jour"] = df["Date"].dt.strftime("%d/%m/%Y")
    threshold = figures.category(category).vat_threshold
    line = alt.Chart(df).mark_line(color=COLOR, strokeWidth=2, interpolate="step-after").encode(
        x=alt.X("Date:T", title=None, axis=alt.Axis(labelExpr=MONTH_AXIS, tickCount="month", grid=False)),
        y=alt.Y("Cumul:Q", title=None, scale=alt.Scale(domain=[0, max(threshold * 1.05, df["Cumul"].max())]),
                axis=alt.Axis(labelExpr=EURO_AXIS, gridOpacity=0.3, domain=False, ticks=False)),
        tooltip=[alt.Tooltip("Jour:N", title="Date"), alt.Tooltip("Montant:N", title="CA cumulé")],
    )
    rule = alt.Chart(pd.DataFrame({"y": [threshold]})).mark_rule(strokeDash=[4, 4], color="gray").encode(y="y:Q")
    label = alt.Chart(pd.DataFrame({"y": [threshold], "t": [f"Seuil franchise TVA : {threshold:,} €".replace(",", " ")]})) \
        .mark_text(align="left", dx=4, dy=-6, color="gray").encode(y="y:Q", text="t:N", x=alt.value(0))
    return (line + rule + label).properties(height=height)


def cumulative_vs_threshold(year: int, category: str, height: int = 260) -> None:
    st.altair_chart(build_cumulative_vs_threshold(year, category, height), width="stretch",
                    alt=f"Chiffre d'affaires cumulé {year} comparé au seuil de franchise de TVA")


def turnover_by_client(year: int) -> None:
    by_client: dict[str, float] = {}
    for e in ledger.entries(year):
        by_client[e.client] = by_client.get(e.client, 0.0) + float(e.amount)
    if not by_client:
        st.caption("Aucun encaissement cette année.")
        return
    df = pd.DataFrame({"Client": list(by_client), "CA": list(by_client.values())}).sort_values("CA", ascending=False)
    df["Montant"] = [fmt_eur(v) for v in df["CA"]]
    chart = alt.Chart(df).mark_bar(color=COLOR, cornerRadiusTopRight=4, cornerRadiusBottomRight=4,
                                   height=alt.RelativeBandSize(0.6)).encode(
        y=alt.Y("Client:N", sort="-x", title=None, axis=alt.Axis(ticks=False)),
        x=alt.X("CA:Q", title=None, axis=alt.Axis(labelExpr=EURO_AXIS, gridOpacity=0.3, domain=False, ticks=False)),
        tooltip=[alt.Tooltip("Client:N"), alt.Tooltip("Montant:N", title="CA encaissé")],
    ).properties(height=max(80, 36 * len(df)))
    st.altair_chart(chart, width="stretch", alt=f"Chiffre d'affaires encaissé par client en {year}")
