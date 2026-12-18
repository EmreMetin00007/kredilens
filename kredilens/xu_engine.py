"""Reproducible credit screening. Missing inputs are not equivalent to zero."""
from decimal import Decimal as D
from datetime import date, timedelta

from .kap import EBITDA
from .engine import eb, ratio, rounded, tr

FINANCE_GROUPS = {"KCHOL", "SAHOL"}


def million(value, scale):
    return None if value is None else D(value)*scale/1000000


def ttm(record, meta, f, notes, prior):
    if not EBITDA <= f.keys():
        return None
    current = million(eb(f),meta["unit_multiplier"])
    if record["slot"] == 0:
        return current
    if prior is None and record.get("unavailable_year_end"):
        return None
    if not prior or prior["company_ticker"] != record["ticker"] or prior["slot"] != 0:
        raise ValueError("Önceki yıl sonu farklı şirkete veya döneme ait")
    if date.fromisoformat(prior["period_end"]) + timedelta(days=1) != date.fromisoformat(meta["period_start"]):
        raise ValueError("Mali yılın hemen öncesindeki kapanış kullanılmalı")
    if prior["source"]["published_at"] >= meta["published_at"]:
        raise ValueError("İleri tarihli yıl sonu verisi")
    factor = notes.get("basis",{}).get("coefficient")
    old = prior["kap_facts"]
    if (not factor or not EBITDA <= old.keys() or any("prior_ytd" not in f[k] for k in EBITDA)
            or prior["source"]["consolidation"] != meta["consolidation"]):
        return None
    return (million(eb(old), prior["source"]["unit_multiplier"])*D(factor)
            + current - million(eb(f, True), meta["unit_multiplier"]))


def metrics(record, meta, f, pdf, notes, prior):
    scale = meta["unit_multiplier"]
    x = {key:v["value"] for key,v in f.items()}
    x.update({k:0 for k in meta["reconciled_omissions"]})
    y = {key:v["value"] for key,v in pdf.items()}
    ebitda = ttm(record, meta, f, notes, prior)
    short = debt = net = None
    if {"short","due","long","cash"} <= x.keys():
        short = x["short"] + x["due"]
        debt = short + x["long"]
        net = million(debt - x["cash"], scale)
    interest = None
    basis = None
    if "interest" in y:
        interest = abs(y["interest"]) + abs(y.get("lease_interest",0))
        basis = "pdf_partial" if record["ticker"] in ("ASTOR","CVKMD") else "pdf"
        if "interest_cf" in x and interest != x["interest_cf"]:
            raise ValueError("Faiz gideri nakit akış mutabakatıyla uyuşmuyor")
    elif x.get("interest_cf",0) > 0:
        interest = x["interest_cf"]
        basis = "cashflow_adjustment"
    adjusted = y.get("hedged")
    if "export_loans" in y:
        adjusted = y["fx"] + y["export_loans"] + y["export_stock"]
    values = dict(
        current_ratio=ratio(x["current_assets"], x["current_liabilities"]),
        net_working_capital_try_m=million(x["current_assets"]-x["current_liabilities"],scale),
        short_term_debt_share=ratio(short,debt) if debt else None,
        total_financial_debt_try_m=million(debt,scale),
        net_debt_try_m=net,
        ebitda_ttm_try_m=ebitda,
        net_debt_to_ebitda=ratio(net,ebitda) if net is not None and ebitda is not None else None,
        issuer_adjusted_net_debt_to_ebitda=ratio(y["issuer_net_debt"],y["issuer_ebitda"])
            if "issuer_net_debt" in y else None,
        interest_coverage_ytd=ratio(x["operating"],interest) if interest and "operating" in x else None,
        interest_expense_ytd_try_m=million(interest,scale),
        operating_cash_flow_ytd_try_m=million(x.get("cfo"),scale),
        fx_net_position_try_m=million(y.get("fx"),scale),
        fx_after_additional_hedges_try_m=million(adjusted,scale),
        related_trade_receivables_share=ratio(x["related_trade"],x["trade"])
            if {"trade","related_trade"} <= x.keys() else None)
    return values, basis


