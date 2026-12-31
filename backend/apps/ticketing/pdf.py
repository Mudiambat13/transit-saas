"""Billet imprimable au format ticket de caisse (80 mm de large), lisible et scannable sur imprimante thermique.

Mise en page : en-tête de la compagnie, « TRANSPORT PASSAGER », QR code, dates et heures, place, passager,
prix encadré avec montant en lettres, agent percepteur, encadré d'avertissements. Tout provient des données de la
compagnie (nom, adresse, téléphones, mentions légales et conseils dans `Tenant.settings`) : rien n'est écrit en dur.
"""
import io
from datetime import timedelta

from django.conf import settings
from django.utils import timezone as djtz
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfgen import canvas

from . import qr
from .words import city_code, money, money_in_words

WIDTH = 80 * mm
MARGIN = 4 * mm
CONTENT = WIDTH - 2 * MARGIN
GREY = colors.HexColor("#475569")
PAYMENT_LABEL = {"CASH": "Cash", "MOBILE_MONEY": "Mobile money", "CARD": "Carte bancaire", "BANK": "Virement", "OTHER": "Autre"}


def local_dt(dt, tzname):
    try:
        import zoneinfo
        return dt.astimezone(zoneinfo.ZoneInfo(tzname))
    except Exception:
        return dt


def _lines(text, font, size, width):
    return simpleSplit(str(text), font, size, width) or [""]


def _int_setting(tenant, key, default=None):
    try:
        v = int(tenant.setting(key, default))
        return v if v >= 0 else default
    except (TypeError, ValueError):
        return default


