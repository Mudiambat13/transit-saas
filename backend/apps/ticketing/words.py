"""Montants en toutes lettres (français) et petits formateurs d'affichage pour le billet imprimé."""
import re
import unicodedata
from decimal import Decimal

_UNITS = ["zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf", "dix", "onze", "douze", "treize",
          "quatorze", "quinze", "seize", "dix-sept", "dix-huit", "dix-neuf"]
_TENS = {2: "vingt", 3: "trente", 4: "quarante", 5: "cinquante", 6: "soixante"}


def _below_100(n, final):
    if n < 20:
        return _UNITS[n]
    if n < 70:
        t, u = divmod(n, 10)
        return _TENS[t] + ("" if u == 0 else " et un" if u == 1 else "-" + _UNITS[u])
    if n < 80:  # soixante-dix… soixante-dix-neuf
        return "soixante et onze" if n == 71 else "soixante-" + _UNITS[n - 60]
    if n == 80:
        return "quatre-vingts" if final else "quatre-vingt"
    return "quatre-vingt-" + _UNITS[n - 80]


def _below_1000(n, final):
    h, r = divmod(n, 100)
    if h == 0:
        return _below_100(r, final)
    head = "cent" if h == 1 else _UNITS[h] + " cent" + ("s" if r == 0 and final else "")
    return head + (" " + _below_100(r, final) if r else "")


def fr_words(n):
    """1 250 → « mille deux cent cinquante » ; orthographe des multiples de 20 et de 100 respectée."""
    n = int(n)
    if n < 0:
        return "moins " + fr_words(-n)
    if n == 0:
        return _UNITS[0]
    parts = []
    for scale, name in ((10 ** 9, "milliard"), (10 ** 6, "million")):
        q, n = divmod(n, scale)
        if q:
            parts.append(f"{_below_1000(q, True)} {name}" + ("s" if q > 1 else ""))
    q, n = divmod(n, 1000)
    if q:
        parts.append("mille" if q == 1 else _below_1000(q, False) + " mille")
    if n:
        parts.append(_below_1000(n, True))
    return " ".join(parts)


CURRENCY_SYMBOL = {"CDF": "FC", "USD": "USD"}


def money(amount, currency):
    """20000 CDF → « 20 000,00 FC » (espace comme séparateur de milliers, virgule décimale)."""
    s = f"{Decimal(amount):,.2f}".replace(",", " ").replace(".", ",")
    return f"{s} {CURRENCY_SYMBOL.get(currency, currency)}"


def money_in_words(amount, currency):
    amount = Decimal(amount).quantize(Decimal("0.01"))
    whole, cents = int(amount), int((amount - int(amount)) * 100)
    text = f"{fr_words(whole)} {currency}"
    return text + (f" et {fr_words(cents)} centimes" if cents else "")


def city_code(name, size=4):
    """« Kolwezi » → KLWZ : lettre initiale puis consonnes (repère court imprimé en gros sur le billet)."""
    plain = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().upper()
    plain = re.sub(r"[^A-Z]", "", plain)
    if not plain:
        return "----"
    keep = {0} | {i for i, ch in enumerate(plain) if i and ch not in "AEIOUY"}
    if len(keep) < size:  # trop court : on complète avec les premières voyelles, dans l'ordre du nom
        keep |= set([i for i in range(len(plain)) if i not in keep][: size - len(keep)])
    return "".join(plain[i] for i in sorted(keep))[:size]
