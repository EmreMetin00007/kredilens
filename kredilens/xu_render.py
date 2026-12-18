"""Self-contained Turkish reports, with links to page-level evidence."""
from collections import defaultdict
import csv
from html import escape as e
from io import StringIO
import json

from .kap import KAP
from .quality import slug
from .render import METRICS, TOPICS, DISCLAIMER, FX_TEXT, audit, display, foot, layout
from .xu_engine import FINANCE_GROUPS
from .xu_quality import XU_SCHEMA
from .xu_sources import INDEX_URL

INTEREST = {None:"Doğrulanamadı", "pdf":"Dipnot", "pdf_partial":"Seçili faiz gideri",
            "cashflow_adjustment":"Nakit akış düzeltmesi"}
KEYS = ("current_ratio","net_debt_to_ebitda","short_term_debt_share","interest_coverage_ytd")
METHOD = ("Net borç, kısa ve uzun vadeli finansal borçların vadesi bir yılın altına inen kısımlar dahil "
          "toplamından nakit ve benzerleri düşülerek hesaplanır. FAVÖK için esas faaliyet kârından "
          "diğer faaliyet gelir ve giderlerinin net etkisi çıkarılır, amortisman ve itfa eklenir. "
          "Ara dönemde son 12 ay hesabı, karşılaştırılabilir yıl sonuna cari ara dönemin eklenmesi "
          "ve karşılaştırmalı ara dönemin çıkarılmasıyla yapılır. Faiz karşılama, mali yıl başından "
          "itibaren esas faaliyet kârının aynı dönemin seçili faiz giderine oranıdır.")
RULES = ("Cari oran veya dipnottan alınan tam kapsamlı faiz karşılama 1’in altındaysa, net borç / FAVÖK "
         "en az 4 ise, FAVÖK pozitif değilse ya da denetçi görüşü olumlu dışında bir türdeyse öncelikli "
         "inceleme işareti verilir. Yaklaşık faiz karşılama tek başına bu işareti üretmez. KCHOL ve SAHOL "
         "finansal faaliyetler içerdiği için rasyo eşiklerinden ayrı tutulur. Eşikler sektör bazında kalibre edilmedi.")
LEGEND = ("— &nbsp; Veri doğrulanamadı veya oran tanımsız. &nbsp; ≈ &nbsp; Faiz gideri yaklaşık ya da "
          "kısmi. Tutarlar milyon TL, dönemler mali yıl takvimine göredir.")
STYLE = """
<style>
nav{align-items:center}input,select{font:inherit;color:inherit;background:white;border:1px solid #b9cdd1;
padding:8px 10px;border-radius:6px;max-width:100%}input{width:14em}th{font-weight:600}
td a{display:inline-block;padding:3px 0}a:hover{color:#117b67}header a:hover{color:#fff}
td a+a{margin-left:10px}td a[aria-current]{color:#173641;text-decoration:none;font-weight:750}
.tiles{display:grid;gap:12px;grid-template-columns:repeat(4,1fr);margin-top:20px}
.tiles section{padding:15px 19px;margin:0}.tiles strong{font-size:29px;line-height:1.3;display:block}
.tiles small{display:block}.accent{color:#913b1e}.plain{display:flex;flex-wrap:wrap;gap:10px 24px}
blockquote{margin:6px 0 16px;padding:6px 14px;border-left:3px solid #a8cfc5;color:#415866;overflow-wrap:anywhere}
p{max-width:90ch}.linkbar a{margin-right:16px}.scroll table{margin-bottom:5px}
@media(max-width:760px){.tiles{grid-template-columns:repeat(2,1fr)}.tiles section{padding:12px}
nav label{display:grid;grid-template-columns:1fr}nav{gap:10px}td:first-child{position:sticky;left:0;background:white}}
</style>"""
FILTERS = """
<nav id="filters" style="display:none">
<label>Şirket <input type="search" id="search" placeholder="Kod veya unvan"></label>
<label>İnceleme <select id="status"><option value="">Tümü</option>
<option value="WATCHLIST">Öncelikli</option><option value="REVIEW">Diğer kayıtlar</option></select></label>
<span id="count" aria-live="polite"></span></nav>"""
SCRIPT = """
<script>
const query=document.querySelector('#search'), statusBox=document.querySelector('#status');
function fold(s){return s.toLocaleLowerCase('tr-TR').normalize('NFD').replace(/[\u0300-\u036f]/g,'').replaceAll('ı','i')}
function filter(){
 let n=0;
 for (const row of document.querySelectorAll('tr[data-name]')){
   row.hidden=(!fold(row.dataset.name).includes(fold(query.value.trim())) ||
      !!statusBox.value && row.dataset.status!==statusBox.value);
   if(!row.hidden)n++;
 }
 document.querySelector('#count').textContent=n+' şirket';
}
query.addEventListener('input',filter);statusBox.addEventListener('change',filter);
document.querySelector('#filters').style.display='flex';filter()
</script>"""


