"""Local progress report. No remote scripts or tracking."""
from collections import Counter, defaultdict
from datetime import datetime
from html import escape
import json

from ..kap import IST, ROOT
from ..render import layout
from ..xu_render import STYLE, table, tiles
from .catalog import HOME, INDEX_URL, save
from .dataset import DEST
from .fetch import CACHE, FAILED, uid_of
from .label_page import publish_labels
from .lock import load
from .process import OUT, REVIEW

PARTS={"train":"Eğitim","validation":"Doğrulama","test":"Yeni test",
       "legacy_eval":"İlk pilot değerlendirmesi","excluded":"Kapsam dışı"}


def training_status(version="V2a"):
    folder=ROOT/"finetune"/("xu500_"+version.lower())
    if not (folder/"status.json").exists():
        return ""
    status=json.loads((folder/"status.json").read_bytes())
    done,total=int(status["steps"]),int(status["total"])
    observed=datetime.fromisoformat(status["observed"]).astimezone(IST).strftime("%d.%m.%Y %H:%M:%S")
    if status["state"]=="complete":
        phase="Eğitim ve test tamamlandı"
    elif status["state"]=="error":
        phase="Colab işlemi durdu"
    elif done==total:
        phase="Son doğrulama ve test"
    elif done==0:
        phase="Eğitim hazırlığı"
    else:
        phase="Son kontrolde eğitim sürüyordu"
    saved="Drive’da devam kaydı var." if status["checkpoint"] else "İlk devam kaydı bekleniyor."
    report=('<a href="../finetune/xu500_v2a/index.html">V1 ve V2a sonuçlarını karşılaştır</a>'
            if (folder/"index.html").is_file() else "")
    description="V1 adaptöründen devam · 328 şirketten 360 taslak eğitim örneği"
    if version=="V2b":
        description="V2a adaptöründen devam · 346 şirket · 1.979 yeni ve 605 önceki taslak örnek"
        if status["checkpoint"]:
            saved=f'Drive’daki son devam kaydı {int(status["checkpoint_step"])}. adımda alındı.'
        report=""
        if status.get("archive_sha256"):
            saved+=" V2b adaptörü Drive’a ayrı kaydedildi."
        if status["state"]=="complete" and (folder/"test.json").is_file():
            test=json.loads((folder/"test.json").read_bytes())
            scores=" · ".join(f'{v} {int(test[v.lower()]["correct"])}/{int(test["n"])}'
                              for v in ("V1","V2a","V2b"))
            report=f'<br>Taslak referansla konu eşleşmesi · {scores}. Uzman onayı bekleniyor.'
    percent=f"{100*done/total:.1f}".replace(".",",")
    return (f'<section><h2>Colab · {escape(version)} · {phase}</h2>'
            f'<p><b>{done} / {total} adım · %{percent}</b> · {escape(status["gpu"])}</p>'
            f'<progress aria-label="Eğitim" value="{done}" max="{total}"></progress>'
            f'<p>{description} · '
            '31 doğrulama şirketi · 28 test şirketi</p>'
            f'<p class="small">Son Colab kontrolü {observed} (İstanbul). {saved} '
            f'Son kaydı görmek için sayfayı yenileyin. {report}</p></section>')


