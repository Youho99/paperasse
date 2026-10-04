"""PDF + Factur-X rendering.

Factur-X = a normal PDF (PDF/A-3) with a machine-readable XML invoice embedded inside.
The XML follows the EN 16931 profile (the level required by the French e-invoicing reform).
Everything here reads only the frozen snapshots of the document, so the output never depends
on later changes to the account or client.
"""
import io
from datetime import date
from decimal import Decimal
from pathlib import Path
from xml.sax.saxutils import escape

import facturx
import reportlab
from PIL import ImageCms
from pypdf import PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject, StreamObject, TextStringObject
from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from . import rules
from .money import fmt_date, fmt_eur, fmt_qty, period_label, round_cents
from .validators import digits, format_iban, format_siren, format_siret, normalize_iban

# PDF/A forbids non-embedded fonts: use the TrueType fonts bundled with reportlab.
_FONT_DIR = Path(reportlab.__file__).parent / "fonts"
pdfmetrics.registerFont(TTFont("Body", str(_FONT_DIR / "Vera.ttf")))
pdfmetrics.registerFont(TTFont("Body-Bold", str(_FONT_DIR / "VeraBd.ttf")))
FONT, BOLD = "Body", "Body-Bold"

TYPE_CODES = {"invoice": "380", "credit_note": "381"}
TITLES = {"invoice": "FACTURE", "credit_note": "AVOIR", "quote": "DEVIS"}


def pdf_filename(doc) -> str:
    prefix = "Facture" if doc.kind == "invoice" else "Avoir"
    return f"{prefix}_{doc.number}.pdf"


def _address_lines(party: dict) -> list[str]:
    lines = [party["address_line1"]]
    if party.get("address_line2"):
        lines.append(party["address_line2"])
    lines.append(f"{party['postcode']} {party['city']}".strip())
    if party.get("country_code", "FR") != "FR":
        lines.append(party["country_code"])
    return lines


def epc_payload(doc) -> str:
    """SEPA credit transfer QR code content (EPC069-12 "GiroCode"), read by most banking apps."""
    seller = doc.seller
    return "\n".join([
        "BCD", "002", "1", "SCT",
        seller["bic"].strip().upper(),
        seller["bank_holder"][:70],
        normalize_iban(seller["iban"]),
        f"EUR{round_cents(Decimal(getattr(doc, 'net_due', doc.total))):.2f}",
        "",  # purpose code
        "",  # structured reference (RF...)
        f"Facture {doc.number}"[:140],  # unstructured remittance information
    ])


def _draw_qr(c, data: str, x: float, y: float, size: float) -> None:
    widget = QrCodeWidget(data, barLevel="M", barBorder=0)
    x0, y0, x1, y1 = widget.getBounds()
    drawing = Drawing(size, size, transform=[size / (x1 - x0), 0, 0, size / (y1 - y0), 0, 0])
    drawing.add(widget)
    renderPDF.draw(drawing, c, x, y)


def _legal_notices(doc) -> list[str]:
    notices = [rules.NO_DISCOUNT_TEXT, rules.LATE_PAYMENT_TEXT]
    if doc.buyer.get("kind") == "company":
        notices.append(rules.RECOVERY_FEE_TEXT)
    return notices


# ---------------------------------------------------------------- visual PDF


