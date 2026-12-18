"""Offline index of the training comments and their source cells."""
from collections import Counter
from html import escape
import json

from ..kap import KAP, sha
from ..render import layout
from ..xu_render import STYLE, table, tiles
from ..xu_teacher import TOPIC
from .catalog import save
from .dataset import DEST
from .process import OUT


ORIGINS = {"history":"Yeni etiketler", "new":"V2a öncesi yeni şirketler",
           "revision":"Düzeltilen pilot", "pilot":"İlk pilot"}

FILTER = """
<style>
.filters label{display:grid;gap:4px;font-size:14px;color:#38525d}
.filters input,.filters select{min-height:40px}
.filters{gap:12px;align-items:end}
.labels{max-height:66vh;overflow:auto}
.labels th{position:sticky;top:0;background:#edf5f4;z-index:2}
.labels th,.labels td{text-align:left;vertical-align:top}
.labels td{white-space:normal;font-size:15px;min-width:125px}
.labels td:nth-child(3){width:44%;min-width:300px}
.labels td:nth-child(4){min-width:225px;overflow-wrap:anywhere}
.labels small{color:#4a636e;display:block} .labels blockquote{margin:6px 0;padding:3px 9px}
#count{color:#126b57;font-weight:600;margin:14px 0 6px}
</style>
"""

SCRIPT = """
<script>
const byId=id=>document.getElementById(id);
const fold=s=>s.toLowerCase().normalize('NFD').replace(/[\\u0300-\\u036f]/g,'').replaceAll('ı','i');
const records=Array.from(document.querySelectorAll('tr[data-id]'),row=>[row,fold(row.textContent)]);
function showLabels(){
  const q=fold(byId('search').value.trim()), src=byId('origin').value,
        topic=byId('topic').value, period=byId('period').value;
  let count=0;
  for(const [row,text] of records){
    const d=row.dataset;
    row.hidden=!!((src&&src!==d.source)||(topic&&topic!==d.topic)||
                  (period&&period!==d.period)||(q&&!text.includes(q)));
    if(!row.hidden)count++;
  }
  byId('count').textContent=count+' / '+records.length+' kayıt';
  byId('results').scrollTop=0;
}
for(const name of ['search','origin','topic','period'])byId(name).addEventListener('input',showLabels);
showLabels();
</script>"""


def dropdown(name, title, pairs):
    items="".join(f'<option value="{escape(k)}">{escape(label)}</option>' for k,label in pairs)
    return f'<label>{title}<select id="{name}"><option value="">Tümü</option>{items}</select></label>'


def publish_labels(audit):
    def records(name):
        raw=(DEST/name).read_bytes()
        if sha(raw)!=audit["sha256"][name]:
            raise ValueError("Etiket dosyası değişti " + name)
        for line in raw.splitlines():
            yield json.loads(line)

    labels={r["id"]:r for r in records("labels.jsonl")}
    if len(labels)!=audit["labelled_train"]:
        raise ValueError("Etiket sayısı uyuşmuyor")
    rows=[]
    tickers=set()
    periods=set()
    topics=Counter()
    for r in records("train_draft.jsonl"):
        uid,ticker,period=r["id"],r["ticker"],r["period"]
        note=labels.pop(uid)
        code,src=note["topic"],note["source"]
        answer=json.loads(r["messages"][2]["content"])
        if not uid.isdecimal() or answer!={"odak":code,"yorum":note["comment"]}:
            raise ValueError("Etiket ve eğitim yanıtı eşleşmedi")
        tickers.add(ticker)
        periods.add(period)
        topics[code]+=1
        line=(f'<tr data-id="{uid}" data-topic="{code}" data-period="{escape(period)}" data-source="{src}">'
              f'<td><strong>{escape(ticker)}</strong><br>{escape(period)}<small><a href="{uid}.json">Hesaplar</a></small></td>'
              f'<td>{escape(TOPIC[code][1])}<small>{ORIGINS[src]}</small></td>'
              f'<td>{escape(note["comment"])}</td>'
              f'<td><a href="{KAP}{uid}" target="_blank" rel="noopener">KAP {uid}</a>'
              f'<small>{escape(note["footnote_ref"])}</small><blockquote>{escape(note["evidence_quote"])}</blockquote></td></tr>')
        rows.append((ticker,period,line))
    if labels or topics!=audit["topics"]:
        raise ValueError("Etiket paketinde eksik satır var")
    rows.sort(key=lambda item:item[1],reverse=True)
    rows.sort(key=lambda item:item[0])
    controls=('<nav class="filters"><label>Arama<input type="search" id="search" placeholder="Şirket, KAP no, yorum"></label>'
              +dropdown("origin","Etiket grubu",[(k,f'{v} ({audit["sources"][k]})') for k,v in ORIGINS.items() if k in audit["sources"]])
              +dropdown("topic","Konu",[(k,f'{TOPIC[k][1]} ({v})') for k,v in topics.most_common()])
              +dropdown("period","Mali dönem",[(p,p) for p in sorted(periods,reverse=True)])+'</nav>')
    cards=tiles([("Eğitim şirketi",len(tickers)),("Taslak etiket",len(rows)),
                 ("Yeni etiket",audit["sources"].get("history",0)),("Uzman onayı",audit["human_approved"])])
    page=(STYLE+FILTER+cards+'<section><h2>Kaynağa bağlı inceleme notları</h2>'
          '<p>Yalnızca eğitim kayıtları gösteriliyor. Alıntılar bildirimin kendi birimindedir. '
          'Yeni etiketler V2a eğitiminden sonra hazırlandı. Tüm yorumlar analist incelemesi bekliyor.</p>'
          +controls+f'<p id="count" aria-live="polite">{len(rows)} kayıt</p><div id="results" class="labels">'
          +table(["Şirket","Konu","Taslak yorum","Kaynak ve alıntı"],[row[2] for row in rows])
          +'</div></section>'+SCRIPT)
    save(OUT/"etiketler.html",layout("BIST 500 · Eğitim etiketleri","KAP bildirimleri ve dayanak satırları",page,back=True).encode())
