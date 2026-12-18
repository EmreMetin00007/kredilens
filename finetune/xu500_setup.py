# KrediLens • BIST 500, yalnız barındırılan Colab GPU ortamı
import hashlib, json, os, sys, shutil, subprocess, zipfile
from pathlib import Path
if not (sys.platform == "linux" and Path("/content").is_dir()
        and any(k in os.environ for k in ("COLAB_RELEASE_TAG", "COLAB_BACKEND_VERSION", "COLAB_GPU"))):
    raise RuntimeError("Yalnız barındırılan Google Colab üzerinde çalıştırın.")
import torch
if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():
    raise RuntimeError("BF16 destekli Colab GPU gerekiyor.")
if torch.cuda.mem_get_info()[0] < 20*2**30:
    raise RuntimeError("GPU'da en az 20 GiB boş bellek gerekiyor.")
from google.colab import drive
if not Path("/content/drive/MyDrive").is_dir():
    drive.mount("/content/drive")
DRIVE = Path("/content/drive/MyDrive/KrediLens")
WORK = Path("/content/kredilens_xu500")
WORK.mkdir(exist_ok=True)
BASE = "Qwen/Qwen2.5-14B-Instruct"
REV = "cf98f3b3bbb457ad9e2bb7baf9a0125b6b88caa8"
PARENT_SHA = "5b5744380ebfab0c9ff1374b231f819857575856827bbcb2882135c723701dfa"
source = DRIVE / "KrediLens_XU050_QLoRA_15ade2d7c2a9.zip"
parent = WORK / "parent"
parent.mkdir(exist_ok=True)
def file_sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()
if file_sha(source) != PARENT_SHA:
    raise RuntimeError("Beklenen BIST 50 arşivi doğrulanamadı.")
with zipfile.ZipFile(source) as z:
    for name in ("adapter_config.json", "adapter_model.safetensors"):
        raw = z.read("pilot_01/adapter/" + name)
        target = parent / name
        if not target.exists():
            target.write_bytes(raw)
        assert file_sha(target) == hashlib.sha256(raw).hexdigest()
        del raw
cfg = json.loads((parent/"adapter_config.json").read_bytes())
assert cfg["base_model_name_or_path"] == BASE and cfg.get("revision") == REV
assert cfg["r"] == 32 and cfg["lora_alpha"] == 64 and cfg["peft_type"] == "LORA"
print("V1 doğrulandı",file_sha(parent/"adapter_model.safetensors")[:12],torch.cuda.get_device_name())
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