def _draw_pdf(doc) -> bytes:
    seller, buyer = doc.seller, doc.buyer
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4, invariant=1, initialFontName=FONT, initialFontSize=9)
    c.setTitle(f"{doc.label} {doc.number}")
    c.setAuthor(seller["name"])
    c.setSubject(f"{doc.label} {doc.number} - {buyer['name']}")
    width, height = A4
    left, right = 20 * mm, width - 20 * mm
    y = height - 25 * mm

    # --- Seller (top left)
    c.setFont(BOLD, 12)
    c.drawString(left, y, f"{seller['name']} {seller['legal_form']}".strip())
    c.setFont(FONT, 8.5)
    seller_lines = []
    if seller.get("trade_name"):
        seller_lines.append(seller["trade_name"])
    seller_lines += _address_lines(seller)
    seller_lines.append(f"SIRET : {format_siret(seller['siret'])}")
    if seller.get("vat_number"):
        seller_lines.append(f"N° TVA : {seller['vat_number']}")
    seller_lines += [v for v in (seller.get("email"), seller.get("phone")) if v]
    if seller.get("registration_note"):
        seller_lines.append(seller["registration_note"])
    for i, line in enumerate(seller_lines, start=1):
        c.drawString(left, y - i * 11, line)

    # --- Title (top right)
    c.setFont(BOLD, 20)
    c.drawRightString(right, y, "FACTURE D'ACOMPTE" if getattr(doc, "is_deposit", False) else TITLES[doc.kind])
    c.setFont(FONT, 9.5)
    header = [f"N° {doc.number}", f"Date : {fmt_date(doc.issue_date)}"]
    if doc.kind == "invoice":
        header.append(f"Échéance : {fmt_date(doc.due_date)}")
    elif doc.kind == "quote":
        header.append(f"Valable jusqu'au : {fmt_date(doc.valid_until)}")
    else:
        header.append(f"Sur facture n° {doc.credited_number}")
        header.append(f"du {fmt_date(doc.credited_issue_date)}")
    for i, line in enumerate(header, start=1):
        c.drawRightString(right, y - 6 - i * 13, line)

    # --- Buyer
    y = min(y - (len(seller_lines) + 2) * 11, height - 75 * mm)
    c.setFont(BOLD, 9.5)
    c.drawString(width / 2, y, "Facturé à :" if doc.kind == "invoice" else "Client :")
    c.setFont(FONT, 9.5)
    buyer_lines = [buyer["name"], *_address_lines(buyer)]
    if buyer.get("siren"):
        buyer_lines.append(f"SIREN : {format_siren(buyer['siren'])}")
    if buyer.get("vat_number"):
        buyer_lines.append(f"N° TVA : {buyer['vat_number']}")
    for i, line in enumerate(buyer_lines, start=1):
        c.drawString(width / 2, y - i * 12, line)

    # --- Operation info
    y -= (len(buyer_lines) + 3) * 12
    c.setFont(FONT, 8.5)
    c.drawString(left, y, "Nature de l'opération : prestation de services")
    if doc.kind == "quote":
        if doc.title:
            c.drawString(left, y - 11, f"Objet : {doc.title}")
    else:
        c.drawString(left, y - 11, f"Période de réalisation : {period_label(doc.service_start, doc.service_end)}")

    # --- Lines table
    y -= 32
    col_qty, col_unit, col_price, col_total = right - 92 * mm, right - 70 * mm, right - 30 * mm, right - 2 * mm
    desc_width = col_qty - left - 18 * mm

    def table_header(y):
        c.setFillColor(colors.HexColor("#EEEEEE"))
        c.rect(left, y - 4, right - left, 15, stroke=0, fill=1)
        c.setFillColor(colors.black)
        c.setFont(BOLD, 8.5)
        c.drawString(left + 4, y, "Désignation")
        c.drawRightString(col_qty, y, "Qté")
        c.drawString(col_unit - 15 * mm, y, "Unité")
        c.drawRightString(col_price, y, "Prix unit. HT")
        c.drawRightString(col_total, y, "Total HT")

    table_header(y)
    c.setFont(FONT, 8.5)
    for line in doc.lines:
        wrapped = simpleSplit(line.description, FONT, 8.5, desc_width) or [""]
        if y - 18 - len(wrapped) * 10 < 75 * mm:
            c.showPage()
            y = height - 25 * mm
            table_header(y)
            c.setFont(FONT, 8.5)
        y -= 18
        c.drawRightString(col_qty, y, fmt_qty(line.quantity))
        c.drawString(col_unit - 15 * mm, y, rules.UNITS.get(line.unit, (line.unit,))[0])
        c.drawRightString(col_price, y, fmt_eur(line.unit_price))
        c.drawRightString(col_total, y, fmt_eur(line.total))
        for j, text in enumerate(wrapped):
            c.drawString(left + 4, y - j * 10, text)
        y -= (len(wrapped) - 1) * 10
    y -= 10
    c.setStrokeColor(colors.HexColor("#999999"))
    c.line(left, y, right, y)

    # --- Totals
    total = doc.total
    y -= 18
    c.setFont(FONT, 9.5)
    c.drawRightString(right - 35 * mm, y, "Total HT")
    c.drawRightString(col_total, y, fmt_eur(total))
    y -= 14
    c.drawRightString(right - 35 * mm, y, "TVA")
    c.drawRightString(col_total, y, fmt_eur(0))
    if getattr(doc, "prepaid", Decimal("0")):
        # Final invoice: deposits already invoiced are deducted from the amount to pay
        for number, issued, amount in doc.deposits:
            y -= 14
            c.drawRightString(right - 35 * mm, y, f"Acompte facture n° {number} du {fmt_date(issued)}")
            c.drawRightString(col_total, y, f"- {fmt_eur(amount)}")
        total = doc.net_due
    y -= 17
    c.setFont(BOLD, 11)
    c.drawRightString(right - 35 * mm, y, {"invoice": "Net à payer", "credit_note": "Montant de l'avoir",
                                           "quote": "Total"}[doc.kind])
    c.drawRightString(col_total, y, fmt_eur(total))
    y -= 14
    c.setFont(FONT, 8.5)
    c.drawRightString(col_total, y, rules.VAT_EXEMPTION_TEXT)

    # --- Payment
    if doc.kind == "invoice" and doc.net_due > 0:
        y -= 30
        c.setFont(BOLD, 9.5)
        c.drawString(left, y, "Paiement par virement bancaire")
        c.setFont(FONT, 8.5)
        payment_lines = [
            f"Titulaire : {seller['bank_holder']}",
            f"IBAN : {format_iban(seller['iban'])}",
            f"BIC : {seller['bic']}",
            f"Date limite de paiement : {fmt_date(doc.due_date)}",
            f"Référence à indiquer : {doc.number}",
        ]
        for i, line in enumerate(payment_lines, start=1):
            c.drawString(left, y - i * 11, line)
        qr_size = 26 * mm
        qr_x, qr_y = right - qr_size, y - qr_size + 4
        _draw_qr(c, epc_payload(doc), qr_x, qr_y, qr_size)
        c.setFont(FONT, 7)
        c.drawCentredString(qr_x + qr_size / 2, qr_y - 9, "Scanner pour payer")
        c.setFont(FONT, 8.5)
        y -= max(len(payment_lines) * 11, qr_size)

    # --- Quote: terms and signature box
    if doc.kind == "quote":
        y -= 30
        c.setFont(BOLD, 9.5)
        c.drawString(left, y, "Conditions")
        c.setFont(FONT, 8.5)
        c.drawString(left, y - 12, f"Paiement par virement à {doc.seller['payment_days']} jours à réception de facture.")
        c.drawString(left, y - 23, f"Devis valable jusqu'au {fmt_date(doc.valid_until)}. Devis gratuit.")
        box_w, box_h = 80 * mm, 32 * mm
        box_x, box_y = right - box_w, y - 23 - box_h + 8
        c.setStrokeColor(colors.HexColor("#999999"))
        c.rect(box_x, box_y, box_w, box_h, stroke=1, fill=0)
        c.setFont(BOLD, 8.5)
        c.drawString(box_x + 6, box_y + box_h - 12, "Bon pour accord")
        c.setFont(FONT, 7.5)
        c.drawString(box_x + 6, box_y + box_h - 23, "Date et signature, précédées de la mention")
        c.drawString(box_x + 6, box_y + box_h - 32, "manuscrite « Bon pour accord »")
        y = box_y - 6

    # --- Free notes
    if doc.notes.strip():
        y -= 22
        c.setFont(FONT, 8.5)
        for paragraph in doc.notes.splitlines():
            for text in simpleSplit(paragraph, FONT, 8.5, right - left) or [""]:
                c.drawString(left, y, text)
                y -= 11

    # --- Legal footer
    c.setFont(FONT, 7)
    c.setFillColor(colors.HexColor("#555555"))
    if doc.kind == "quote":
        footer = [rules.LATE_PAYMENT_TEXT]
        if doc.buyer.get("kind") == "company":
            footer.append(rules.RECOVERY_FEE_TEXT)
    else:
        footer = _legal_notices(doc) + ["Document émis au format Factur-X (profil EN 16931)."]
    for i, line in enumerate(footer):
        c.drawString(left, 25 * mm - i * 9, line)

    c.save()
    return buf.getvalue()


