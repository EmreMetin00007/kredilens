# Eğitim ve karşılaştırmayı tek bir Colab süreciyle çalıştır
assert xu_fetch.wait()==0, (WORK/'fetch.log').read_text()[-700:]
assert file_sha(source)==PARENT_SHA
runner = r"""
import fcntl, hashlib, json, os, shutil, subprocess, sys, zipfile
from pathlib import Path
lock=Path("running.lock").open("a+")
fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)
out=Path("v2a")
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
    name=Path("KrediLens_XU500_V2a_"+phase+"_"+hashes["v2a/adapter/adapter_model.safetensors"][:12]+".zip")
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
    print("Drive arşivi",name,digest(name))
if not (out/"metrics.json").exists() or "v2_val_nll" not in json.loads((out/"metrics.json").read_bytes()):
    subprocess.run([sys.executable,"-u","xu500_train.py"],check=True)
meta=json.loads((out/"metrics.json").read_bytes())
assert len(meta["steps"])==45
adapter=out/"adapter"/"adapter_model.safetensors"
assert adapter.stat().st_size>95000000 and digest(adapter)!=digest(Path("../parent/adapter_model.safetensors"))
files=[Path(f) for f in ["audit.json","xu500_train.py","xu500_eval.py","runner.py"]]
files += [out/"metrics.json",out/"adapter"/"adapter_config.json",adapter]
archive("adapter",files)
if not (out/"test.json").is_file():
    subprocess.run([sys.executable,"-u","xu500_eval.py"],check=True)
assert json.loads((out/"test.json").read_bytes())["n"]==28
for f in ("v1.jsonl","v2.jsonl","test.json","metrics.json"):
    publish(out/f)
print("KrediLens V2a tamamlandı",dest)
"""
if "xu_job" in globals() and xu_job.poll() is None:
    print("Zaten çalışıyor",xu_job.pid)
else:
    (RUN/"runner.py").write_text(runner,encoding="utf8")
    xu_job = subprocess.Popen([sys.executable,"-u","runner.py"],cwd=RUN,
                              stdout=(RUN/"job.log").open("a"),stderr=subprocess.STDOUT)
    print("KrediLens V2a",RUN,"süreç",xu_job.pid)
