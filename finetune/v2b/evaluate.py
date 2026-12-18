"""Compare raw, greedy test outputs after freezing the V2b adapter."""
import hashlib, zipfile
from pathlib import Path
from train import PARENT, OUTPUT, tok, torch, json, read_rows, base_model
from peft import PeftModel
from collections import Counter
import re

def unique_keys(pairs):
    result = dict(pairs)
    if len(pairs)!=len(result):
        raise ValueError('duplicate key')
    return result

def assess(row, raw, training_comments):
    expected = row['expected']
    try:
        obj = json.loads(raw,object_pairs_hook=unique_keys)
    except ValueError:
        obj = {}
    schema = (type(obj) is dict and set(obj)=={'odak','yorum'}
              and type(obj['odak']) is str and len(obj['odak'])==1
              and type(obj['yorum']) is str and bool(obj['yorum'].strip()))
    focus = obj['odak'] if schema else None
    comment = obj['yorum'] if schema else ''
    eligible = schema and focus in row['candidates']
    digits = bool(re.search(r'[\d%]',comment))
    accepted = eligible and not digits and not re.search(r'[<>]',comment) and 38<=len(comment)<=320 and comment.endswith('.')
    return dict(id=row['id'],ticker=row['ticker'],period=row['period'],gold=expected,
                rule=row['rule'],candidates=row['candidates'],pred=focus,raw=raw,
                schema=schema,eligible=eligible,correct=focus==expected,
                has_number=digits,format_ok=bool(accepted),repeat_train=comment in training_comments)

@torch.inference_mode()
def run(model, rows, comments, name):
    inputs = [(tok.apply_chat_template(r['messages'],tokenize=False,add_generation_prompt=True),r)
              for r in rows]
    inputs.sort(key=lambda x:len(x[0]))
    out = []
    for i in range(0,len(inputs),8):
        batch = inputs[i:i+8]
        enc = tok([p for p,r in batch],padding=True,add_special_tokens=False,return_tensors='pt').to('cuda')
        length = enc['input_ids'].size(1)
        assert length+96 <= 16384
        with torch.autocast('cuda',dtype=torch.bfloat16):
            response = model.generate(**enc,do_sample=False,max_new_tokens=96,use_cache=True,
                                      pad_token_id=tok.pad_token_id,eos_token_id=tok.eos_token_id)
        texts = tok.batch_decode(response[:,length:],skip_special_tokens=True,clean_up_tokenization_spaces=False)
        out.extend(assess(r,txt,comments) for (_,r),txt in zip(batch,texts,strict=True))
        print(name,len(out),'/',len(rows))
    assert len(set(r['id'] for r in out))==len(rows)==28
    out.sort(key=lambda r:(r['ticker'],r['period']))
    (OUTPUT/(name+'.jsonl')).write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in out))
    result = {k:sum(x[k] for x in out) for k in ['schema','eligible','correct','has_number','format_ok','repeat_train']}
    result['distinct_outputs']=len({r['raw'] for r in out})
    result['by_ticker']={t:sum(x['correct'] for x in out if x['ticker']==t)
                         for t in sorted({x['ticker'] for x in out})}
    print(name,result)
    return result

def main():
    meta = json.loads((OUTPUT/'metrics.json').read_text())
    assert len(meta['steps'])==323 and 'v2b_val_nll' in meta
    rows = read_rows('test')
    assert all(len(r['messages'])==2 and r['expected'] in r['candidates'] for r in rows)
    comments = {json.loads(r['messages'][-1]['content'])['yorum'] for r in read_rows('train')}
    results = dict(n=len(rows), rule_correct=sum(r['rule']==r['expected'] for r in rows),
                   label_counts=dict(Counter(r['expected'] for r in rows)))
    tok.padding_side='left'
    model = PeftModel.from_pretrained(base_model(),str(PARENT),is_trainable=False,local_files_only=True)
    model.load_adapter(str(OUTPUT/'adapter'),adapter_name='v2b',is_trainable=False,local_files_only=True)
    # Compare all three on the identical frozen prompts, only once training has finished.
    v1zip=Path('/content/drive/MyDrive/KrediLens/KrediLens_XU050_QLoRA_15ade2d7c2a9.zip')
    with v1zip.open('rb') as f:
        assert hashlib.file_digest(f,'sha256').hexdigest()=='5b5744380ebfab0c9ff1374b231f819857575856827bbcb2882135c723701dfa'
    v1=Path('reference_v1')
    v1.mkdir(exist_ok=True)
    with zipfile.ZipFile(v1zip) as z:
        for file in ('adapter_model.safetensors','adapter_config.json'):
            (v1/file).write_bytes(z.read('pilot_01/adapter/'+file))
    model.load_adapter(str(v1),adapter_name='v1',is_trainable=False,local_files_only=True)
    model.config.use_cache = True
    for name,adapter in [('v1','v1'),('v2a','default'),('v2b','v2b')]:
        model.set_adapter(adapter)
        model.eval()
        results[name]=run(model,rows,comments,name)
    (OUTPUT/'test.json').write_text(json.dumps(results,ensure_ascii=False,indent=2))
    print("Test tamamlandı",results)

if __name__=='__main__':
    main()