# ---------------------------------------------------------------- Factur-X XML (CII, EN 16931)


def _amount(value) -> str:
    return f"{round_cents(Decimal(value)):.2f}"


def _date102(d: date) -> str:
    return d.strftime("%Y%m%d")


def _party_xml(tag: str, party: dict, is_seller: bool) -> str:
    x = escape
    siren = digits(party["siret"])[:9] if is_seller else digits(party.get("siren", ""))
    parts = [f"<ram:{tag}>", f"<ram:Name>{x(party['name'])}</ram:Name>"]
    if siren:
        parts.append(f'<ram:SpecifiedLegalOrganization><ram:ID schemeID="0002">{siren}</ram:ID>'
                     "</ram:SpecifiedLegalOrganization>")
    parts.append("<ram:PostalTradeAddress>")
    parts.append(f"<ram:PostcodeCode>{x(party['postcode'])}</ram:PostcodeCode>")
    parts.append(f"<ram:LineOne>{x(party['address_line1'])}</ram:LineOne>")
    if party.get("address_line2"):
        parts.append(f"<ram:LineTwo>{x(party['address_line2'])}</ram:LineTwo>")
    parts.append(f"<ram:CityName>{x(party['city'])}</ram:CityName>")
    parts.append(f"<ram:CountryID>{x(party.get('country_code') or 'FR')}</ram:CountryID>")
    parts.append("</ram:PostalTradeAddress>")
    if party.get("email"):
        parts.append(f'<ram:URIUniversalCommunication><ram:URIID schemeID="EM">{x(party["email"])}</ram:URIID>'
                     "</ram:URIUniversalCommunication>")
    if party.get("vat_number"):
        vat = party["vat_number"].replace(" ", "").upper()
        parts.append(f'<ram:SpecifiedTaxRegistration><ram:ID schemeID="VA">{x(vat)}</ram:ID>'
                     "</ram:SpecifiedTaxRegistration>")
    parts.append(f"</ram:{tag}>")
    return "".join(parts)