def publish(catalog,state, *, refresh_labels=True):
    cached={p.stem for p in CACHE.glob("*.json")}
    accepted={p.stem for p in OUT.glob("*.json")}
    rejected={p.stem for p in REVIEW.glob("*.json")}
    failed={p.stem for p in FAILED.glob("*.json")}
    rows=catalog["records"]
    groups=defaultdict(list)
    for r in rows:
        groups[r["ticker"]].append(r)
    counts=Counter(r["status"] for r in rows)
    planned=counts["selected"]
    n=len(cached)
    audit=json.loads((DEST/"manifest.json").read_bytes()) if (DEST/"manifest.json").exists() else {}
    draft=audit.get("labelled_train",0)
    label_link=""
    if draft and state["state"]=="pass_complete":
        if refresh_labels or not (OUT/"etiketler.html").is_file():
            publish_labels(audit)
        label_link='<a href="etiketler.html">Etiketleri ve alıntıları incele</a> · '
    selected=Counter()
    summary=Counter()
    table_rows=[]
    for m in sorted(catalog["members"],key=lambda m:m["ticker"]):
        ticker=m["ticker"]
        entries=groups[ticker]
        valid=[r for r in entries if r["status"] in ("pilot","selected")]
        documents=[uid_of(r) for r in valid]
        seen=[uid for uid in documents if uid in accepted]
        part=m["split"]
        selected[part]+=len(valid)
        summary[part]+=len(seen)
        issues=[]
        links=[]
        for r in entries:
            if r["status"]=="excluded":
                continue
            if r["status"] in ("ambiguous","missing"):
                issues.append("Sürüm belirsiz" if r["status"]=="ambiguous" else "Bulunamadı")
                continue
            uid=uid_of(r)
            if uid in accepted:
                url=f"{uid}.json"
            else:
                url=r["url"]
                if uid in rejected or uid in failed:
                    issues.append("İnceleme")
            links.append(f'<a title="KAP {uid}" href="{url}">{r["year"]%100}Ç{r["quarter"]}</a>')
        status=m["exclusion"] or " · ".join(f"{k} ({v})" for k,v in Counter(issues).items()) or "—"
        table_rows.append(f'<tr data-part="{part}"><td title="{escape(m["name"])}"><b>{ticker}</b></td>'
                          f'<td>{PARTS[part]}</td><td>{len(valid)}</td><td>{len(seen)}</td><td>{status}</td>'
                          f'<td>{" ".join(links)}</td></tr>')
    title={"running":"Veri toplama sürüyor","pass_complete":"İndirme turu tamamlandı",
           "paused":"Duraklatıldı","interrupted":"İşlem kesildi"}.get(state["state"],"Durum kaydı")
    stamp=datetime.now(IST).strftime("%d.%m.%Y %H:%M")
    cards=tiles([("Yeni belge çifti",f"{n} / {planned}"),("İnceleme girdisi · pilot dahil",len(accepted)),
                 ("Öğretmen taslağı",draft),("Uzman onayı",audit.get("human_approved",0))])
    breakdown=[f'<tr><td>{PARTS[p]}</td><td>{sum(m["split"]==p for m in catalog["members"])}</td>'
               f'<td>{selected[p]}</td><td>{summary[p]}</td></tr>' for p in PARTS]
    source_count=counts["pilot"]+counts["selected"]
    style="""<style>
    progress{accent-color:#007669;width:100%;height:16px}.toolbar{display:flex;gap:10px;flex-wrap:wrap}
    .toolbar input,.toolbar select{flex:1;min-width:185px}.longlist{max-height:65vh;overflow:auto}
    .longlist th{position:sticky;top:0;background:#f4f9f9}
    .longlist td:last-child{text-align:left}.longlist td a{font-size:13px}
    .longlist td a+a{margin-left:5px} .small{font-size:14px;color:#475c69}
    </style>"""
    script="""<script>
    const box=document.querySelector("#symbol"),group=document.querySelector("#split");
    function show(){
      const text=box.value.toUpperCase().trim();let count=0;
      for (const row of document.querySelectorAll('tr[data-part]')){
        row.hidden=!!((group.value&&row.dataset.part!==group.value)||!row.cells[0].textContent.toUpperCase().includes(text));
        if(!row.hidden)count++;
      }
      document.querySelector('#result').textContent=count+' şirket';
    }
    box.addEventListener('input',show);group.addEventListener('change',show);
    </script>"""
    body=(STYLE+style+cards+training_status("V2b")+training_status()+f'<section><h2>{title}</h2><progress value="{n}" max="{planned}"></progress>'
          f'<p>Yeni mali tablo ve PDF çiftlerinin %{100*n/planned:.1f} kadarı indirildi. '
          f'İncelemeye ayrılan {len(rejected-accepted)} dönem ve indirilemeyen {len(failed-cached)} ek var. '
          'Güncel sayılar için sayfayı yenileyin.</p>'
          f'<p class="small">KAP kesimi {catalog["as_of"]} · {source_count} tekil bildirim · '
          f'{counts["missing"]} dönemde kayıt yok · {counts["ambiguous"]} belirsiz sürüm. '
          f'<a href="{INDEX_URL}">KAP endeks listesi</a> · <a href="../data/xu500/progress.json">İşlem kaydı</a></p></section>'
          '<section><h2>Şirket bazlı ayrım</h2>'+table(["Bölüm","Şirket","Seçili dönem","Belge kontrolü geçti"],breakdown)+
          '<p>Belge kontrolü, kaynak eşleşmesi ve hesap tutarlılığını kapsar. Eğitim için her şirket dönemine ayrıca bir yorum gerekir. '
          'Eski değerlendirme şirketleri yeni eğitime girmiyor. Yeni test örnekleri ayrı tutuluyor.</p>'
          f'<p>Son etiket paketinde {audit.get("pending_train",0)} eğitim örneği yorum bekliyor. '
          f'{audit.get("quarantine",0)} örnek ek denetime ayrıldı. '
          f'{label_link}<a href="../dataset_xu500/manifest.json">Paket özeti</a> · '
          '<a href="../finetune/pilot_01.html">İlk modelin test raporu</a></p></section>'
          '<section><h2>Şirketler ve dönemler</h2><div class="toolbar">'
          '<input id="symbol" placeholder="Şirket kodu ara" aria-label="Şirket kodu">'
          '<select id="split" aria-label="Veri bölümü"><option value="">Tüm bölümler</option>'+
          ''.join(f'<option value="{k}">{v}</option>' for k,v in PARTS.items())+
          '</select><span id="result">500 şirket</span></div>'
          '<p class="small">Dönemler KAP mali yıl ve çeyrek etiketleridir. Bağlantılar kontrolü biten kayıtlar için yerel JSON dosyasını, diğerleri için KAP bildirimini açar.</p>'
          '<div class="longlist">'+table(["Şirket","Bölüm","Seçili","Kontrol","Açıklama","Dönem"],table_rows)+'</div></section>'+script)
    page=layout("BIST 500 · Veri hazırlığı",f"17 Aralık 2026 endeks listesi · Son güncelleme {stamp} (İstanbul)",body)
    save(OUT/"index.html",page.encode())


if __name__=="__main__":
    publish(load(),json.loads((HOME/"progress.json").read_bytes()))
