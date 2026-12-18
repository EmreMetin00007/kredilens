"""Conservative PDF evidence locator for the frozen XU050 sample."""
from decimal import Decimal
import re
from .kap import tr_amount
from .notes import norm, Report, ISSUER, NUMBER
from datetime import date
from .xu_facts import CALENDAR, SPECIAL

# These are locators for a reviewer, not an assessment of contingent liabilities.
PATTERNS = {
    "maturity": [r"(?:borclanma|finansal borc|uzun vadeli (?:banka )?kredi).{0,62}(?:vade|odeme plan|odeme tari)",
                 r"finansal yukumluluklerin.{0,35}(?:vadeler|vade dagilim)|sozlesme uyarinca vadeler|^.{0,8}likidite riski$",
                 r"^(?:not )?\d{1,2}[.\s–-]+(?:finansal borclar|borclanmalar|finansal yukumlulukler)"],
    "fx": [r"^(?:\d{1,2}[.) ]+)?net (?:yabanci para|doviz)(?:$| (?:varlik|pozisyon|\(?yukumluluk))",
           r"(?:doviz|yabanci para) pozisyonu tablosu|^.{0,12}(?:kur riski|doviz kuru riski)$"],
    "related": [r"^(?:dip)?(?:not )?\d{1,2}[. –-]+iliskili taraf", r"^.{0,9}iliskili taraflardan (?:ticari|diger) alacak"],
    "collateral": [r"kendi tuzel kisiligi adina|verilen tri[k’' ]|kendi tuzel kisiligi icin",
                   r"teminat[,/ ]+rehin.{0,9}ipotek|^verilen teminat"],
    "litigation": [r"^.{0,12}dava karsili.{1,18}[\d.]{4,}|dava(?:lar)?a? iliskin karsilik",
                   r"dava karsili|^dava ve ceza karsili|^aleyhe davalar|^davalar:?$|devam eden dava|aleyhine acil(?:an|mis) dava|davalara iliskin"],
    "audit": [r"^(?:sinirli denetimimize gore|gorusumuze gore|sartli gorusumuze gore)"],
    "emphasis": [r"^.{0,12}(?:dikkat cekilen husus|sartli gorusun dayanagi|sinirli olumlu gorusun dayanagi)"],
    "basis": [r"(?:yuksek enflasyonlu ekonomilerde finansal raporlama|enflasyon muhasebesi uygulan|fonksiyonel para birimi)"],
}
COMPILED = {key: [re.compile(s) for s in tests] for key,tests in PATTERNS.items()}
# Pilot-specific, verified column positions. No extrapolation to unknown templates.
FX_FIRST = set(("AKSEN ALARK AEFES ASELS BIMAS CCOLA CVKMD CWENE CANTE CIMSA BTCIM "
                "DOAS ECILC ENERY GUBRF HEKTS KRDMD MAVI OYAKC PETKM SASA TTKOM TCELL "
                "TRMET TRALT THYAO ENKAI MGROS GLRMK TOASO ULKER PGSUS").split())
FX_COLUMN = {"BRSAN": 3, "ASTOR": -1}
INTEREST = {"ASTOR": r"^banka kredileri faiz giderleri ", "CVKMD":r"^kredi ve leasing faiz giderleri "}


def clip(pages, p, i, before, after):
    a = max(i-before, 0)
    return dict(page=p+1, start_line=a+1, rows=pages[p][a:i+after+1],note=None)


def archived_period(record):
    return record["end"] < SPECIAL.get(record["ticker"],CALENDAR)[0]


def index_value(s):
    return Decimal(s.replace(".","").replace(",","."))


def comma_checks(pages, facts):
    """Require labelled current-column matches. A single comma may be a decimal mark."""
    labels={"assets":"toplam varliklar", "current_assets":"donen varliklar",
            "equity":"ozkaynaklar","current_liabilities":"kisa vadeli yukumlulukler"}
    found={}
    for p,pg in enumerate(pages[:22]):
        for i,line in enumerate(pg):
            if "," not in line:
                continue
            current=norm(line)
            for k,title in labels.items():
                prefix=current if k=="assets" else current.removeprefix("toplam ")
                if k not in facts or not prefix.startswith(title+" "):
                    continue
                amount=re.search(r"(?<!\S)\d{1,3}(?:,\d{3}){2,}(?!\S)",line)
                if amount and int(amount[0].replace(",",""))==facts[k]["value"]:
                    found["statement_"+k]=dict(**clip(pages,p,i,0,0),raw=amount[0],value=facts[k]["value"])
    return found if "statement_assets" in found and len(found)>=2 else {}