def build_facturx_xml(doc) -> bytes:
    x = escape
    seller, buyer = doc.seller, doc.buyer
    total = _amount(doc.total)

    notes = [(rules.VAT_EXEMPTION_TEXT, None)]
    if doc.notes.strip():
        notes.append((doc.notes.strip(), None))
    if doc.deposits:
        notes.append(("Acomptes déduits : " + ", ".join(
            f"facture n° {number} du {fmt_date(issued)} ({fmt_eur(amount)})" for number, issued, amount in doc.deposits
        ), None))
    # Subject codes required by the French reform: AAB = discount, PMD = penalties, PMT = recovery fee
    notes.append((rules.NO_DISCOUNT_TEXT, "AAB"))
    notes.append((rules.LATE_PAYMENT_TEXT, "PMD"))
    if buyer.get("kind") == "company":
        notes.append((rules.RECOVERY_FEE_TEXT, "PMT"))
    notes_xml = "".join(
        f"<ram:IncludedNote><ram:Content>{x(text)}</ram:Content>"
        + (f"<ram:SubjectCode>{code}</ram:SubjectCode>" if code else "")
        + "</ram:IncludedNote>"
        for text, code in notes
    )

    lines_xml = []
    for i, line in enumerate(doc.lines, start=1):
        unit_code = rules.UNITS.get(line.unit, ("", "C62"))[1]
        lines_xml.append(
            "<ram:IncludedSupplyChainTradeLineItem>"
            f"<ram:AssociatedDocumentLineDocument><ram:LineID>{i}</ram:LineID></ram:AssociatedDocumentLineDocument>"
            f"<ram:SpecifiedTradeProduct><ram:Name>{x(line.description)}</ram:Name></ram:SpecifiedTradeProduct>"
            "<ram:SpecifiedLineTradeAgreement><ram:NetPriceProductTradePrice>"
            f"<ram:ChargeAmount>{Decimal(line.unit_price):f}</ram:ChargeAmount>"
            "</ram:NetPriceProductTradePrice></ram:SpecifiedLineTradeAgreement>"
            "<ram:SpecifiedLineTradeDelivery>"
            f'<ram:BilledQuantity unitCode="{unit_code}">{Decimal(line.quantity):f}</ram:BilledQuantity>'
            "</ram:SpecifiedLineTradeDelivery>"
            "<ram:SpecifiedLineTradeSettlement>"
            "<ram:ApplicableTradeTax><ram:TypeCode>VAT</ram:TypeCode><ram:CategoryCode>E</ram:CategoryCode>"
            "<ram:RateApplicablePercent>0</ram:RateApplicablePercent></ram:ApplicableTradeTax>"
            "<ram:SpecifiedTradeSettlementLineMonetarySummation>"
            f"<ram:LineTotalAmount>{_amount(line.total)}</ram:LineTotalAmount>"
            "</ram:SpecifiedTradeSettlementLineMonetarySummation>"
            "</ram:SpecifiedLineTradeSettlement>"
            "</ram:IncludedSupplyChainTradeLineItem>"
        )

    payment_means = ""
    payment_terms = ""
    if doc.kind == "invoice":
        payment_means = (
            "<ram:SpecifiedTradeSettlementPaymentMeans><ram:TypeCode>58</ram:TypeCode>"
            "<ram:PayeePartyCreditorFinancialAccount>"
            f"<ram:IBANID>{normalize_iban(seller['iban'])}</ram:IBANID>"
            f"<ram:AccountName>{x(seller['bank_holder'])}</ram:AccountName>"
            "</ram:PayeePartyCreditorFinancialAccount>"
            "<ram:PayeeSpecifiedCreditorFinancialInstitution>"
            f"<ram:BICID>{x(seller['bic'].strip().upper())}</ram:BICID>"
            "</ram:PayeeSpecifiedCreditorFinancialInstitution>"
            "</ram:SpecifiedTradeSettlementPaymentMeans>"
        )
        payment_terms = (
            "<ram:SpecifiedTradePaymentTerms>"
            f"<ram:Description>Paiement par virement sous {doc.payment_days} jours</ram:Description>"
            f'<ram:DueDateDateTime><udt:DateTimeString format="102">{_date102(doc.due_date)}</udt:DateTimeString>'
            "</ram:DueDateDateTime></ram:SpecifiedTradePaymentTerms>"
        )

    invoice_ref = ""
    if doc.kind == "credit_note":
        invoice_ref = (
            "<ram:InvoiceReferencedDocument>"
            f"<ram:IssuerAssignedID>{x(doc.credited_number)}</ram:IssuerAssignedID>"
            f'<ram:FormattedIssueDateTime><qdt:DateTimeString format="102">{_date102(doc.credited_issue_date)}'
            "</qdt:DateTimeString></ram:FormattedIssueDateTime>"
            "</ram:InvoiceReferencedDocument>"
        )

    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<rsm:CrossIndustryInvoice'
        ' xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"'
        ' xmlns:qdt="urn:un:unece:uncefact:data:standard:QualifiedDataType:100"'
        ' xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"'
        ' xmlns:udt="urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100">'
        "<rsm:ExchangedDocumentContext><ram:GuidelineSpecifiedDocumentContextParameter>"
        "<ram:ID>urn:cen.eu:en16931:2017</ram:ID>"
        "</ram:GuidelineSpecifiedDocumentContextParameter></rsm:ExchangedDocumentContext>"
        "<rsm:ExchangedDocument>"
        f"<ram:ID>{x(doc.number)}</ram:ID>"
        f"<ram:TypeCode>{'386' if doc.is_deposit else TYPE_CODES[doc.kind]}</ram:TypeCode>"
        f'<ram:IssueDateTime><udt:DateTimeString format="102">{_date102(doc.issue_date)}</udt:DateTimeString>'
        "</ram:IssueDateTime>"
        f"{notes_xml}"
        "</rsm:ExchangedDocument>"
        "<rsm:SupplyChainTradeTransaction>"
        f"{''.join(lines_xml)}"
        "<ram:ApplicableHeaderTradeAgreement>"
        f"{_party_xml('SellerTradeParty', seller, is_seller=True)}"
        f"{_party_xml('BuyerTradeParty', buyer, is_seller=False)}"
        "</ram:ApplicableHeaderTradeAgreement>"
        "<ram:ApplicableHeaderTradeDelivery/>"
        "<ram:ApplicableHeaderTradeSettlement>"
        f"<ram:PaymentReference>{x(doc.number)}</ram:PaymentReference>"
        "<ram:InvoiceCurrencyCode>EUR</ram:InvoiceCurrencyCode>"
        f"{payment_means}"
        "<ram:ApplicableTradeTax>"
        "<ram:CalculatedAmount>0.00</ram:CalculatedAmount><ram:TypeCode>VAT</ram:TypeCode>"
        f"<ram:ExemptionReason>{x(rules.VAT_EXEMPTION_TEXT)}</ram:ExemptionReason>"
        f"<ram:BasisAmount>{total}</ram:BasisAmount><ram:CategoryCode>E</ram:CategoryCode>"
        f"<ram:ExemptionReasonCode>{rules.VAT_EXEMPTION_CODE}</ram:ExemptionReasonCode>"
        "<ram:RateApplicablePercent>0</ram:RateApplicablePercent>"
        "</ram:ApplicableTradeTax>"
        "<ram:BillingSpecifiedPeriod>"
        f'<ram:StartDateTime><udt:DateTimeString format="102">{_date102(doc.service_start)}</udt:DateTimeString>'
        "</ram:StartDateTime>"
        f'<ram:EndDateTime><udt:DateTimeString format="102">{_date102(doc.service_end)}</udt:DateTimeString>'
        "</ram:EndDateTime>"
        "</ram:BillingSpecifiedPeriod>"
        f"{payment_terms}"
        "<ram:SpecifiedTradeSettlementHeaderMonetarySummation>"
        f"<ram:LineTotalAmount>{total}</ram:LineTotalAmount>"
        f"<ram:TaxBasisTotalAmount>{total}</ram:TaxBasisTotalAmount>"
        '<ram:TaxTotalAmount currencyID="EUR">0.00</ram:TaxTotalAmount>'
        f"<ram:GrandTotalAmount>{total}</ram:GrandTotalAmount>"
        + (f"<ram:TotalPrepaidAmount>{_amount(doc.prepaid)}</ram:TotalPrepaidAmount>" if doc.prepaid else "")
        + f"<ram:DuePayableAmount>{_amount(doc.net_due)}</ram:DuePayableAmount>"
        "</ram:SpecifiedTradeSettlementHeaderMonetarySummation>"
        f"{invoice_ref}"
        "</ram:ApplicableHeaderTradeSettlement>"
        "</rsm:SupplyChainTradeTransaction>"
        "</rsm:CrossIndustryInvoice>"
    )
    return xml.encode("utf-8")


