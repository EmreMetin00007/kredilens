# KrediLens V2b · V2a arşivini yalnızca oku
import sys, os, hashlib, json, zipfile
from pathlib import Path
assert sys.platform == "linux" and Path("/content").is_dir() and any(k in os.environ for k in ("COLAB_RELEASE_TAG","COLAB_BACKEND_VERSION","COLAB_GPU"))
from google.colab import drive
if not Path("/content/drive/MyDrive").is_dir():
    drive.mount("/content/drive")
DRIVE = Path("/content/drive/MyDrive/KrediLens/XU500")
PARENT_SHA = "e7c2814fa6dc0b2189d7a0222a8ed339f273884e3141d789b9497c416267cbb8"
source = DRIVE / "d36f0b624bf3d3d6" / "KrediLens_XU500_V2a_adapter_053370baddf2.zip"
def file_sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()
if file_sha(source)!=PARENT_SHA:
    raise RuntimeError("V2a Drive arşivi değişti")
with zipfile.ZipFile(source) as z:
    prev_meta=json.loads(z.read("v2a/metrics.json"))
    parent_config=json.loads(z.read("v2a/adapter/adapter_config.json"))
    assert len(prev_meta["steps"])==45
    print("V2a doğrulandı",source.name,prev_meta["revision"],parent_config.get("revision"),prev_meta["v2_val_nll"])
import torch, subprocess, shutil
if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():
    raise RuntimeError("BF16 destekli GPU gerekiyor")
if torch.cuda.mem_get_info()[0] < 20*2**30:
    raise RuntimeError("GPU'da yeterli boş alan yok")
WORK=Path('/content/kredilens_xu500_v2b')
WORK.mkdir(exist_ok=True)
BASE="Qwen/Qwen2.5-14B-Instruct"
REV="cf98f3b3bbb457ad9e2bb7baf9a0125b6b88caa8"
assert (prev_meta['base'],prev_meta['revision'])==(BASE,REV)
parent=WORK/'parent'
parent.mkdir(exist_ok=True)
with zipfile.ZipFile(source) as z:
    contents=json.loads(z.read('SHA256.json'))
    for name in ('adapter_config.json','adapter_model.safetensors'):
        key='v2a/adapter/'+name
        out=parent/name
        if not out.exists():
            temp=out.with_suffix('.part')
            with z.open(key) as inp, temp.open('wb') as dst:
                shutil.copyfileobj(inp,dst,2**22)
            assert file_sha(temp)==contents[key]
            temp.replace(out)
        assert file_sha(out)==contents[key]
assert file_sha(parent/'adapter_model.safetensors').startswith('053370baddf2')
assert parent_config['peft_type']=='LORA' and parent_config['r']==32 and parent_config['lora_alpha']==64
assert parent_config['base_model_name_or_path']==BASE and parent_config.get('revision') in (None,REV)
print("Colab",torch.cuda.get_device_name(),"V2a adaptörü hazır")
os.environ.update(HF_HOME=str(WORK/"hf"), HF_HUB_DISABLE_PROGRESS_BARS="1",
                  HF_HUB_DISABLE_TELEMETRY="1", TOKENIZERS_PARALLELISM="false",
                  PYTORCH_ALLOC_CONF="expandable_segments:True")
setup = """
import importlib.metadata as metadata
import json, sys, subprocess
from pathlib import Path
try:
    current = metadata.version('bitsandbytes')
except metadata.PackageNotFoundError:
    current = None
if current != '0.51.0':
    subprocess.run([sys.executable,'-m','pip','install','-q','--disable-pip-version-check','bitsandbytes==0.51.0'],check=True)
from huggingface_hub import snapshot_download
snap = Path(snapshot_download(sys.argv[1],revision=sys.argv[2],token=False,max_workers=4,
       cache_dir=str(Path.cwd()/'hf'/'hub'),allow_patterns=['*.json','*.safetensors','*.txt','*.jinja','LICENSE']))
parts = set(json.loads((snap/'model.safetensors.index.json').read_text())['weight_map'].values())
size = sum((snap/p).stat().st_size for p in parts)
assert len(parts)==8 and size>28_000_000_000 and snap.name==sys.argv[2]
Path('model_path.txt').write_text(str(snap))
print('Qwen hazır',len(parts),size)
"""
if "xu_fetch" not in globals() or xu_fetch.poll() is not None:
    if not (WORK/"model_path.txt").exists() and shutil.disk_usage(WORK).free < 38*2**30:
        raise RuntimeError("Colab diskinde boş alan yetersiz.")
    xu_fetch = subprocess.Popen([sys.executable,"-u","-c",setup,BASE,REV],cwd=WORK,
                                stdout=(WORK/"fetch.log").open("w"),stderr=subprocess.STDOUT)
print("Colab indirme işlemi",xu_fetch.pid)
