"""Extract standard KAP fields without assuming a single fiscal calendar or TL scale."""
from datetime import date, datetime
from lxml import html as lhtml
import re

from .kap import FIELDS, EBITDA, IST, tr_amount, KAP, sha
from .notes import norm
from .xu_sources import PERIODS, EXCLUDED, ASOF, membership, listed, LISTING

TAGS = {v: k for k,v in FIELDS.items()}
SCALES = {"TL": 1, "1.000 TL": 1000, "1.000.000 TL": 1000000}
CALENDAR = ("2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30")
SPECIAL = {"MAVI": ("2026-01-31", "2026-04-30", "2026-07-31", "2026-10-31")}


def select(rows, ticker, slot, periods=PERIODS):
    candidates = [x for x in rows if (x["year"], x["period"]) == periods[slot]
                  and ticker in [s.strip() for s in x["stockCode"].split(",")]
                  and x["disclosureClass"] == "FR" and x["title"] == "Finansal Rapor"]
    if not candidates:
        raise ValueError(f"{ticker} {slot} finansal rapor bulunamadı")
    for row in candidates:
        issued = datetime.strptime(row["publishDate"], "%d.%m.%Y %H:%M:%S")
        if issued.date().isoformat() > ASOF:
            raise ValueError("Kesim tarihinden sonra yayımlanmış kayıt")
    if ticker in EXCLUDED:
        return candidates
    current = [x for x in candidates if x["isChanged"] != "DUZELTILEN"]
    if len(current) != 1 or len(candidates) > 1 and current[0]["isChanged"] != "DUZENLENEN":
        raise ValueError(f"{ticker} {slot} için sürüm seçimi belirsiz")
    return current + [x for x in candidates if x != current[0]]


def universe():
    for member in membership():
        t = member["stockCode"]
        rows = listed(member)
        for slot, end in enumerate(SPECIAL.get(t, CALENDAR)):
            versions = select(rows, t, slot)
            yield dict(ticker=t, name=member["title"], slot=slot, end=end,
                       listing_url=LISTING.format(member["mkkMemberOid"]),
                       exclusion=EXCLUDED.get(t), disclosures=[
                           dict(id=str(x["disclosureIndex"]), changed=x["isChanged"],
                                published_at=datetime.strptime(x["publishDate"], "%d.%m.%Y %H:%M:%S")
                                .replace(tzinfo=IST).isoformat()) for x in versions])


def label(node):
    return " ".join(" ".join(node.itertext()).split())


