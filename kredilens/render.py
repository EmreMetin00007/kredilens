"""Offline HTML, Markdown evidence and strict JSON, all derived from the same memo."""
from html import escape
import json

from .engine import tr
from .quality import slug

ISSUERS = {"FROTO": "Ford Otosan", "TUPRS": "Tüpraş", "EREGL": "Ereğli Demir Çelik",
           "ARCLK": "Arçelik", "SISE": "Şişecam"}
TOPICS = {"maturity": "Borç ve vade dağılımı", "fx": "Döviz pozisyonu", "related": "İlişkili taraflar",
          "collateral": "Teminat, rehin ve ipotekler", "litigation": "Dava karşılıkları",
          "audit": "Denetçi değerlendirmesi", "emphasis": "Dikkat çekilen husus",
          "basis": "Karşılaştırma ve TMS 29"}
METRICS = {
    "current_ratio": "Cari oran", "net_debt_to_ebitda": "Net borç / FAVÖK · 12 ay",
    "interest_coverage_ytd": "Faiz karşılama · yıl başından",
    "short_term_debt_share": "Kısa vadeli finansal borç payı",
    "net_working_capital_try_m": "Net işletme sermayesi",
    "total_financial_debt_try_m": "Finansal borç", "net_debt_try_m": "Net finansal borç",
    "ebitda_ttm_try_m": "FAVÖK · son 12 ay",
    "issuer_adjusted_net_debt_to_ebitda": "Şirket tanımıyla düzeltilmiş kaldıraç",
    "operating_cash_flow_ytd_try_m": "İşletme nakit akışı · yıl başından",
    "interest_expense_ytd_try_m": "Faiz gideri · yıl başından",
    "related_trade_receivables_share": "Kısa vadeli ticari alacaklarda ilişkili taraf payı",
    "fx_net_position_try_m": "Dipnottaki net döviz pozisyonu",
    "fx_after_additional_hedges_try_m": "İlave korunma dahil pozisyon¹",
}
METHOD = (
    "Pilot FAVÖK’ü hesaplamak için esas faaliyet kârından diğer faaliyet gelir ve giderlerinin "
    "net etkisini çıkardık, amortisman ve itfayı ekledik. Ara dönemlerde önceki yılın tamamını "
    "rapordaki katsayıyla güncelledik, karşılaştırmalı ara dönemi çıkarıp cari ara dönemi ekledik. "
    "Ereğli’de karşılaştırmalı tablolara ek endeksleme uygulanmadı. Faiz karşılama oranı, yıl başından "
    "itibaren esas faaliyet kârının aynı dönem faiz giderine bölümüdür. Net borç, kısa vadeli borçlanmalar, "
    "uzun vadeli borcun kısa vadeye düşen kısmı ve uzun vadeli borçlanmalar toplamından nakit ve benzerleri "
    "düşülerek hesaplandı. Negatif net borç net nakde işaret eder."
)
DISCLAIMER = ("Deneysel kurallar, analistin inceleme sırasını belirlemeye yardımcı olur. "
              "Kredi tahsisi, temerrüt olasılığı veya yatırım önerisi içermez. "
              "Tüm dönemler analist incelemesi gerektirir.")
FX_TEXT = {
    "FROTO": "2025 yıl sonunda ihracat anlaşması kapsamındaki krediler ve ihraç edilecek stoklar "
             "eklendi. Bu senaryo stok satışı ile tahsilat zamanlamasına bağlıdır. Ara dönemler için bu hesap yapılmadı.",
    "ARCLK": "Şirketin riskten korunma araçları sonrasında açıkladığı TL karşılığıdır.",
    "TUPRS": "Şirketin nakit akış koruması ve doğal korunma kapsamındaki stokları dahil ettiği tutardır.",
}
POLICY = ("Cari oran veya faiz karşılama 1’in altındaysa ya da net borç / FAVÖK en az 4 ise "
          "öncelikli inceleme işareti verilir. Kısa vadeli borç payının %60’a, ilişkili taraf payının "
          "%50’ye ulaşması veya işletme nakit akışının negatif olması ek uyarı üretir. "
          "Eşikler sektöre göre kalibre edilmedi.")


