"""Versioned extraction rules for the five pilot issuers, with physical PDF pages."""
from decimal import Decimal
import re
import unicodedata

import pymupdf

from .kap import tr_amount

MONTH = {3: "mart", 6: "haziran", 9: "eylul", 12: "aralik"}
ISSUER = {"FROTO": "ford otomotiv", "TUPRS": "turkiye petrol rafinerileri",
          "EREGL": "eregli demir", "SISE": "turkiye sise ve cam", "ARCLK": "arcelik"}
MATURITY = {
    "FROTO": "uzun vadeli kredilerin odeme",
    "ARCLK": "anaparalarinin vadesine gore",
    "EREGL": "borclanmalarin vadelerine gore",
    "SISE": "finansal borclarin geri odeme",
    "TUPRS": "uzun vadeli borclanmalarin vade analizi|^1-2 yil arasi ",
}
FX = {
    "FROTO": r"^16\. net yabanci para \(yukumluluk\)",
    "TUPRS": r"^net yabanci para varlik / \(yukumluluk\) pozisyonu",
    "SISE": r"^20\. net yabanci para varlik",
    "EREGL": r"^20\. net yabanci para varlik",
    "ARCLK": r"^yabanci para varlik",
}
HEAD = re.compile(r"^(?:not +)?(\d{1,2})(?:\.\s*| +[–-] +)(?=[a-z])")
NUMBER = re.compile(r"(?<!\S)(?:\(\d{1,3}(?:\.\d{3})+\)|-?\d{1,3}(?:\.\d{3})+)(?!\S)")


def norm(s):
    return "".join(c for c in unicodedata.normalize("NFD", s.lower().replace("ı", "i"))
                   if not unicodedata.combining(c))


def lines(page, visual=False):
    """Group words by baseline before reading left-to-right across a financial table."""
    rows = []
    words = page.get_text("words")
    if visual and page.rotation:
        transform = page.rotation_matrix
        words = [(*tuple(pymupdf.Rect(w[:4])*transform), w[4]) for w in words]
    for x, y, _, y1, w, *_ in sorted(words, key=lambda a: (a[1]+a[3], a[0])):
        mid = (y+y1)/2
        if not rows or mid - rows[-1][0] > 2.7:
            rows.append((mid, []))
        rows[-1][1].append((x, w))
    return [" ".join(w for _, w in sorted(row)) for _, row in rows]


def extract_pages(pdf, visual=False):
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        return [lines(page,visual) for page in doc]


