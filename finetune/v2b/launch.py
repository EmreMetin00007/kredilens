# Eğitim ve karşılaştırmayı tek bir Colab süreciyle çalıştır
assert xu_fetch.wait()==0, (WORK/'fetch.log').read_text()[-700:]
assert file_sha(source)==PARENT_SHA
runner = r"""
import fcntl, hashlib, json, os, shutil, subprocess, sys, zipfile
from pathlib import Path
lock=Path("running.lock").open("a+")
fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)
out=Path("v2b")
dest=Path("/content/drive/MyDrive/KrediLens/XU500")/Path.cwd().name
if not dest.parent.parent.is_dir():
    raise RuntimeError("Drive bağlantısı gerekiyor.")
dest.mkdir(exist_ok=True,parents=True)
def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()
def publish(path):
    target=dest/path.name
    if not target.exists():
        tmp=target.with_suffix(target.suffix+".part")
        shutil.copyfile(path,tmp)
        assert digest(tmp)==digest(path)
        tmp.replace(target)
    assert digest(target)==digest(path)
def archive(phase,files):
    hashes={f.as_posix():digest(f) for f in files}
    name=Path("KrediLens_XU500_V2b_"+phase+"_"+hashes["v2b/adapter/adapter_model.safetensors"][:12]+".zip")
    if not name.exists():
        tmp=name.with_suffix(".part")
        with zipfile.ZipFile(tmp,"w",compression=zipfile.ZIP_STORED) as z:
            for f in files:
                z.writestr(zipfile.ZipInfo(f.as_posix()),f.read_bytes())
            z.writestr(zipfile.ZipInfo("SHA256.json"), json.dumps(hashes,sort_keys=True))
        tmp.replace(name)
    with zipfile.ZipFile(name) as z:
        assert z.testzip() is None and json.loads(z.read("SHA256.json"))==hashes
    publish(name)
    receipt=dict(archive=name.name,archive_sha256=digest(name))
    Path("receipt.json").write_text(json.dumps(receipt))
    publish(Path("receipt.json"))
    print("Drive arşivi",name,digest(name))
if (dest/"complete.json").is_file():
    print("Bu sürüm Drive üzerinde zaten tamamlanmış",dest)
    raise SystemExit(0)
if not (out/"metrics.json").exists() or "v2b_val_nll" not in json.loads((out/"metrics.json").read_bytes()):
    subprocess.run([sys.executable,"-u","train.py"],check=True)
meta=json.loads((out/"metrics.json").read_bytes())
assert len(meta["steps"])==323
adapter=out/"adapter"/"adapter_model.safetensors"
assert adapter.stat().st_size>95000000 and digest(adapter)!=digest(Path("../parent/adapter_model.safetensors"))
files=[Path(f) for f in ["audit.json","train.py","evaluate.py","runner.py"]]
files += [out/"metrics.json",out/"adapter"/"adapter_config.json",adapter]
archive("adapter",files)
if not (out/"test.json").is_file():
    subprocess.run([sys.executable,"-u","evaluate.py"],check=True)
assert json.loads((out/"test.json").read_bytes())["n"]==28
for f in ("v1.jsonl","v2a.jsonl","v2b.jsonl","test.json","metrics.json"):
    publish(out/f)
publish(Path("audit.json"))
receipt=json.loads(Path("receipt.json").read_bytes())
receipt["sha256"]={name:digest(dest/name) for name in ("audit.json","v1.jsonl","v2a.jsonl","v2b.jsonl","test.json","metrics.json")}
Path("complete.json").write_text(json.dumps(receipt))
publish(Path("complete.json"))
print("KrediLens V2b tamamlandı",dest)
"""
if "xu_job" in globals() and xu_job.poll() is None:
    print("Zaten çalışıyor",xu_job.pid)
else:
    (RUN/"runner.py").write_text(runner,encoding="utf8")
    xu_job = subprocess.Popen([sys.executable,"-u","runner.py"],cwd=RUN,
                              stdout=(RUN/"job.log").open("a"),stderr=subprocess.STDOUT)
    print("KrediLens V2b",RUN,"süreç",xu_job.pid)