def memo(record, meta, facts, pdf, notes, prior):
    t = record["ticker"]
    m, basis = metrics(record, meta, facts, pdf, notes, prior)
    flags, positives, issues = [], [], []

    def flag(code, text, severity, refs):
        ids = [k for k in refs if k in facts or k in pdf or k in notes or k == "audit_opinion"]
        key = ids[0]
        # An equal amount anywhere in a PDF is only a cross-check. Cite the labelled KAP cell.
        proof = pdf.get(key)
        if proof:
            ref = f"PDF s. {proof['page']}"
            quote = " ".join(proof["rows"])
        elif key == "audit_opinion":
            ref, quote = "KAP · Denetçi görüşü", meta["audit"].get("excerpt",meta["audit"]["opinion"])
        else:
            ref, quote = "KAP · "+facts[key]["title"], facts[key]["raw"]
        flags.append(dict(category=code, severity=severity, finding=text, evidence_ids=ids,
                          footnote_ref=ref, evidence_quote=quote, pdf_page=proof["page"] if proof else None))

    if meta["audit"] and meta["audit"]["opinion"] != "Olumlu":
        flag("AUDIT","Denetçi görüşü “"+meta["audit"]["opinion"]+"”. Görüşün dayanağını inceleyin.", "HIGH",["audit_opinion"])
    if not meta["audit"]:
        issues.append("KAP bildiriminde denetim görüşü yer almıyor.")
    if "emphasis" in notes:
        issues.append("Denetim raporunda ayrıca incelenecek bir husus var. İlgili kaynak satırlarına bakın.")
    if t in FINANCE_GROUPS:
        issues.append("Holdingin konsolide verileri finansal faaliyetleri de içerir. Genel eşikler uygulanmadı.")
    else:
        cur = m["current_ratio"]
        if cur is not None and cur < 1:
            flag("LIQUIDITY",f"Cari oran {tr(cur,3)}. Dönen varlıklar kısa vadeli yükümlülüklerin altında.",
                 "HIGH",["current_assets","current_liabilities"])
        share = m["short_term_debt_share"]
        if share is not None and share >= D(".60"):
            flag("REFINANCING",f"Finansal borcun %{tr(share*100,1)}’i kısa vadeli. Yenileme planını inceleyin.",
                 "MEDIUM",["short","due","long"])
        ic = m["interest_coverage_ytd"]
        if ic is not None and ic < 1:
            desc = "Dipnot verisiyle" if basis=="pdf" else "Seçili gider kalemiyle yaklaşık"
            flag("INTEREST_COVERAGE",f"{desc} faiz karşılama oranı {tr(ic,3)}. Borç servis kaynaklarını kontrol edin.",
                 "HIGH" if basis=="pdf" else "MEDIUM",
                 ["interest","lease_interest","interest_cf","operating"])
        lev = m["net_debt_to_ebitda"]
        if lev is not None and lev >= 4:
            flag("LEVERAGE",f"Net borç, son 12 aylık pilot FAVÖK’ün {tr(lev)} katı. Sözleşme tanımını kontrol edin.",
                 "HIGH",["long","short","due","cash","operating","other_income","other_expense","da","basis"])
        if m["ebitda_ttm_try_m"] is not None and m["ebitda_ttm_try_m"] <= 0:
            flag("NONPOSITIVE_EBITDA","Son 12 aylık FAVÖK pozitif olmadığı için kaldıraç oranı hesaplanmadı.",
                 "HIGH",["operating","other_income","other_expense","da","basis"])
        cfo = m["operating_cash_flow_ytd_try_m"]
        if cfo is not None and cfo < 0:
            flag("OPERATING_CASH_FLOW",f"Mali yıl başından itibaren işletme nakit akışı {tr(cfo)} milyon TL.",
                 "MEDIUM",["cfo"])
        if cfo is not None and cfo > 0:
            positives.append(f"İşletme faaliyetleri mali yıl başından itibaren {tr(cfo)} milyon TL nakit üretti.")
        if m["net_debt_try_m"] is not None and m["net_debt_try_m"] < 0:
            positives.append(f"Nakit ve benzerleri finansal borcu {tr(-m['net_debt_try_m'])} milyon TL aşıyor.")
        related = m["related_trade_receivables_share"]
        if related is not None and related >= D(".50"):
            flag("RELATED_PARTY",f"Kısa vadeli ticari alacaklarda ilişkili taraf payı %{tr(related*100,1)}.",
                 "MEDIUM",["related_trade","trade"])
    if basis=="cashflow_adjustment":
        issues.append("Faiz karşılama yaklaşık değerdir. Payda, nakit akış mutabakatındaki faiz gideri düzeltmesidir.")
    if basis=="pdf_partial":
        kind = "banka kredileri" if t=="ASTOR" else "kredi ve leasing"
        issues.append(f"Faiz karşılama yalnızca {kind} faiz giderini kullanır. Kapsamı sınırlıdır.")
    if prior and prior["source"]["consolidation"] != meta["consolidation"]:
        issues.append("Yıl sonuna göre konsolidasyon kapsamı değişti. Son 12 ay birleştirilmedi.")
    if t=="BIMAS" and record["end"].startswith("2025-") and record["slot"] and notes.get("basis",{}).get("coefficient"):
        issues.append("Katsayı, dipnottaki cari dönem ve önceki yıl sonu endekslerinin oranından hesaplandı.")
    if not basis and t=="ASTOR" and record["end"]=="2024-12-31":
        issues.append("Nakit akış düzeltmesi faiz gelir ve giderlerini birlikte içeriyor. Banka faizleri tek başına toplam gideri doğrulamıyor.")
    elif not basis:
        issues.append("Faiz gideri ayrı olarak doğrulanamadı. Toplam finansman gideri yerine kullanılmadı.")
    if meta["reconciled_omissions"]:
        issues.append("Ayrı tutar açıklanmayan borç satırları, yükümlülük alt kalemleri toplama eşit olduğu için sıfır kabul edildi.")
    if m["net_debt_try_m"] is None:
        issues.append("Finansal borç bileşenleri tam uzlaşmadığı için borç hesapları boş bırakıldı.")
    if m["ebitda_ttm_try_m"] is None:
        issues.append(notes.get("basis",{}).get("review","Karşılaştırma temeli veya FAVÖK girdileri doğrulanamadı. Son 12 aylık hesap boş bırakıldı."))
    if m["fx_net_position_try_m"] is None:
        issues.append("Döviz tablosunda dönem, birim veya TL sütunu için manuel doğrulama gerekiyor.")
    if not pdf:
        issues.append("PDF eşleşmesi yok. Hesaplar KAP tablosuyla sınırlı.")
    flags.sort(key=lambda flag:flag["severity"]!="HIGH")
    signal = "WATCHLIST" if any(r["severity"]=="HIGH" for r in flags) else "REVIEW"
    summary = " ".join(r["finding"] for r in flags[:2])
    if not summary:
        summary = "Grup yapısı ayrıca incelenmeli." if t in FINANCE_GROUPS else "Hesaplanabilen göstergelerde eşik uyarısı oluşmadı."
    return dict(company_ticker=t,company_name=record["name"],slot=record["slot"],
                period=record["end"][:7].replace("-","/"),period_end=record["end"],
                source=meta,prior_year_source=prior["source"]["url"] if prior else None,
                method="xu050-rules-v1",review_required=True,overall_credit_signal=signal,
                risk_score_100=None,interest_basis=basis,
                key_metrics_verified={k:rounded(v,3 if k.endswith("_try_m") else 4) for k,v in m.items()},
                red_flags=flags,positive_factors=positives,limitations=issues,
                credit_committee_summary=summary,kap_facts=facts,pdf_facts=pdf,notes=notes)