# ---------------------------------------------------------------- assembly


def _add_srgb_output_intent(pdf_bytes: bytes) -> bytes:
    """PDF/A requires an output intent (color profile). Pillow can generate a standard sRGB one."""
    writer = PdfWriter(clone_from=io.BytesIO(pdf_bytes))
    icc = StreamObject()
    icc._data = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    icc[NameObject("/N")] = NumberObject(3)
    intent = DictionaryObject({
        NameObject("/Type"): NameObject("/OutputIntent"),
        NameObject("/S"): NameObject("/GTS_PDFA1"),
        NameObject("/OutputConditionIdentifier"): TextStringObject("sRGB"),
        NameObject("/Info"): TextStringObject("sRGB IEC61966-2.1"),
        NameObject("/DestOutputProfile"): writer._add_object(icc),
    })
    writer._root_object[NameObject("/OutputIntents")] = ArrayObject([writer._add_object(intent)])
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def build_quote_pdf(quote) -> bytes:
    """Quotes are plain PDFs (Factur-X only applies to invoices)."""
    return _draw_pdf(quote)


def build_pdf(doc) -> bytes:
    """Final Factur-X PDF. Raises if the XML does not pass the official EN 16931 XSD."""
    pdf = _add_srgb_output_intent(_draw_pdf(doc))
    xml = build_facturx_xml(doc)
    return facturx.generate_from_binary(
        pdf, xml, flavor="factur-x", level="en16931", check_xsd=True, lang="fr-FR",
        pdf_metadata={
            "author": doc.seller["name"],
            "keywords": "Factur-X, facture",
            "title": f"{doc.label} {doc.number}",
            "subject": f"{doc.label} {doc.number} - {doc.buyer['name']}",
        },
    )