def _draw(c, H, ticket):
    """Dessine le billet de haut en bas ; retourne la hauteur utilisée (sert à ajuster la longueur du papier)."""
    tenant, trip, pax = ticket.tenant, ticket.trip, ticket.passenger
    y = H - 5 * mm
    black = colors.black

    def text(s, size=8, bold=False, align="left", color=black, x=None, gap=None, font=None):
        nonlocal y
        f = font or ("Helvetica-Bold" if bold else "Helvetica")
        for line in _lines(s, f, size, CONTENT if x is None else CONTENT - (x - MARGIN)):
            y -= size * 1.2
            c.setFont(f, size)
            c.setFillColor(color)
            if align == "center":
                c.drawCentredString(WIDTH / 2, y, line)
            elif align == "right":
                c.drawRightString(WIDTH - MARGIN, y, line)
            else:
                c.drawString(MARGIN if x is None else x, y, line)
        y -= gap if gap is not None else 0.6 * mm

    def rule(dash=False):
        nonlocal y
        y -= 1.5 * mm
        c.setStrokeColor(colors.HexColor("#94a3b8"))
        c.setLineWidth(0.6)
        c.setDash(1.5, 1.5) if dash else c.setDash()
        c.line(MARGIN, y, WIDTH - MARGIN, y)
        c.setDash()
        y -= 1.5 * mm

    # --- En-tête de la compagnie ---
    if tenant.logo:
        try:
            c.drawImage(ImageReader(tenant.logo.path), WIDTH / 2 - 8 * mm, y - 16 * mm, 16 * mm, 16 * mm, preserveAspectRatio=True, mask="auto")
            y -= 17 * mm
        except Exception:
            pass
    text(tenant.name, 12, True, "center", gap=1 * mm)
    legal = tenant.setting("legal_mentions", "")
    for ln in str(legal).splitlines():
        if ln.strip():
            text(ln.strip(), 7, align="center", gap=0)
    if tenant.address:
        text(tenant.address, 7.5, align="center", gap=0)
    if tenant.contact_phone:
        text(tenant.contact_phone, 7.5, align="center", gap=0)
    if tenant.contact_email:
        text(tenant.contact_email, 7.5, align="center", gap=0)
    text(trip.agency.city.upper(), 8, True, "center", gap=0)
    rule()

    # --- Titre ---
    y -= 1 * mm
    text("TRANSPORT PASSAGER", 11, True, "center", gap=0)
    tw = c.stringWidth("TRANSPORT PASSAGER", "Helvetica-Bold", 11)
    c.setLineWidth(0.8)
    c.setStrokeColor(black)
    c.line((WIDTH - tw) / 2, y - 0.8 * mm, (WIDTH + tw) / 2, y - 0.8 * mm)   # soulignement sous le texte
    y -= 2 * mm

    # --- Dates, itinéraire, QR code ---
    dep = local_dt(trip.departure_at, tenant.timezone)
    lead = _int_setting(tenant, "boarding_lead_minutes", 30)
    boarding = dep - timedelta(minutes=lead)
    block_top = y
    qr_size = 30 * mm
    png = qr.qr_png_bytes(qr.build_payload(ticket.public_token))
    c.drawImage(ImageReader(io.BytesIO(png)), WIDTH - MARGIN - qr_size, block_top - qr_size - 1 * mm, qr_size, qr_size)
    left_w = CONTENT - qr_size - 2 * mm

    def field(label, value, size=11):
        nonlocal y
        y -= 4.2 * mm
        c.setFont("Helvetica", 7)
        c.setFillColor(GREY)
        c.drawString(MARGIN, y, label)
        y -= size * 1.15
        c.setFont("Helvetica-Bold", size)
        c.setFillColor(black)
        c.drawString(MARGIN, y, value)

    field("Date de départ", dep.strftime("%d/%m/%Y"))
    field("Heure d'embarquement", boarding.strftime("%H:%M"))
    y -= 3 * mm
    code = f"{city_code(trip.origin)}-{city_code(trip.destination)}"
    size = 17
    while c.stringWidth(code, "Helvetica-Bold", size) > left_w and size > 10:
        size -= 1
    c.setFont("Helvetica-Bold", size)
    c.drawString(MARGIN, y - size * 0.9, code)
    y -= size * 1.1
    for line in _lines(f"{trip.origin} – {trip.destination}", "Helvetica", 7.5, left_w):
        y -= 7.5 * 1.2
        c.setFont("Helvetica", 7.5)
        c.setFillColor(GREY)
        c.drawString(MARGIN, y, line)
    y = min(y, block_top - qr_size - 1 * mm) - 1 * mm

    c.setFillColor(black)
    seat = ticket.seat.code if ticket.seat else "Non attribuée"
    y -= 4 * mm
    c.setFont("Helvetica", 8)
    c.drawString(MARGIN, y, "Place réservée :")
    c.setFont("Helvetica-Bold", 12)
    c.drawRightString(WIDTH - MARGIN, y, seat)
    y -= 5.5 * mm
    c.setFont("Helvetica", 8)
    c.drawString(MARGIN, y, "N° Ticket :")
    y -= 4.5 * mm
    c.setFont("Helvetica-Bold", 12)
    c.setFillColor(black)
    c.drawString(MARGIN, y, ticket.reference)
    y -= 2 * mm
    rule(dash=True)

    # --- Passager ---
    text(f"M./Mme  {pax.full_name}", 10, True, gap=0.5 * mm)
    if pax.phone:
        text(f"Tél : {pax.phone}", 8.5, gap=1 * mm)

    # --- Prix encadré ---
    y -= 1.5 * mm
    box_h = 9 * mm
    c.setLineWidth(1.2)
    c.setStrokeColor(black)
    c.rect(MARGIN, y - box_h, CONTENT, box_h)
    c.setFont("Helvetica-Bold", 9)
    c.drawString(MARGIN + 2 * mm, y - box_h / 2 - 1.2 * mm, "Prix ticket :")
    c.setFont("Helvetica-Bold", 12)
    c.drawRightString(WIDTH - MARGIN - 2 * mm, y - box_h / 2 - 1.8 * mm, money(ticket.price, ticket.currency))
    y -= box_h + 2.5 * mm

    pay = ticket.payments.order_by("id").first()
    text(f"Paiement : {PAYMENT_LABEL.get(pay.method, pay.method) if pay else '—'}", 8.5, gap=1 * mm)
    text("La somme en lettres :", 7.5, color=GREY, gap=0)
    text(money_in_words(ticket.price, ticket.currency), 9, True, gap=1.5 * mm)
    rule(dash=True)

    # --- Voyage, lieu et date, agent ---
    text(f"Voyage {trip.reference} · bus {trip.bus.plate}", 8, gap=0.8 * mm)
    text(f"Heure de départ : {dep.strftime('%H:%M')}", 10, True, gap=0.8 * mm)
    issued = local_dt(djtz.now(), tenant.timezone)
    text(f"{trip.agency.city}, le {issued:%d/%m/%Y}   Heure : {issued:%H h %M}", 8, gap=0.8 * mm)
    who = ticket.created_by.full_name or ticket.created_by.email if ticket.created_by else None
    if who:
        text(f"Agent percepteur : {who}", 8, gap=1.5 * mm)

    # --- Avertissements (encadré) ---
    notes = ["Présentez ce QR code à l'embarquement. Billet strictement personnel."]
    advice = _int_setting(tenant, "arrival_advice_minutes")
    if advice:
        notes.insert(0, f"Il est recommandé d'arriver {advice // 60} H avant l'embarquement." if advice % 60 == 0 else f"Il est recommandé d'arriver {advice} min avant l'embarquement.")
    validity = _int_setting(tenant, "ticket_validity_days")
    if validity:
        notes.append(f"La validité du ticket est de {validity} jours.")
    baggage = _int_setting(tenant, "baggage_allowance_kg")
    if baggage:
        notes.append(f"La franchise du bagage est de {baggage} kg par personne ; l'excédent est payable en fret.")
    free = str(tenant.setting("ticket_notice", "") or "").strip()
    if free:
        notes.append(free)
    wrapped = [(i == 0 and bool(advice), ln) for i, n in enumerate(notes) for ln in _lines(n, "Helvetica-Bold" if i == 0 and advice else "Helvetica", 7.5, CONTENT - 4 * mm)]
    box_h = len(wrapped) * 7.5 * 1.25 + 4 * mm
    c.setLineWidth(0.8)
    c.rect(MARGIN, y - box_h, CONTENT, box_h)
    yy = y - 3.2 * mm
    for bold, ln in wrapped:
        c.setFont("Helvetica-Bold" if bold else "Helvetica", 7.5)
        c.setFillColor(black)
        c.drawString(MARGIN + 2 * mm, yy - 5 , ln)
        yy -= 7.5 * 1.25
    y -= box_h + 2 * mm

    if settings.PUBLIC_BASE_URL and trip.tracking_code:
        text("Suivez le bus en direct :", 7, align="center", color=GREY, gap=0)
        text(f"{settings.PUBLIC_BASE_URL}/suivi/{trip.tracking_code}", 7, True, "center", gap=1 * mm)
    text("Billet édité avec Transit SaaS", 6, align="center", color=GREY, gap=0)
    y -= 3 * mm
    return H - y


def render_ticket_pdf(ticket):
    # Première passe sur une page haute pour mesurer, seconde passe sur un papier à la hauteur exacte.
    probe = canvas.Canvas(io.BytesIO(), pagesize=(WIDTH, 600 * mm))
    height = _draw(probe, 600 * mm, ticket)
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(WIDTH, height))
    c.setTitle(f"Billet {ticket.reference}")
    _draw(c, height, ticket)
    if ticket.status == "CANCELLED":
        c.saveState()
        c.setFillColor(colors.Color(0.8, 0, 0, alpha=0.25))
        c.setFont("Helvetica-Bold", 44)
        c.translate(WIDTH / 2, height / 2)
        c.rotate(35)
        c.drawCentredString(0, 0, "ANNULÉ")
        c.restoreState()
    c.showPage()
    c.save()
    return buf.getvalue()