def locate(pages, meta, record, facts):
    t = record["ticker"]
    slot = record["slot"]
    folded = [[norm(line) for line in pg] for pg in pages]
    rows = [(p, i, l) for p, pg in enumerate(folded) for i, l in enumerate(pg)
            if "..." not in l and "……" not in l]
    source_rows, notes = {}, {}
    # Same signed amount in the attachment at the declared unit provides a cross-check.
    cells = {}
    for p, pg in enumerate(pages[:22]):
        for i, line in enumerate(pg):
            for token in NUMBER.findall(line):
                cells.setdefault(tr_amount(token),(p,i,token))
    for key, f in facts.items():
        if f["value"] in cells:
            p,i,token = cells[f["value"]]
            source_rows["statement_"+key] = dict(**clip(pages,p,i,0,0), raw=token, value=f["value"])
    if "fiscal_start" in record and "statement_assets" not in source_rows:
        source_rows.update(comma_checks(pages,facts))
    if not ({"statement_assets","statement_current_assets","statement_equity"} & source_rows.keys()):
        raise ValueError(f"{t} {slot} kaynak birimi veya bilanço PDF ile eşleşmedi")
    archived = archived_period(record)
    if t in ISSUER and not archived:
        extra, notes = Report(pages,t,date.fromisoformat(record["end"])).extract()
        return {**source_rows, **extra}, notes
    for key, tests in COMPILED.items():
        if key in ("audit","emphasis") and not meta["audit"]:
            continue
        for test in tests:
            found = next(((p,i) for p,i,line in rows
                          if (key not in ("audit","emphasis") or p<10) and test.search(line)),None)
            if found is None:
                continue
            p,i = found
            notes[key] = clip(pages,p,i,0 if key=="audit" else 3,14 if key not in ("audit","emphasis") else 5)
            break
    if slot:
        # Use only the factor printed alongside the actual prior fiscal year-end.
        year = int(record["end"][:4]) - int(t!="MAVI")
        anchor = rf"(?:31[ ./]*)?(?:ocak {year}|01\.{year})" if t=="MAVI" else rf"(?:31[ ./]*)?(?:aralik {year}|12\.{year})"
        for p,i,line in rows:
            if archived and t=="BIMAS" and i:
                year_end = re.fullmatch(r"2024 ([\d.]+,\d{2})",folded[p][i-1])
                current = re.fullmatch(r"2025/0?"+str(int(record["end"][5:7]))+r" ([\d.]+,\d{2})",line)
                if year_end and current:
                    factor = index_value(current[1])/index_value(year_end[1])
                    if 1 < factor < 2:
                        notes["basis"] = dict(**clip(pages,p,i,1,0),coefficient=str(factor.quantize(Decimal(".00000001"))))
                        break
            if t=="GUBRF" and i>=2 and f"31 aralik {year}" in folded[p][i-2]:
                horizontal = re.match(r"duzeltme katsayisi 1,00000 (1,\d{5}) ",line)
                if horizontal and folded[p][i-1].startswith("yillik endeks "):
                    notes["basis"] = dict(**clip(pages,p,i,2,0),coefficient=horizontal[1].replace(",","."))
                    break
            if t=="TTKOM":
                anchor = str(year)
            if archived:
                match = re.search(r"^"+anchor+r"\s+[\d.,]+\s+(?:(?:%\d{2,3}|\d{2},\d{2})\s+)?(1[,.]\d{2,6})(?:\s|$)",line)
            else:
                match = re.search(r"^"+anchor+r"\s+[\d.,]+\s+(?:\d{2},\d{2}\s+)?(1[,.]\d{3,6})(?:\s|$)",line)
            if match and Decimal(match[1].replace(",",".")) > 1:
                basis = dict(**clip(pages,p,i,2,1), coefficient=match[1].replace(",","."))
                # Guard against inconsistent printed indices in a two-row table.
                idx = re.search(r" ([\d.,]+) (?:\d{2},\d{2} )?1(?:[,.]0+)?(?:\s|$)",folded[p][i-1]) if i else None
                old = re.match(r"^"+anchor+r"\s+([\d.,]+)",line)
                if archived and i+1<len(folded[p]):
                    following = folded[p][i+1]
                    expected = date.fromisoformat(record["end"]).strftime("%d.%m.%Y")
                    if following.startswith(expected+" "):
                        idx = re.search(r" ([\d.,]+) (?:\d{2},\d{2} )?1(?:[,.]0+)?(?:\s|$)",following)
                        basis.update(clip(pages,p,i,2,1))
                if idx and old and (idx[1].count(",")>1 or old[1].count(",")>1):
                    basis["review"] = "Basılı endeksin sayı biçimi belirsiz. Son 12 aylık hesap boş bırakıldı."
                    del basis["coefficient"]
                elif idx and old and abs(index_value(idx[1])/index_value(old[1])-Decimal(basis["coefficient"])) > Decimal("0.001"):
                    basis["review"] = f"{idx[1]} / {old[1]} ile raporda yazılı {match[1]} katsayısı uyuşmuyor. Son 12 aylık hesap boş bırakıldı."
                    del basis["coefficient"]
                notes["basis"] = basis
                break
        if t in ("BRSAN","PGSUS","EREGL"):
            for p,i,line in rows:
                if ((t=="BRSAN" and "fonksiyonel para birimini" in line and "usd" in line)
                        or (t=="PGSUS" and "sirket’in fonksiyonel para birimi avro" in line)
                        or (t=="EREGL" and "duzeltmeye tabi tutulmasi gerekmemektedir" in line)):
                    notes["basis"] = dict(**clip(pages,p,i,2,3), coefficient="1")
                    break
    if "fx" in notes and (t in FX_FIRST or t in FX_COLUMN or t in ISSUER):
        if t=="ENKAI":
            match = next(((p,i) for p,i,l in rows if l.startswith("20. net yabanci para varlik")),None)
            if match:
                notes["fx"] = clip(pages,*match,3,6)
        p = notes["fx"]["page"]-1
        for i,l in enumerate(folded[p]):
            if t=="ENKAI" and not l.startswith("20. net yabanci para varlik"):
                continue
            if t=="GLRMK" and not l.startswith("net yabanci para pozisyonu "):
                continue
            if COMPILED["fx"][0].search(l):
                for j in range(i, min(i+3, len(pages[p]))):
                    nums = NUMBER.findall(pages[p][j])
                    if nums:
                        if t=="BRSAN":
                            nums = pages[p][j].split()[-8:]
                            if len(nums)!=8 or not NUMBER.fullmatch(nums[3]):
                                break
                        column = -1 if t=="TOASO" and slot and not archived else FX_COLUMN.get(t,0)
                        token = nums[column]
                        source_rows["fx"] = dict(**clip(pages,p,i,0,j-i), raw=token, value=tr_amount(token))
                        break
                break
    if archived and t in ISSUER:
        patterns = ({"interest":r"^banka kredileri faiz giderleri \(\d",
                     "lease_interest":r"^kiralama islemlerinden faiz giderleri \(\d"} if t=="EREGL" else
                    {"interest":r"^faiz gider(?:i|leri) (?:\(\*\) ?)?\(\d"})
        amounts = {}
        for key,pattern in patterns.items():
            hits = [(p,i) for p,i,line in rows if re.search(pattern,line) and NUMBER.search(pages[p][i])]
            if len(hits)!=1:
                continue
            p,i = hits[0]
            raw = NUMBER.search(pages[p][i])[0]
            amounts[key] = dict(**clip(pages,p,i,0,0),raw=raw,value=tr_amount(raw))
        total = -sum(c["value"] for c in amounts.values())
        if (len(amounts)==len(patterns) and len({c["page"] for c in amounts.values()})==1
                and total>0 and facts.get("interest_cf",{}).get("value",total)==total):
            source_rows.update(amounts)
    if t in INTEREST:
        for p,i,l in rows:
            if re.search(INTEREST[t],l) and (tokens := NUMBER.findall(pages[p][i])):
                value = tr_amount(tokens[0])
                if archived and "interest_cf" in facts and facts["interest_cf"]["value"]!=abs(value):
                    # A bank-only subtotal cannot be reconciled to this cash-flow adjustment.
                    break
                source_rows["interest"] = dict(**clip(pages,p,i,0,0), raw=tokens[0], value=value)
                break
    return source_rows, notes