def approx(m):
    return m["interest_basis"] in ("pdf_partial","cashflow_adjustment")


def value(m,k):
    prefix = "≈ " if k.startswith("interest_") and approx(m) else ""
    return prefix+display(k,m["key_metrics_verified"][k])


def badge(m):
    if m["overall_credit_signal"]=="WATCHLIST":
        return '<span class="high">Öncelikli</span>'
    if m["company_ticker"] in FINANCE_GROUPS:
        return '<span class="normal">Grup</span>'
    return '<span class="normal">İnceleme</span>'


def pdf(m,page=1):
    return f'../data/xu050/pdf/{m["source"]["kap_disclosure_id"]}.pdf#page={page}'


def link(m,label=None,active=False):
    current = ' aria-current="page"' if active else ""
    return f'<a href="{slug(m)}.html"{current}>{label or m["period"]}</a>'


def table(headers, rows):
    head = "".join(f"<th>{s}</th>" for s in headers)
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'


def tiles(items):
    return '<div class="tiles">'+"".join(
        f'<section><strong>{val}</strong><small>{label}</small></section>' for label,val in items)+"</div>"


def summary(groups, universe):
    recent = [ms[-1] for ms in groups.values()]
    extended = len(recent) > 0 and len(next(iter(groups.values()))) == 8
    flagged = sum(m["overall_credit_signal"]=="WATCHLIST" for m in recent)
    excluded = defaultdict(list)
    for r in universe:
        if r["exclusion"]:
            excluded[r["ticker"]].append(r)
    body = tiles([("Endeks üyesi",len(groups)+len(excluded)),("Analiz edilen şirket",len(groups)),
                  ("Dönem raporu",sum(map(len,groups.values()))),("Son dönemde öncelikli",flagged)])
    if extended:
        body += ('<nav><a href="review.html">Öğretmen yorumlarını incele</a>'
                 '<a href="metrics.csv">Tüm rasyolar · CSV</a>'
                 '<a href="universe.csv">Kapsam · CSV</a></nav>')
    body += ('<h2>Son açıklanan dönem</h2><p>Şirket kodu son raporu, tarih bağlantıları ilgili dönemi açar. '
             'MAVI özel hesap döneminde ekim sonunda kapanır. Diğer şirketlerde son dönem eylül sonudur.</p>'
             '<section>'+FILTERS)
    rows = []
    for t,ms in sorted(groups.items()):
        m = ms[-1]
        cells = "".join(f"<td>{value(m,k)}</td>" for k in KEYS)
        dates = "<br>".join("".join(link(x,x["period"][2:]) for x in ms[i:i+4]) for i in range(0,len(ms),4))
        name = e(m["company_name"])
        rows.append(f'<tr data-name="{t} {name}" data-status="{m["overall_credit_signal"]}">'
                    f'<td title="{name}">{link(m,t)}</td><td>{badge(m)}</td>{cells}<td>{dates}</td></tr>')
    body += table(["Şirket","İnceleme","Cari oran","Net borç / FAVÖK","KV borç payı","Faiz karşılama","Dönemler · YY/AA"],rows)
    body += f'<p><small>{LEGEND}</small></p></section>{SCRIPT}'
    body += (f'<details><summary>Kurallar ve dönem seçimi</summary><p>{RULES}</p><p>{METHOD}</p>'
             '17 Aralık 2026 tarihli liste dört döneme uygulandı. Geçmiş endeks üyelikleri yeniden oluşturulmadı. '
             'Bu seçim geçmiş performans ölçümünde yanlılığa yol açabilir.</details>')
    body += (f'<h2>Sektöre özel inceleme · {len(excluded)} şirket</h2><section><p>Bankalar, sigorta ve GYO için '
             'genel rasyolar hesaplanmadı. Bağlantılar KAP’taki finansal bildirimleri açar. '
             'Birden çok bildirim varsa tümü listelenir.</p>')
    rows = []
    for t,rs in sorted(excluded.items()):
        cols = ""
        for r in rs:
            links = "".join(f'<a href="{KAP}{d["id"]}">{d["id"]}</a>' for d in r["disclosures"])
            cols += f"<td>{links}</td>"
        rows.append(f'<tr><td title="{e(r["name"])}">{t}</td><td>{rs[0]["exclusion"]}</td>{cols}</tr>')
    headers = [r["end"][:7].replace("-","/") for r in next(iter(excluded.values()))]
    body += table(["Şirket","Sektör",*headers],rows)
    body += ('</section><nav><a href="metrics.csv">Rasyolar · CSV</a><a href="universe.csv">Tüm bildirimler · CSV</a>'
             '<a href="../data/xu050/endeksler.pdf#page=4">Endeks listesi · PDF</a>'
             f'<a href="{INDEX_URL}">KAP Endeksler</a><a href="../BIST50.md">Yöntem</a></nav>')
    if extended:
        body = body.replace("liste dört döneme","liste sekiz döneme").replace("../BIST50.md","../BIST50_8Q.md")
    count = "Sekiz" if extended else "Dört"
    return layout("BIST 50 · Kredi incelemesi",f"17 Aralık 2026 tarihli şirket listesi · {count} mali dönem · KAP",STYLE+body)


