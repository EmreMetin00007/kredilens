"""V2b. Continue training a copy of the verified V2a adapter in hosted Colab."""
import os
import sys
from pathlib import Path

WORK = Path("/content/kredilens_xu500_v2b")
if not (sys.platform=="linux" and Path.cwd().parent==WORK and
        any(k in os.environ for k in ("COLAB_RELEASE_TAG","COLAB_BACKEND_VERSION","COLAB_GPU"))):
    raise SystemExit("Yalnızca barındırılan Colab için.")
import hashlib
import importlib.metadata as meta
import json
import math
import random
import statistics
import time
import torch
import torch.nn.functional as F
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
from peft import PeftModel

SEED, MAX_LEN, ACC = 42, 16384, 8
audit = json.loads(Path("audit.json").read_bytes())
BASE = audit["base"]
SNAP = Path((WORK/"model_path.txt").read_text().strip())
assert SNAP.is_relative_to(WORK/"hf"/"hub") and SNAP.name==audit["revision"]
PARENT = WORK/"parent"
OUTPUT = Path("v2b")
assert torch.cuda.is_bf16_supported()
torch.manual_seed(SEED)
random.seed(SEED)
tok = AutoTokenizer.from_pretrained(SNAP, local_files_only=True)
stats = dict(base=BASE, revision=Path(SNAP).name, gpu=torch.cuda.get_device_name(),
             packages={k:meta.version(k) for k in ['torch','peft','transformers','accelerate','bitsandbytes']},
             seed=SEED, epochs=1, micro_batch=1, accumulation=ACC, max_length=MAX_LEN,
             lr=1e-5, warmup_steps=16, rank=32, alpha=64, quantization='nf4', compute='bfloat16', human_approved=0,
             parent_archive_sha256=audit['parent_archive_sha256'],splits=audit['splits'])
print(stats)

def read_rows(split):
    raw = Path(split+'.jsonl').read_bytes()
    assert hashlib.sha256(raw).hexdigest()==audit['sha256'][split+'.jsonl']
    return [json.loads(line) for line in raw.splitlines()]

def encode(row):
    msgs = row['messages']
    prompt = tok.apply_chat_template(msgs[:-1], tokenize=False, add_generation_prompt=True)
    full = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=False)
    x = tok.encode(prompt, add_special_tokens=False)
    seq = tok.encode(full, add_special_tokens=False)
    assert seq[:len(x)] == x
    end = seq.index(tok.eos_token_id, len(x))
    assert tok.decode(seq[len(x):end]) == msgs[-1]['content']
    assert len(x)<end<MAX_LEN
    return torch.tensor(seq[:end+1], dtype=torch.long), end+1-len(x)

def split_data(split):
    data = []
    for idx,row in enumerate(read_rows(split),1):
        data.append(encode(row))
        if idx%400==0:
            print("Kodlandı",split,idx)
    lengths = sorted(len(x) for x,n in data)
    stats[split+'_tokens'] = dict(records=len(data),total=sum(lengths),median=statistics.median(lengths),
                                   max=max(lengths),target=sum(n for x,n in data))
    print(split,stats[split+'_tokens'])
    return data

def base_model():
    q = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type='nf4',
        bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=torch.bfloat16)
    m = AutoModelForCausalLM.from_pretrained(SNAP,local_files_only=True, device_map={'':0},
        dtype=torch.bfloat16,quantization_config=q,attn_implementation='sdpa')
    m.requires_grad_(False)
    m.config.use_cache=False
    m.name_or_path = BASE
    return m

def loss_for(model, example):
    seq, count = example
    ids = seq.to('cuda')
    # Predict the first assistant token from the last prompt token. Include EOS.
    with torch.autocast('cuda',dtype=torch.bfloat16):
        logits = model(input_ids=ids[None,:-1],use_cache=False,logits_to_keep=count).logits
        assert logits.size(1)==count
        return F.cross_entropy(logits[0].float(),ids[-count:])

@torch.no_grad()
def evaluate(model, data):
    model.eval()
    return statistics.mean(loss_for(model,x).item() for x in data)

def write_stats():
    tmp = OUTPUT/'metrics.tmp'
    tmp.write_text(json.dumps(stats,ensure_ascii=False,indent=2))
    tmp.replace(OUTPUT/'metrics.json')



def resume_file():
    location = Path('/content/drive/MyDrive/KrediLens/XU500')/Path.cwd().name
    if not location.parent.parent.is_dir():
        raise RuntimeError("Drive bağlantısı gerekiyor.")
    location.mkdir(exist_ok=True,parents=True)
    inputs = [stats['parent_archive_sha256'],stats['base'],stats['revision'],stats['packages'],audit['sha256'],
              hashlib.sha256(Path(__file__).read_bytes()).hexdigest()]
    signature = hashlib.sha256(json.dumps(inputs,sort_keys=True).encode()).hexdigest()
    return location/('state_'+signature[:16]+'.pt'), signature


