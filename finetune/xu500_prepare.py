"""Build a reproducible Colab-only continuation snapshot. Model weights stay on Colab."""
from collections import Counter
import base64
import gzip
import json
from pathlib import Path

from kredilens.kap import sha
from kredilens.xu500.catalog import encode
from kredilens.xu500.dataset import DEST, labels, make_entry
from kredilens.xu500.lock import load, LOCK
from kredilens.xu500.process import report_path

HERE = Path(__file__).resolve().parent
TARGET = HERE / "KrediLens_BIST500_V2a_Colab.ipynb"


def snapshot():
    manifest = json.loads((DEST/"manifest.json").read_bytes())
    assert manifest["catalog_sha256"] == sha(LOCK.read_bytes())
    for name, checksum in manifest["sha256"].items():
        if sha((DEST/name).read_bytes()) != checksum:
            raise ValueError("Paket özeti değişti " + name)
    members = {m["ticker"]:m for m in load()["members"]}
    raw = [json.loads(line) for line in (DEST/"train_draft.jsonl").read_bytes().splitlines()]
    by_id = labels()
    # Preserve coverage of less common pilot topics. Use a fixed selection independent of results.
    old = [r for r in raw if by_id[r["id"]][2] == "pilot"]
    replay = []
    for k in "HAXTQPCFIRDON":
        pool = [r for r in old if by_id[r["id"]][0] == k]
        replay.append(min(pool,key=lambda r:sha(("v2a/"+r["id"]).encode()))["id"])
    records = {"train":[], "validation":[], "test":[]}
    selected = Counter()
    for r in raw:
        uid = r["id"]
        tag = by_id[uid][2]
        # V2a predates the historical annotation batch. Rebuild its exact original inputs.
        if tag == "history" or (tag == "pilot" and uid not in replay):
            continue
        m = json.loads(report_path(uid).read_bytes())
        if make_entry(m,by_id)[0] != r:
            raise ValueError("Kaynağa uymayan eğitim satırı " + uid)
        selected[tag] += 1
        records["train"].append(r)
    reserved = [json.loads(x) for x in (DEST/"reserved.jsonl").read_bytes().splitlines()]
    eligible = {}
    for r in reserved:
        if r["split"] not in ("validation","test"):
            continue
        t = r["ticker"]
        if t not in eligible or r["period"]>eligible[t]["period"]:
            eligible[t] = r
    refs = {r["id"]:r for r in eligible.values()}
    for line in (HERE/"xu500_holdout.tsv").read_text(encoding="utf8").splitlines():
        uid, k, *texts = line.split("\t")
        ref = refs.pop(uid)
        m = json.loads(report_path(uid).read_bytes())
        if ref["split"]=="validation" and len(texts)==1:
            row,_ = make_entry(m,{uid:(k,texts[0],"validation")})
        elif ref["split"]=="test" and not texts:
            row,_ = make_entry(m,{})
            row["expected"] = k
            assert k in row["candidates"]
        else:
            raise ValueError("Değerlendirme yanıtı yanlış bölümde " + uid)
        assert row["ticker"]==ref["ticker"] and row["period"]==ref["period"]
        records[ref["split"]].append(row)
    assert not refs and selected=={"new":341,"revision":6,"pilot":13}
    used, groups, questions, replies = set(), {}, set(), set()
    files, summary = {}, {}
    for split, rows in records.items():
        for r in rows:
            t, uid = r["ticker"], r["id"]
            m = members[t]
            assert m["split"]==split and (split=="train" or not m["pilot"])
            assert groups.setdefault(m["group"],split)==split
            assert uid not in used
            used.add(uid)
            q = r["messages"][1]["content"]
            assert q not in questions
            questions.add(q)
            if split!="test":
                reply=json.loads(r["messages"][2]["content"])["yorum"]
                assert reply not in replies
                replies.add(reply)
        files[split+".jsonl"] = b"".join(encode(r) for r in rows).decode()
        summary[split] = dict(rows=len(rows),companies=len(set(r["ticker"] for r in rows)))
    pilot = json.loads((HERE/"colab_attempt_01.json").read_bytes())
    metrics = json.loads((HERE/"pilot_01/metrics.json").read_bytes())
    assert pilot["completed_run_verified"] and pilot["base"]==metrics["base"]
    assert pilot["files"]["metrics.json"]==sha((HERE/"pilot_01/metrics.json").read_bytes())
    audit = dict(status="draft",human_approved=0,base=pilot["base"],revision=metrics["revision"],
                 parent_archive_sha256=pilot["archive_sha256"],sources=selected,
                 splits=summary, catalog_sha256=manifest["catalog_sha256"],
                 sha256={k:sha(v.encode()) for k,v in files.items()})
    files["audit.json"] = encode(audit).decode()
    return files


def notebook():
    files = snapshot()
    for name in ("xu500_train.py","xu500_eval.py"):
        files[name] = (HERE/name).read_text(encoding="utf8")
    setup = (HERE/"xu500_setup.py").read_text(encoding="utf8")
    audit = json.loads(files["audit.json"])
    for k in ("base","revision","parent_archive_sha256"):
        assert audit[k] in setup
    data = encode(files)
    packed = base64.b64encode(gzip.compress(data,compresslevel=9,mtime=0)).decode()
    unpack = f"""# Sabit veri ve betikleri doğrula
import gzip, base64
packed = {packed!r}
data = gzip.decompress(base64.b64decode(packed,validate=True))
assert hashlib.sha256(data).hexdigest() == '{sha(data)}'
RUN = WORK/'{sha(data)[:16]}'
RUN.mkdir(exist_ok=True)
for name,content in json.loads(data).items():
    assert Path(name).name == name
    dest = RUN/name
    if not dest.exists():
        dest.write_text(content, encoding='utf8')
    assert file_sha(dest)==hashlib.sha256(content.encode()).hexdigest()
print(RUN,json.loads((RUN/'audit.json').read_bytes())['splits'])"""
    intro = ("# KrediLens · BIST 500 · V2a\n\nV1 adaptöründen devam eğitimi. Colab GPU ve Drive bağlantısı gerekir. "
             "V1 arşivi yalnız okunur. Çıktılar Drive içinde KrediLens/XU500 dizinine yazılır. "
             "Taslak yorumlar uzman onayı almadı. Bu çalışma kredi kararı üretmez.")
    launcher = (HERE/"xu500_launch.py").read_text(encoding="utf8")
    status = """# Güncel eğitim ve test günlüğü
print("Süreç",xu_job.poll())
print((RUN/'job.log').read_text()[-1200:])"""
    cells = [dict(id="intro",cell_type="markdown",metadata={},source=intro.splitlines(True))]
    for name,source in [("setup",setup),("bundle",unpack),("train",launcher),("status",status)]:
        compile(source,name,"exec")
        cells.append(dict(id=name,cell_type="code",metadata={},outputs=[],execution_count=None,source=source.splitlines(True)))
    doc = dict(nbformat=4, nbformat_minor=5, cells=cells,
               metadata=dict(accelerator="GPU",kernelspec=dict(display_name="Python 3",name="python3",language="python")))
    TARGET.write_bytes(encode(doc))
    print(TARGET, len(packed),sha(data)[:16],audit["splits"],audit["sources"])


if __name__=="__main__":
    notebook()