def parse(content, record):
    t = record["ticker"]
    item = record["disclosures"][0]
    uid = item["id"]
    doc = lhtml.fromstring(content.decode("utf8"))
    end = date.fromisoformat(record["end"])
    special = t == "MAVI"
    start = date(end.year - int(special and end.month == 1), 2 if special else 1, 1)
    if "fiscal_start" in record:
        start = date.fromisoformat(record["fiscal_start"])
    published = datetime.fromisoformat(item["published_at"])
    visible = " ".join(" ".join(doc.xpath('//body//text()[not(parent::script)]')).split())
    header = visible.split(" Kapat Gönderim Tarihi ")
    if (len(header) != 2 or not re.search(r'\b'+t+r'(?:, [A-Z0-9]+)*$', header[0])
            or not header[1].startswith(published.strftime("%d.%m.%Y %H:%M:%S Bildirim Tipi FR"))
            or published.date() < end):
        raise ValueError(f"{uid} şirket veya tarih uyuşmuyor")
    info = {}
    for cell in doc.xpath('//td[@class="financial-header-title"]'):
        k, val = label(cell), label(cell.getnext())
        if info.setdefault(k,val) != val:
            raise ValueError(f"{t} tutarsız sunum birimi")
    unit = info["Sunum Para Birimi"]
    scale = SCALES[unit]
    scope = info["Finansal Tablo Niteliği"]
    if scope not in ("Konsolide", "Konsolide Olmayan"):
        raise ValueError(f"Beklenmeyen kapsam {scope}")
    audit = None
    for row in doc.xpath('//*[self::th or self::td][normalize-space(.)="Görüş Türü"]/ancestor::table[1]//tr[last()]'):
        if len(row) >= 3:
            audit = dict(type=label(row[-2]), opinion=label(row[-1]))
    if audit:
        paras = [label(node) for node in doc.xpath('//div[contains(@class,"audit-opinion")]//p')]
        excerpt = next((s for s in paras if len(s)>90 and re.match(
            r"^(?:gorusumuze gore|sinirli (?:bagimsiz )?denetimimize (?:gore|ilisikteki)|sartli gorusumuze gore|yaptigimiz sinirli denetim sonucunda)",norm(s))),None)
        if excerpt:
            audit["excerpt"] = excerpt
    facts = {}
    liabilities = {}
    section = None
    for table in doc.xpath('//table[contains(@class,"financial-table ")]'):
        cols = [label(c) for c in table.xpath('.//td[@class="context-header"]//div[contains(@class,"content-tr")]')]
        if not cols:
            continue
        for cell in table.xpath('.//td[@class="taxonomy-field-name-cell"]'):
            tag = label(cell).split("|")[0]
            if tag in ("ifrs-full_CurrentLiabilitiesAbstract","ifrs-full_NoncurrentLiabilitiesAbstract"):
                section = tag
                liabilities[section] = {}
            if tag in ("ifrs-full_CurrentLiabilities","ifrs-full_NoncurrentLiabilities"):
                section = None
            k = TAGS.get(tag)
            if not k and not section:
                continue
            row = cell.getparent()
            values = [label(x) for x in row if "taxonomy-context-value" in x.get("class","")]
            if not values or not values[0]:
                continue
            if section and len(row[2].xpath('.//span[@class="space"]')) == 3 and "LiabilitiesOtherThan" not in tag:
                liabilities[section][tag] = tr_amount(values[0])
            if not k:
                continue
            span = k in EBITDA | {"interest_cf","cfo"}
            expected = (f"Cari Dönem {start:%d.%m.%Y} - {end:%d.%m.%Y}" if span else f"Cari Dönem {end:%d.%m.%Y}")
            if cols[0] != expected or k in facts:
                raise ValueError(f"{uid} {k} {cols[0]} ≠ {expected} veya tekrar")
            title = label(row.xpath('./td[@class="taxonomy-field-title"]//div[contains(@class,"content-tr")]')[0])
            note = row.xpath('./td[@class="taxonomy-footnote-cell"]')
            fact = dict(title=title, tag=tag, note=label(note[0]) if note else "",
                        raw=values[0], value=tr_amount(values[0]), column=cols[0])
            if k in EBITDA and record["slot"] and len(values)>1 and values[1]:
                prior = f"Önceki Dönem {start:%d.%m.}{start.year-1} - {end:%d.%m.}{end.year-1}"
                if cols[1] != prior:
                    raise ValueError(f"{uid} karşılaştırmalı dönem {cols[1]}")
                fact["prior_ytd"] = dict(value=tr_amount(values[1]), raw=values[1], column=cols[1])
            facts[k]=fact
    missing = {"assets","liabilities","equity","current_assets","current_liabilities"} - facts.keys()
    if missing:
        raise ValueError(f"{uid} eksik {missing}")
    if facts["assets"]["value"] != facts["liabilities"]["value"] + facts["equity"]["value"]:
        raise ValueError(f"{uid} bilanço eşitliği hatalı")
    reconciliations = {}
    for key in ("short","due","long"):
        if key in facts:
            continue
        current = key != "long"
        entries = liabilities.get("ifrs-full_" + ("Current" if current else "Noncurrent")+"LiabilitiesAbstract", {})
        total = facts["current_liabilities"]["value"]
        expected = total if current else facts["liabilities"]["value"] - total
        if entries and sum(entries.values()) == expected:
            reconciliations[key] = entries
    return dict(kap_disclosure_id=uid, url=KAP+uid, published_at=item["published_at"],
                reconciled_omissions=reconciliations,
                currency="TRY", unit_multiplier=scale, unit=unit, consolidation=scope,
                audit=audit, html_sha256=sha(content), period_start=start.isoformat()), facts