def detail(m, group):
    src = m["source"]
    title = m["company_ticker"]+" · "+m["period"]
    name = slug(m)
    body = '<nav>'+"".join(link(x,active=x==m) for x in group)+'</nav>'
    if len(group)==8:
        body += f'<nav><a href="review.html#{name}">Bu dönemin öğretmen yorumuna git</a></nav>'
    body += tiles([(METRICS[k],value(m,k)) for k in KEYS])
    body += (f'<section>{badge(m)} <small>Analist değerlendirmesi gerekir</small>'
             f'<p>{e(m["credit_committee_summary"])}</p><p>{e(audit(m))} · {e(src["consolidation"])} · '
             f'KAP {src["kap_disclosure_id"]} · {src["published_at"][:10]}</p>'
             f'<nav><a href="{src["url"]}">KAP bildirimi</a><a href="{pdf(m)}">Yerel PDF</a>'
             f'<a href="{src["pdf_url"]}">KAP eki</a><a href="{name}.json">JSON</a>'
             f'<a href="{name}.md">Markdown</a></nav>')
    if src["superseded_ids"]:
        body += '<p>Düzeltilmiş bildirim kullanıldı. Önceki sürüm '+", ".join(
            f'<a href="{KAP}{uid}">{uid}</a>' for uid in src["superseded_ids"])+'</p>'
    body += '</section><div class="grid"><section><h2>Göstergeler</h2>'
    body += table(["Gösterge","Değer"],[f"<tr><td>{label}</td><td>{value(m,k)}</td></tr>" for k,label in METRICS.items()])
    body += f'<small>{LEGEND}</small><p>Faiz kaynağı · {INTEREST[m["interest_basis"]]}</p>'
    if m["key_metrics_verified"]["fx_after_additional_hedges_try_m"] is not None:
        body += '<small>¹ '+e(FX_TEXT[m["company_ticker"]])+'</small>'
    body += '</section><section><h2>Bulgular ve dayanaklar</h2>'
    if not m["red_flags"]:
        body += '<p>Bu dönemde otomatik uyarı üretilmedi.</p>'
    for f in m["red_flags"]:
        url = pdf(m,f["pdf_page"]) if f["pdf_page"] else src["url"]
        severity = "Yüksek" if f["severity"]=="HIGH" else "Orta"
        body += (f'<p><b>{severity}</b> · {e(f["finding"])}</p><blockquote>'
                 f'<a href="{url}">{e(f["footnote_ref"])}</a><br>{e(f["evidence_quote"])}</blockquote>')
    for label,items in [("Olumlu etkenler",m["positive_factors"]),("İnceleme notları",m["limitations"])]:
        if items:
            body += f'<h3>{label}</h3><ul>'+"".join(f"<li>{e(s)}</li>" for s in items)+"</ul>"
    body += ('</section></div><h2>Dipnotlar ve denetim</h2><p>Başlıklar kaynak metinde bulunan aday satırları gösterir. '
             'Eksik eşleşme, risk bulunmadığı anlamına gelmez.</p>')
    for k,label in TOPICS.items():
        item = m["notes"].get(k)
        if k=="emphasis" and not item:
            continue
        excerpt = (src["audit"] or {}).get("excerpt") if k=="audit" else None
        if not item and not excerpt:
            status = audit(m) if k=="audit" else "Metinde eşleşme bulunamadı"
            body += f'<section><b>{label}</b> · {e(status)}</section>'
            continue
        ref = foot(item) if item else "KAP"
        body += f'<details><summary>{label} · {e(ref)}</summary>'
        if excerpt:
            body += f'<p><a href="{src["url"]}">KAP denetçi görüşü</a></p><blockquote>{e(excerpt)}</blockquote>'
        if item:
            heading = "Katsayı "+item["coefficient"]+" · " if item.get("coefficient") else ""
            body += f'<p>{heading}<a href="{pdf(m,item["page"])}">Sayfayı aç</a></p><pre>{e(chr(10).join(item["rows"]))}</pre>'
        body += '</details>'
    body += f'<details><summary>Hesap girdileri · {e(src["unit"])}</summary>'
    rows = [f'<tr><td>{e(f["title"])}</td><td>{e(f["raw"])}</td><td>{e(f.get("prior_ytd",{}).get("raw",""))}</td></tr>'
            for f in m["kap_facts"].values()]
    body += table(["KAP kalemi","Cari","Önceki ara dönem"],rows)
    for k,f in m["pdf_facts"].items():
        if not k.startswith("statement_"):
            body += f'<p><a href="{pdf(m,f["page"])}">PDF s. {f["page"]}</a> · {e(k)} · {e(f["raw"])}</p><pre>{e(" ".join(f["rows"]))}</pre>'
    body += f'<p>{METHOD}</p><p>{RULES}</p>'
    if m["prior_year_source"]:
        body += f'<a href="{m["prior_year_source"]}">Önceki yıl sonu bildirimi</a>'
    body += "</details>"
    return layout(title,e(m["company_name"]),STYLE+body,True)


