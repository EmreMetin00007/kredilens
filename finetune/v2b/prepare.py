"""Freeze the full labeled V2b batch while retaining the exact V2a holdouts."""
from collections import Counter
import base64
import gzip
import json
from pathlib import Path

from finetune.xu500_prepare import HERE, snapshot as v2a_snapshot
from kredilens.kap import sha
from kredilens.xu500.catalog import encode
from kredilens.xu500.dataset import DEST, labels, make_entry
from kredilens.xu500.lock import load
from kredilens.xu500.process import report_path

SRC = Path(__file__).resolve().parent
TARGET = HERE / "KrediLens_BIST500_V2b_Colab.ipynb"
TRAIN_SHA = "01f5a464ed987d0816d35be54f40c9cae3b7bddfc5cf3cb06bcfb7a2c57a70b7"


def snapshot():
    files = v2a_snapshot()
    audit = json.loads(files["audit.json"])
    assert audit == json.loads((HERE/"xu500_v2a/audit.json").read_bytes())
    previous = json.loads((HERE/"xu500_v2a/status.json").read_bytes())
    assert previous["state"]=="complete" and previous["steps"]==45
    manifest = json.loads((DEST/"manifest.json").read_bytes())
    assert manifest["pending_train"]==manifest["quarantine"]==manifest["human_approved"]==0
    raw = (DEST/"train_draft.jsonl").read_bytes()
    assert sha(raw)==TRAIN_SHA==manifest["sha256"]["train_draft.jsonl"]
    files["train.jsonl"]=raw.decode()
    by_id = labels()
    members = {m["ticker"]:m for m in load()["members"]}
    seen, prompts, replies, groups = set(), set(), {}, {}
    sources = Counter()
    for split in ("test","validation","train"):
        rows = [json.loads(line) for line in files[split+".jsonl"].encode().splitlines()]
        for r in rows:
            uid = r["id"]
            m = members[r["ticker"]]
            assert m["split"]==split and groups.setdefault(m["group"],split)==split
            msgs = r["messages"]
            assert [msg["role"] for msg in msgs]==["system","user"]+([] if split=="test" else ["assistant"])
            assert uid not in seen and msgs[1]["content"] not in prompts
            seen.add(uid)
            prompts.add(msgs[1]["content"])
            if split=="train":
                if make_entry(json.loads(report_path(uid).read_bytes()),by_id)[0]!=r:
                    raise ValueError("Kaynakla tutarsız kayıt " + uid)
                sources[by_id[uid][2]]+=1
            if split!="test":
                reply=json.loads(msgs[-1]["content"])["yorum"]
                assert reply not in msgs[1]["content"] and replies.setdefault(reply,split)==split
        audit["splits"][split]=dict(rows=len(rows),companies=len({r["ticker"] for r in rows}))
    assert sources==manifest["sources"]==dict(history=1979, new=341, revision=6, pilot=258)
    audit["parent_archive_sha256"]=previous["archive_sha256"]
    audit["sources"]=sources
    audit["sha256"]["train.jsonl"]=TRAIN_SHA
    files["audit.json"]=encode(audit).decode()
    return files


def notebook():
    files = snapshot()
    for name in ("train.py","evaluate.py"):
        files[name] = (SRC/name).read_text(encoding="utf8")
        compile(files[name],name,"exec")
    setup = (SRC/"setup.py").read_text(encoding="utf8")
    audit = json.loads(files["audit.json"])
    for k in ("base","revision","parent_archive_sha256"):
        assert audit[k] in setup
    data = encode(files)
    packed = base64.b64encode(gzip.compress(data,compresslevel=9,mtime=0)).decode()
    chunks = [packed[i:i+410000] for i in range(0,len(packed),410000)]
    parts = [(f"part{i}", ("parts = {}\n" if i==0 else "") + f"parts[{i}] = {chunk!r}\nprint('Paket {i+1}/{len(chunks)}')")
             for i,chunk in enumerate(chunks)]
    unpack = f"""# Sabit veri ve betikleri doğrula
import gzip, base64
packed = ''.join(parts[i] for i in range({len(chunks)}))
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
    intro = ("# KrediLens · BIST 500 · V2b\n\nV2a adaptöründen devam eğitimi. Colab GPU ve Drive bağlantısı gerekir. "
             "V2a arşivi yalnız okunur. Çıktılar Drive içinde KrediLens/XU500 dizinine yazılır. "
             "Taslak yorumlar uzman onayı almadı. Bu çalışma kredi kararı üretmez.")
    launcher = (SRC/"launch.py").read_text(encoding="utf8")
    status = """# Güncel eğitim ve test günlüğü
print("Süreç",xu_job.poll())
print((RUN/'job.log').read_text()[-1200:])"""
    cells = [dict(id="intro",cell_type="markdown",metadata={},source=intro.splitlines(True))]
    for name,source in [("setup",setup), *parts, ("bundle",unpack),("train",launcher),("status",status)]:
        compile(source,name,"exec")
        cells.append(dict(id=name,cell_type="code",metadata={},outputs=[],execution_count=None,source=source.splitlines(True)))
    doc = dict(nbformat=4, nbformat_minor=5, cells=cells,
               metadata=dict(accelerator="GPU",kernelspec=dict(display_name="Python 3",name="python3",language="python")))
    TARGET.write_bytes(encode(doc))
    print(TARGET,len(chunks),len(packed),sha(data)[:16],audit["splits"],audit["sources"])


if __name__=="__main__":
    notebook()
