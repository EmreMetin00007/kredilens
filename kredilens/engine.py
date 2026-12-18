"""Credit screening baseline. Everything monetary enters in TRY thousands."""
from decimal import Decimal as D, ROUND_HALF_UP

from .kap import EBITDA


def ratio(x, y):
    return D(x) / D(y) if y > 0 else None


def rounded(value, digits=4):
    if value is None:
        return None
    return float(D(value).quantize(D(1).scaleb(-digits), rounding=ROUND_HALF_UP))


def eb(f, previous=False):
    x = {k: f[k]["prior_ytd" if previous else "value"] for k in EBITDA}
    if previous:
        x = {k: item["value"] for k, item in x.items()}
    # Expenses appear as negative amounts in the taxonomy.
    return x["operating"] + x["da"] - x["other_income"] - x["other_expense"]


def calculate(facts, pdf, notes, annual=None):
    x = {k: D(item["value"]) for k, item in facts.items()}
    y = {k: D(item["value"]) for k, item in pdf.items()}
    short = x["short"] + x["due"]
    debt = short + x["long"]
    net = debt - x["cash"]
    ebitda = D(eb(facts))
    if annual is not None:
        ebitda += D(eb(annual)) * D(notes["basis"]["coefficient"]) - eb(facts, True)
    interest = -y["interest"] - y.get("lease_interest", 0)
    if "interest_cf" in x and interest != x["interest_cf"]:
        raise ValueError("Faiz gideri dipnot ve nakit akış tablosunda farklı")
    adjusted = y.get("hedged")
    if "export_loans" in y:
        adjusted = y["fx"] + y["export_loans"] + y["export_stock"]
    return {
        "current_ratio": ratio(x["current_assets"], x["current_liabilities"]),
        "net_working_capital_try_m": (x["current_assets"] - x["current_liabilities"])/1000,
        "short_term_debt_share": ratio(short, debt),
        "total_financial_debt_try_m": debt/1000,
        "net_debt_try_m": net/1000,
        "ebitda_ttm_try_m": ebitda/1000,
        "net_debt_to_ebitda": ratio(net, ebitda),
        "issuer_adjusted_net_debt_to_ebitda": ratio(y["issuer_net_debt"], y["issuer_ebitda"])
            if "issuer_net_debt" in y else None,
        "interest_coverage_ytd": ratio(x["operating"], interest),
        "interest_expense_ytd_try_m": interest/1000,
        "operating_cash_flow_ytd_try_m": x["cfo"]/1000,
        "fx_net_position_try_m": y["fx"]/1000,
        "fx_after_additional_hedges_try_m": adjusted/1000 if adjusted is not None else None,
        "related_trade_receivables_share": ratio(x["related_trade"], x["trade"]),
    }


def tr(value, decimals=2):
    if value is None:
        return "—"
    return f"{rounded(value, decimals):,.{decimals}f}".translate(str.maketrans(",.", ".,"))