class Report:
    def __init__(self, pages, ticker, period):
        self.pages = pages
        self.folded = [[norm(line) for line in page] for page in pages]
        self.ticker = ticker
        self.period = period
        self.date = f"{period.day} {MONTH[period.month]} {period.year}"
        cover = " ".join(self.folded[0])
        if ISSUER[ticker] not in cover or self.date not in cover:
            raise ValueError(f"PDF kapağı uyuşmuyor {cover[:125]}")

    def find(self, pattern):
        pattern = re.compile(pattern)
        for p, page in enumerate(self.folded):
            for i, line in enumerate(page):
                if pattern.search(line) and "..." not in line and "……" not in line:
                    return p, i
        raise ValueError(f"{self.ticker} {self.date} satır bulunamadı {pattern.pattern}")

    def clip(self, marker, before=0, after=0):
        p, i = self.find(marker) if isinstance(marker, str) else marker
        note = None
        for line in self.folded[p][:i+1]:
            if (m := HEAD.match(line)) and not NUMBER.search(line) and len(line) > 9:
                note = m[1]
        return dict(page=p+1, note=note, start_line=max(0, i-before)+1,
                    rows=self.pages[p][max(0, i-before):i+after+1])

    def amount(self, marker, last=False):
        p, i = self.find(marker) if isinstance(marker, str) else marker
        text = " ".join(self.folded[p])
        if not re.search(r"\bbin (turk lirasi|tl)\b", text):
            raise ValueError(f"Birim okunamadı, PDF s. {p+1}")
        for offset in range(3):
            row = self.pages[p][i+offset]
            numbers = NUMBER.findall(row)
            if numbers:
                raw = numbers[-1 if last else 0]
                clip = self.clip((p, i), after=offset)
                return dict(**clip, raw=raw, value=tr_amount(raw))
        raise ValueError(f"Tutar bulunamadı {self.ticker} {p+1} {i}")

    def fx(self):
        t = self.ticker
        p, i = self.find(FX[t])
        header = " ".join(self.folded[p][:i])
        last = t == "ARCLK" and self.period.month != 12
        if self.date not in header or ("tl karsiligi" not in header and t != "ARCLK"):
            raise ValueError(f"Kur tablosu tarihi veya TL başlığı hatalı {p+1}")
        if last and not re.search(r"tl karsiligi tl karsiligi", header):
            raise ValueError("Arçelik toplam TL sütunu bulunamadı")
        fx = self.amount((p, i), last)
        fx["column"] = "son TL karşılığı" if last else "ilk TL karşılığı"
        # A numbered row in an FX table is not a footnote number.
        fx["note"] = next((m[1] for l in self.folded[p][:9]
                           if (m := HEAD.match(l)) and "finansal arac" in l), None)
        out = {"fx": fx}
        if t == "FROTO":
            assets = self.amount(r"^7\. toplam varliklar \(4 \+ 6\)")
            debts = self.amount(r"^15\. toplam yukumlulukler \(11 \+ 14\)")
            if assets["value"] - debts["value"] != fx["value"]:
                raise ValueError("Ford döviz pozisyonu mutabakatı hatalı")
            if self.period.month == 12:
                for key, pat in [("export_loans", "bu kapsamda olan kredilerin tl karsiligi"),
                                 ("export_stock", r"^31 aralik 2025 itibariyla .*ihra[cç] edilecek")]:
                    at = self.find(pat)
                    if at[0] != p:
                        raise ValueError("Korunma tablosu değişti")
                    out[key] = self.amount(at)
        elif t == "ARCLK":
            out["hedged"] = self.amount(r"^riskten korunma araclari sonrasi net yabanci para"
                                        if not last else r"^sonrasi net yabanci para", last)
        elif t == "TUPRS":
            out["hedged"] = self.amount("nakit akis riskinden korunma sonrasi ve dogal hedge")
        for entry in out.values():
            if entry["page"] != p + 1:
                raise ValueError("Pozisyon ve korunma dönemi farklı")
            entry["note"] = fx["note"]
        return out

    def extract(self):
        t = self.ticker
        values = self.fx()
        if t == "EREGL":
            values["interest"] = self.amount(r"^banka kredileri faiz giderleri \(")
            values["lease_interest"] = self.amount(r"^kiralama islemlerinden faiz giderleri \(\d")
            if values["interest"]["page"] != values["lease_interest"]["page"]:
                raise ValueError("Faiz kalemleri aynı dipnot tablosundan alınmalı")
            basis = self.clip("duzeltmeye tabi tutulmasi gerekmemektedir", before=2)
            coefficient = Decimal("1")
        else:
            values["interest"] = self.amount(r"^faiz gider(?:i|leri) (?:\(\*\) ?)?(?:\(\d|$)")
            basis = self.clip(r"^31 aralik 2025 [\d.]+,\d+ 1,\d{5}")
            coefficient = Decimal(basis["rows"][0].split()[4].replace(",", "."))
        if t == "FROTO":
            values["issuer_net_debt"] = self.amount(r"^net finansal borclar \d")
            values["issuer_ebitda"] = self.amount(r"^duzeltilmis (?:vafok|favok) \(\*\) \d")
            if values["issuer_ebitda"]["page"] != values["issuer_net_debt"]["page"]:
                raise ValueError("Şirket FAVÖK mutabakatı değişti")
        basis["coefficient"] = str(coefficient)
        # Capture bounded excerpts, not a full report. Six themes plus interest and basis.
        notes = {
            "maturity": self.clip(MATURITY[t], before=2, after=9),
            "fx": self.clip(FX[t], before=2, after=10),
            "related": self.clip(r"^(?:not )?\d{1,2}[. –-]+iliskili taraf aciklamalari", after=15),
            "collateral": self.clip("kendi tuzel kisiligi", before=3, after=18),
            "litigation": self.clip(r"^dava karsili(?:klari|gi) (?:\(\*\) )?\d", before=4, after=6),
            "basis": basis,
        }
        notes["fx"]["note"] = values["fx"]["note"]
        if self.period.month in (6, 12) and t != "SISE":
            notes["audit"] = self.clip(r"^gorusumuze gore|^sinirli denetimimize gore", after=4)
            if any("dikkat cekilen husus" in l for pg in self.folded[:7] for l in pg):
                notes["emphasis"] = self.clip("dikkat cekilen husus", after=3)
        return values, notes

    def crosscheck(self, facts):
        """Match signed, whole cells in the primary statements, before the notes."""
        cells = {}
        for page_num, page in enumerate(self.pages[:18], 1):
            for line_num, line in enumerate(page, 1):
                for token in NUMBER.findall(line):
                    cells.setdefault(tr_amount(token), dict(page=page_num, start_line=line_num,
                                                           raw=token, rows=[line]))
        primary = {"assets", "current_assets", "current_liabilities", "cash", "equity",
                   "short", "operating", "da", "cfo", "other_income", "other_expense",
                   "related_trade"}
        if self.ticker != "FROTO":
            primary.update(["due", "long"])
        matched = {}
        for key in sorted(primary):
            f = facts[key]
            if f["value"] not in cells:
                raise ValueError(f"{self.ticker} PDF ile uyuşmayan KAP tutarı {key}")
            matched["statement_"+key] = dict(**cells[f["value"]], value=f["value"],
                                             note=f["note"] or None)
        return matched