def markdown(m):
    src = m["source"]
    out = [f'# {m["company_ticker"]} · {m["period"]}',"",m["company_name"],"",
           f'[KAP {src["kap_disclosure_id"]}]({src["url"]}) · [PDF]({src["pdf_url"]})',
           "",m["credit_committee_summary"],"",audit(m),"",DISCLAIMER,"","## Göstergeler","",
           "Tutarlar milyon TL. ≈ yaklaşık veya kısmi hesaplamayı gösterir.",
           "Faiz kaynağı · "+INTEREST[m["interest_basis"]],"","| Gösterge | Değer |","| --- | ---: |"]
    out += [f'| {label} | {value(m,k)} |' for k,label in METRICS.items()]
    out += ["","## Bulgular ve sınırlamalar",""]
    for f in m["red_flags"]:
        url = pdf(m,f["pdf_page"]) if f["pdf_page"] else src["url"]
        out += [f'- {f["finding"]} [{f["footnote_ref"]}]({url})',"","> "+f["evidence_quote"],""]
    out += ["- "+s for s in m["positive_factors"]+m["limitations"]]
    out += ["","## Hesap girdileri · "+src["unit"],"",METHOD,"",
            "| KAP kalemi | Cari | Önceki ara dönem |","| --- | ---: | ---: |"]
    out += [f'| {f["title"]} | {f["raw"]} | {f.get("prior_ytd",{}).get("raw","")} |' for f in m["kap_facts"].values()]
    if m["prior_year_source"]:
        out += ["",f'[Önceki yıl sonu]({m["prior_year_source"]})']
    out += ["","## PDF kanıtları",""]
    for key,item in m["pdf_facts"].items():
        if not key.startswith("statement_"):
            out += [f'- {key} · {item["raw"]} · [{foot(item)}]({pdf(m,item["page"])})']
    for key,label in TOPICS.items():
        item = m["notes"].get(key)
        if not item and key=="emphasis":
            continue
        out += ["","### "+label,""]
        if key=="audit":
            out += [(src["audit"] or {}).get("excerpt",audit(m)),""]
        if item:
            out += [f'[{foot(item)}]({pdf(m,item["page"])})',"","| Satır | Kaynak metin |","| ---: | --- |"]
            for i,line in enumerate(item["rows"],item["start_line"]):
                out.append(f"| {i} | "+e(line).replace("|",r"\|")+" |")
        else:
            out.append("PDF metninde eşleşme bulunamadı.")
    return "\n".join(out)+"\n"


def csv_data(header,rows):
    stream = StringIO(newline="")
    writer = csv.writer(stream,delimiter=";")
    writer.writerow(header)
    for row in rows:
        writer.writerow([str(x).replace(".",",") if isinstance(x,float) else x for x in row])
    return "\ufeff"+stream.getvalue()


def dump(obj):
    return json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False)+"\n"


def outputs(memos,universe):
    groups = defaultdict(list)
    files = {}
    for m in memos:
        groups[m["company_ticker"]].append(m)
    for m in memos:
        name = slug(m)
        files[name+".json"] = dump(m)
        files[name+".md"] = markdown(m)
        files[name+".html"] = detail(m,groups[m["company_ticker"]])
    files["metrics.csv"] = csv_data(
        ["company_ticker","period_end","signal","interest_basis","audit","kap_url",*METRICS],
        ([m["company_ticker"],m["period_end"],m["overall_credit_signal"],m["interest_basis"],audit(m),
          m["source"]["url"],*[m["key_metrics_verified"][k] for k in METRICS]] for m in memos))
    files["universe.csv"] = csv_data(
        ["ticker","name","period_end","exclusion","selected_id","disclosures","listing_url"],
        ([r["ticker"],r["name"],r["end"],r["exclusion"],r["disclosures"][0]["id"] if not r["exclusion"] else "",
          " ".join(KAP+d["id"] for d in r["disclosures"]),r["listing_url"]] for r in universe))
    files["memo.schema.json"] = dump(XU_SCHEMA)
    files["index.html"] = summary(groups,universe)
    return files