def findings(m, facts, pdf, notes):
    flags, positives = [], []

    def flag(category, severity, finding, metric, refs):
        key = refs[0]
        if key in facts:
            key = "statement_" + key
            refs = [key, *refs]
        entry = pdf[key]
        note = f"Dipnot {entry['note']} · " if entry["note"] else ""
        location = f"{note}PDF s. {entry['page']}"
        quote = " ".join(entry["rows"])
        flags.append(dict(category=category, severity=severity, finding=finding,
                          metric=metric, evidence_ids=refs, footnote_ref=location,
                          evidence_quote=quote))

    current = m["current_ratio"]
    if current is not None and current < 1:
        flag("LIQUIDITY", "HIGH", f"Cari oran {tr(current,3)}. Dönen varlıklar kısa vadeli yükümlülükleri karşılamıyor.",
             "current_ratio", ["current_assets", "current_liabilities"])
    share = m["short_term_debt_share"]
    if share is not None and share >= D(".60"):
        flag("REFINANCING", "MEDIUM", f"Finansal borcun %{tr(share*100,1)}’i kısa vadeli. Yenileme planı incelenmeli.",
             "short_term_debt_share", ["short", "due", "long"])
    ic = m["interest_coverage_ytd"]
    if ic is not None and ic < 1:
        flag("INTEREST_COVERAGE", "HIGH", f"Yıl başından itibaren esas faaliyet kârı faiz giderinin {tr(ic,3)} katı. Faiz ödeme kaynakları incelenmeli.",
             "interest_coverage_ytd", ["interest", *(["lease_interest"] if "lease_interest" in pdf else []), "operating"])
    cash = m["operating_cash_flow_ytd_try_m"]
    if cash < 0:
        flag("OPERATING_CASH_FLOW", "MEDIUM", f"Yıl başından itibaren işletme nakit akışı {tr(cash)} milyon TL. İşletme sermayesi hareketleri incelenmeli.",
             "operating_cash_flow_ytd_try_m", ["cfo"])
    if cash > 0:
        positives.append(f"İşletme faaliyetleri yıl başından itibaren {tr(cash)} milyon TL nakit üretti.")
    if m["net_debt_try_m"] < 0:
        positives.append(f"Nakit ve benzerleri finansal borcu {tr(-m['net_debt_try_m'])} milyon TL aşıyor.")
    related = m["related_trade_receivables_share"]
    if related is not None and related >= D(".50"):
        flag("RELATED_PARTY", "MEDIUM", f"Kısa vadeli ticari alacakların %{tr(related*100,1)}’i ilişkili taraflardan. Tahsilat koşulları incelenmeli.",
             "related_trade_receivables_share", ["related_trade", "trade"])
    leverage = m["net_debt_to_ebitda"]
    if leverage is not None and leverage >= 4:
        flag("LEVERAGE", "HIGH", f"Pilot tanımıyla net borç son 12 aylık FAVÖK’ün {tr(leverage)} katı. Kredi sözleşmesindeki tanım ayrıca kontrol edilmeli.",
             "net_debt_to_ebitda", ["long", "short", "due", "cash", "operating", "da", "other_income", "other_expense", "basis"])
    return flags, positives


def make_memo(ticker, period, meta, facts, pdf, notes, year_end=None):
    annual = None
    if period.month != 12:
        if (not year_end or year_end["company_ticker"] != ticker or
                year_end["period"] != f"{period.year-1}/12" or
                year_end["source"]["published_at"] >= meta["published_at"]):
            raise ValueError("Son 12 ay için doğru yıl sonu raporu gerekli")
        annual = year_end["kap_facts"]
    m = calculate(facts, pdf, notes, annual)
    flags, positives = findings(m, facts, pdf, notes)
    watch = any(f["severity"] == "HIGH" for f in flags)
    issues = []
    if meta["audit"] is None:
        issues.append("Bildirimde denetçi görüşü yok. Olumlu görüş varsayılmadı.")
    if "emphasis" in notes:
        issues.append("Denetçi ilişkili taraf yoğunlaşmasına dikkat çekiyor. Görüş değişmemiş.")
    if m["issuer_adjusted_net_debt_to_ebitda"] is not None:
        issues.append("Şirketin düzeltilmiş kaldıraç oranı ve pilotun konsolide oranı ayrı tanımlara dayanıyor.")
    if m["fx_after_additional_hedges_try_m"] is None:
        issues.append("İlave korunma etkisi hesaplanmadı. Kur riski için vade, türevler ve doğal korunma birlikte incelenmeli.")
    if m["ebitda_ttm_try_m"] <= 0:
        issues.append("Son 12 ay FAVÖK pozitif olmadığı için kaldıraç oranı verilmedi.")
    priority = sorted(flags, key=lambda f: f["severity"] != "HIGH")
    summary = " ".join(f["finding"] for f in priority[:2]) or "İncelenen eşiklerde uyarı oluşmadı."
    if positives:
        summary += " " + positives[0]
    summary += " Teminat, dava ve kur riskleri için dipnotlar analist tarafından değerlendirilmeli."
    return dict(company_ticker=ticker, period=period.strftime("%Y/%m"), source=meta,
                prior_year_source=year_end["source"]["url"] if annual else None,
                method="rules-v1", review_required=True, risk_score_100=None,
                overall_credit_signal="WATCHLIST" if watch else "REVIEW",
                key_metrics_verified={k: rounded(v, 3 if k.endswith("_try_m") else 4) for k, v in m.items()},
                red_flags=flags, positive_factors=positives, limitations=issues,
                credit_committee_summary=summary, kap_facts=facts, pdf_facts=pdf, notes=notes)