def backup(path, signature, model, opt):
    # Write next to the last complete snapshot to avoid replacing it on a partial write.
    state = dict(signature=signature,steps=stats['steps'],optimizer=opt.state_dict(),
                 params={k:p.detach().cpu() for k,p in model.named_parameters() if p.requires_grad},
                 cpu_rng=torch.get_rng_state(),gpu_rng=torch.cuda.get_rng_state())
    temp = path.with_suffix('.part')
    # Write locally first. A short Drive interruption must leave the previous snapshot usable.
    import shutil
    staging = OUTPUT/'resume.tmp'
    torch.save(state,staging)
    for attempt in range(3):
        try:
            shutil.copyfile(staging,temp)
            if temp.stat().st_size!=staging.stat().st_size:
                raise OSError('Eksik Drive kaydı')
            temp.replace(path)
            break
        except OSError:
            if attempt==2:
                raise
            time.sleep(5*(attempt+1))
    staging.unlink()
    progress = dict(run=Path.cwd().name, gpu=stats['gpu'], step=len(stats['steps']),
                    total=stats['splits']['train']['rows']//ACC, update=stats['steps'][-1],
                    v2a_val_nll=stats['v2a_val_nll'], checkpoint=path.name, saved_unix=time.time())
    try:
        tmp = path.parent/'progress.tmp'
        tmp.write_text(json.dumps(progress))
        tmp.replace(path.parent/'progress.json')
    except OSError as error:
        print('İlerleme özeti yazılamadı',error)
    print('Eğitim durumu kaydedildi',len(stats['steps']),path)


def restore(path, signature, model, opt, steps):
    if not path.is_file():
        return 0
    saved = torch.load(path,map_location='cpu',weights_only=True)
    assert saved['signature']==signature
    n = len(saved['steps'])
    assert 0<n<=steps and [r['step'] for r in saved['steps']]==list(range(1,n+1))
    params = {k:p for k,p in model.named_parameters() if p.requires_grad}
    assert params.keys()==saved['params'].keys()
    with torch.no_grad():
        for k,p in params.items():
            src = saved['params'][k]
            assert p.shape==src.shape and p.dtype==src.dtype
            p.copy_(src)
    opt.load_state_dict(saved['optimizer'])
    stats['steps'] = saved['steps']
    torch.set_rng_state(saved['cpu_rng'])
    torch.cuda.set_rng_state(saved['gpu_rng'])
    print('Kayıttan yüklenen adım',n)
    return n



def main():
    train, val = split_data('train'), split_data('validation')
    assert len(train)==2584 and len(val)==31 and len(train)%ACC==0
    OUTPUT.mkdir(exist_ok=True)
    model = base_model()
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant":False})
    model = PeftModel.from_pretrained(model, str(PARENT), is_trainable=True, local_files_only=True)
    model.enable_input_require_grads()
    print('V2a adaptörü eğitim için yüklendi')
    model.print_trainable_parameters()
    params = [p for p in model.parameters() if p.requires_grad]
    assert params and all('lora_' in k for k,v in model.named_parameters() if v.requires_grad)
    stats['trainable'] = sum(p.numel() for p in params)
    assert stats['trainable']==50331648
    stats['v2a_val_nll'] = evaluate(model,val)
    print('V2a doğrulama kaybı',stats['v2a_val_nll'])
    opt = torch.optim.AdamW(params,lr=stats['lr'],weight_decay=0.01)
    steps = len(train)//ACC
    random.Random(SEED).shuffle(train)
    stats['steps']=[]
    path, signature = resume_file()
    done = restore(path,signature,model,opt,steps)
    stats['checkpoint_step']=done
    write_stats()
    start = time.monotonic() - (stats['steps'][-1]['elapsed_s'] if done else 0)
    warmup = stats['warmup_steps']
    for i in range(done+1,steps+1):
        model.train()
        opt.zero_grad(set_to_none=True)
        lr = stats['lr'] * (i/warmup if i<=warmup else 0.55+0.45*math.cos(math.pi*(i-warmup)/(steps-warmup)))
        opt.param_groups[0]['lr'] = lr
        losses = []
        for x in train[(i-1)*ACC:i*ACC]:
            loss = loss_for(model,x)
            (loss/ACC).backward()
            losses.append(loss.item())
            if i==1 and len(losses)==1:
                print('İlk geri yayılım',losses[0],len(x[0]),'token')
        norm = torch.nn.utils.clip_grad_norm_(params,1.0,error_if_nonfinite=True).item()
        assert norm>0
        opt.step()
        row = dict(step=i,loss=round(statistics.mean(losses),5),grad_norm=round(norm,5),
                   lr=lr,peak_GiB=round(torch.cuda.max_memory_allocated()/2**30,2),
                   elapsed_s=round(time.monotonic()-start,1))
        print(f"Adım {i}/{steps}, kayıp {row['loss']}, gradyan {row['grad_norm']}, {row['peak_GiB']} GiB, {row['elapsed_s']} sn")
        stats['steps'].append(row)
        write_stats()
        if i==1 or i%20==0 or i==steps:
            backup(path, signature, model, opt)
            stats['checkpoint_step']=i
            write_stats()
    model.peft_config['default'].base_model_name_or_path=BASE
    model.save_pretrained(OUTPUT/'adapter',safe_serialization=True,save_embedding_layers=False)
    print('Adaptör kaydedildi. Doğrulama başlıyor.')
    model.eval()

    stats['v2b_val_nll'] = evaluate(model,val)
    write_stats()
    print('V2b doğrulama kaybı',stats['v2b_val_nll'])
    print('Eğitim tamamlandı.')

if __name__=='__main__':
    main()