def display(k, v):
    if v is None:
        return "—"
    if k.endswith("_share"):
        return "%" + tr(v*100, 1)
    if k.endswith("_try_m"):
        return tr(v, 3)
    return tr(v, 3 if k in ("current_ratio", "interest_coverage_ytd") else 2) + "×"


def audit(m):
    a = m["source"]["audit"]
    if not a:
        return "Görüş bildirilmemiş"
    return ("Yıllık denetim" if a["type"] == "Sürekli" else "Sınırlı denetim") + " · " + a["opinion"]


def pdf_ref(m, clip):
    return f'{m["source"]["pdf_url"]}#page={clip["page"]}'


def foot(clip):
    return (f'Dipnot {clip["note"]} · ' if clip["note"] else "") + f'PDF s. {clip["page"]}'


def markdown(m):
    s = m["source"]
    out = [f'# {m["company_ticker"]} · {m["period"]}', "", f'[KAP {s["kap_disclosure_id"]}]({s["url"]}) · '
           f'{s["published_at"]} · Konsolide · Kaynak tutarlar bin TL', "", audit(m), "",
           m["credit_committee_summary"], "", "## Göstergeler", "",
           "| Hesaplama | Değer |", "| --- | ---: |"]
    for k, title in METRICS.items():
        unit = " (milyon TL)" if k.endswith("_try_m") else ""
        out.append(f'| {title}{unit} | {display(k, m["key_metrics_verified"][k])} |')
    out.extend(["", "¹ " + FX_TEXT.get(m["company_ticker"], "Ek korunma tutarı hesaplanmadı."), "",
                "## Analist kontrolü", ""])
    for flag in m["red_flags"]:
        out.append(f'- {flag["finding"]} ({flag["footnote_ref"]})')
    out += ["- "+v for v in m["positive_factors"] + m["limitations"]]
    out.extend(["", "## Dayanaklar", "", METHOD, ""])
    if m["prior_year_source"]:
        out.append(f'[Son 12 ay hesabında kullanılan yıl sonu]({m["prior_year_source"]})')
    out += ["", "| KAP kalemi | Cari dönem | Önceki ara dönem |", "| --- | ---: | ---: |"]
    for f in m["kap_facts"].values():
        out.append(f'| {f["title"]} | {f["raw"]} | {f.get("prior_ytd",{}).get("raw","")} |')
    out += ["", "| PDF satırı | Seçilen tutar | Kaynak |", "| --- | ---: | --- |"]
    for f in m["pdf_facts"].values():
        text = " ".join(f["rows"]).replace("|", r"\|")
        out.append(f'| {text} | {f["raw"]} | [{foot(f)}]({pdf_ref(m,f)}) |')
    out += ["", "## Dipnotlardan seçilen satırlar", "",
            "Sayfa numaraları PDF dosyasındaki sırayı gösterir. Satırlarda kaynak sütun sırası korunur. "
            "Sütun kapsamı ve dipnotun devamı için sayfa bağlantısını açın."]
    for k, name in TOPICS.items():
        clip = m["notes"].get(k)
        if not clip:
            if k == "audit":
                a = s["audit"] or {}
                out += ["", "### "+name, "", a.get("excerpt", audit(m)), "", f'[KAP]({s["url"]})']
            continue
        out += ["", "### "+name, "", f'[{foot(clip)}]({pdf_ref(m,clip)})', "",
                "| Satır | Kaynak metni |", "| ---: | --- |"]
        for j, row in enumerate(clip["rows"], clip["start_line"]):
            out.append(f'| {j} | ' + row.replace("|", r"\|") + " |")
    return "\n".join(out+["", POLICY, "", DISCLAIMER, ""])


STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f3f5f6;color:#162f39;font:16px/1.55 'Segoe UI',sans-serif}
main{width:min(1120px,94%);margin:0 auto 60px}header{background:#102e38;color:#fff;padding:27px 0 38px}
header div{width:min(1120px,94%);margin:auto}header a,header small{color:#96e1cc}header p{color:#c9dddd;margin:6px 0 0}
h1{font-size:clamp(26px,4vw,40px);line-height:1.16;letter-spacing:-.03em;margin:16px 0 4px}
h2{font-size:22px;letter-spacing:-.02em;margin:28px 0 10px}h3{font-size:17px}a{color:#00695e;font-weight:600;text-underline-offset:3px}
section,details{background:white;border:1px solid #dce4e6;border-radius:9px;margin-top:13px;padding:18px 24px}
section>:first-child{margin-top:0}section>:last-child{margin-bottom:0}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,385px),1fr));gap:18px}
.scroll{overflow:auto}table{width:100%;border-collapse:collapse;text-align:right;font-variant-numeric:tabular-nums;font-size:15px}
th,td{padding:11px 9px;border-bottom:1px solid #e4ebec;white-space:nowrap}th{font-size:13px;color:#536771}
td:first-child,th:first-child{text-align:left}.grid td:first-child{white-space:normal}.grid section{min-width:0}tr:last-child td{border:0}tbody tr:hover{background:#f2faf8}
.high,.normal{font-size:13px;font-weight:600;display:inline-block;padding:3px 9px;border-radius:5px}
.high{color:#913b1e;background:#fff0e4}.normal{color:#305463;background:#e9f1f5}
small{font-size:14px;color:#4b6470}li{margin:10px 0}ul{padding-left:19px}summary{cursor:pointer;font-weight:600}
pre{font:14px/1.6 'Consolas',monospace;white-space:pre-wrap;overflow-wrap:anywhere}
aside{padding:22px 0;color:#50636c;font-size:14px}nav{display:flex;flex-wrap:wrap;gap:12px 22px;margin-top:18px}
@media(max-width:640px){section,details{padding:13px}.grid{gap:0}td:first-child{white-space:normal}th,td{padding:9px 5px}}
@media print{body,header,header p{color:black;background:white}section,details{break-inside:avoid}nav{display:none}}
"""


def layout(title, sub, body, back=False):
    brand = '<a href="index.html">← Tüm şirketler</a>' if back else '<small>KREDİLENS &nbsp; / &nbsp; KREDİ İSTİHBARATI</small>'
    return f"""<!doctype html><html lang="tr"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title} · KrediLens</title>
<style>{STYLE}</style><header><div>{brand}<h1>{title}</h1><p>{sub}</p></div></header>
<main>{body}<aside>{DISCLAIMER}</aside></main></html>"""


def badge(m):
    high = m["overall_credit_signal"] == "WATCHLIST"
    return '<span class="high">Öncelikli</span>' if high else '<span class="normal">Standart</span>'


def table(records, first):
    rows = []
    for m in records:
        a = m["key_metrics_verified"]
        cells = "".join(f'<td>{display(k,a[k])}</td>' for k in list(METRICS)[:4])
        rows.append(f'<tr><td><a href="{slug(m)}.html">{m[first]}</a></td>{cells}'
                    f'<td>{len(m["red_flags"])}</td><td>{badge(m)}</td></tr>')
    col = "Şirket" if first == "company_ticker" else "Dönem"
    return (f'<section class="scroll"><table><thead><tr><th>{col}</th><th>Cari oran</th>'
            '<th>Net borç / FAVÖK</th><th>Faiz karşılama</th><th>KV borç payı</th>'
            '<th>Uyarı</th><th>İnceleme</th></tr></thead><tbody>'+"".join(rows)+'</tbody></table></section>')


def overview(records):
    latest = max(m["period"] for m in records)
    current = [m for m in records if m["period"] == latest]
    periods = sorted({m["period"] for m in records})
    links = "".join(f'<a href="#{t}">{t}</a>' for t in ISSUERS)
    body = (f'<nav>{links}<a href="#method">Hesaplama yöntemi</a></nav>'
            f'<h2>Son dönem · {latest}</h2><small>Şirket kodunu seçerek hesaplara, bulgulara ve dipnotlara ulaşabilirsiniz.</small>'
            + table(current, "company_ticker") +
            '<p><small>KV borç payı kısa vadeli finansal borçların toplam finansal borçlara oranıdır. '
            'Faiz karşılama yıl başından itibaren, kaldıraç son 12 ay üzerinden hesaplandı.</small></p>')
    for ticker, name in ISSUERS.items():
        subset = [m for m in records if m["company_ticker"] == ticker]
        body += f'<h2 id="{ticker}">{name} · {ticker}</h2>' + table(subset, "period")
    body += f'<section id="method"><h2>Hesaplama yöntemi</h2><p>{METHOD}</p><p>{POLICY}</p></section>'
    return layout("Kredi inceleme dosyaları",
                  f'{len(current)} şirket &nbsp; / &nbsp; {len(records)} konsolide rapor &nbsp; / &nbsp; {periods[0]} – {latest}', body)


def detail(m):
    s, t = m["source"], m["company_ticker"]
    stem = slug(m)
    links = (f'<nav><a href="{s["url"]}">KAP {s["kap_disclosure_id"]}</a>'
             f'<a href="{s["pdf_url"]}">KAP eki</a><a href="../data/pdf/{s["kap_disclosure_id"]}.pdf">Yerel PDF</a><a href="{stem}.md">Kanıt dosyası</a>'
             f'<a href="{stem}.json">JSON</a><a href="#notes">Dipnotlar</a></nav>')
    rows = "".join(f'<tr><td>{name}</td><td>{display(k,m["key_metrics_verified"][k])}</td></tr>'
                   for k,name in METRICS.items())
    issues = "".join(f'<li>{escape(v)}</li>' for v in m["limitations"])
    good = "".join(f'<li>{escape(v)}</li>' for v in m["positive_factors"])
    flags = ""
    for f in m["red_flags"]:
        refs = []
        for key in f["evidence_ids"]:
            fact = m["kap_facts"].get(key)
            if fact:
                refs.append(escape(fact["title"])+" "+escape(fact["raw"]))
            elif key in m["pdf_facts"]:
                item = m["pdf_facts"][key]
                refs.append(f'<a href="{pdf_ref(m,item)}">{foot(item)}</a> {item["raw"]}')
        flags += f'<li>{escape(f["finding"])}<br><small>{" · ".join(refs)}</small></li>'
    fx = FX_TEXT.get(t, "İlave korunma tutarı hesaplanmadı.")
    body = (links + f'<section>{badge(m)} &nbsp; {audit(m)}<p>{escape(m["credit_committee_summary"])}</p></section>'
            '<div class="grid"><section><h2>Finansal göstergeler</h2><small>Tutarlar milyon TL · — veri yok veya hesaplanmadı</small>'
            f'<div class="scroll"><table>{rows}</table></div><p><small>¹ {fx}</small></p></section>'
            f'<section><h2>Kontrol listesi</h2><small>Kaynak tutarlar bin TL</small><ul>{flags or "<li>Eşik uyarısı yok.</li>"}</ul>'
            + (f'<h3>Olumlu göstergeler</h3><ul>{good}</ul>' if good else "")
            + (f'<h3>İnceleme notları</h3><ul>{issues}</ul>' if issues else "") + '</section></div>'
            '<h2 id="notes">Kaynak satırları</h2><small>Sütun başlıkları ve devamındaki açıklamalar için ilgili PDF sayfasını açın.</small>')
    for key, name in TOPICS.items():
        c = m["notes"].get(key)
        if c:
            body += (f'<details><summary>{name} · {foot(c)}</summary>'
                     f'<p><a href="../data/pdf/{s["kap_disclosure_id"]}.pdf#page={c["page"]}">Yerel sayfayı aç</a> · '
                     f'<a href="{pdf_ref(m,c)}">KAP sayfasını aç</a></p>'
                     '<pre>'+escape("\n".join(c["rows"]))+'</pre></details>')
        elif key == "audit":
            body += f'<details><summary>{name} · KAP</summary><p>{escape((s["audit"] or {}).get("excerpt",audit(m)))}</p></details>'
    body += '<details><summary>Hesaplama ve eşikler</summary><p>'+METHOD+'</p><p>'+POLICY+'</p>'
    if m["prior_year_source"]:
        body += f'<a href="{m["prior_year_source"]}">Önceki yıl sonu</a> · Katsayı {m["notes"]["basis"]["coefficient"]}'
    body += '</details>'
    return layout(f'{ISSUERS[t]} · {m["period"]}',
                  f'{t} &nbsp; / &nbsp; Konsolide &nbsp; / &nbsp; KAP yayını {s["published_at"][:10]}',body,True)


def outputs(records):
    for m in records:
        for ext, text in [("json", json.dumps(m, indent=2, ensure_ascii=False, allow_nan=False)+"\n"),
                          ("md", markdown(m)), ("html", detail(m))]:
            yield f"{slug(m)}.{ext}", text
    yield "index.html", overview(records)
