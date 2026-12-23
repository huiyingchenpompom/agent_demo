"""Isolated CPU LoRA exercise. Only the last token's A/B logits are supervised."""
import argparse
from pathlib import Path
import json
import os
os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")


def read_rows(path):
    groups, rows, seen = {}, {"train":[],"test":[]}, set()
    for line in path.read_text("utf8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        split,group = row["split"],row["group"]
        key = row["rule"].strip(),row["code"].strip()
        if (row["label"] not in ("A","B") or split not in rows or not group or
                not all(key) or key in seen or groups.setdefault(group,split)!=split):
            raise ValueError("Check label, duplicate input or group leakage between splits")
        seen.add(key)
        rows[split].append(row)
    if not all(rows.values()):
        raise ValueError("Require both train and test")
    return rows


def main():
    import torch
    from transformers import AutoTokenizer, AutoModelForCausalLM
    from peft import LoraConfig, get_peft_model, PeftModel
    p = argparse.ArgumentParser()
    p.add_argument("--data",type=Path,default=Path(__file__).with_name("cases.jsonl"))
    p.add_argument("--model",default=".local/smollm2-135m")
    p.add_argument("--out",type=Path,default=Path(".local/review-adapter"))
    p.add_argument("--steps",type=int,default=12)
    p.add_argument("--evaluate",action="store_true")
    a = p.parse_args()
    rows = read_rows(a.data)
    torch.manual_seed(72)
    torch.set_num_threads(4)
    tok = AutoTokenizer.from_pretrained(a.model,local_files_only=True,padding_side="left")
    tok.pad_token = tok.eos_token
    labels = [tok.encode(x,add_special_tokens=False) for x in (" A"," B")]
    assert all(len(x)==1 for x in labels)
    ids = [x[0] for x in labels]
    model = AutoModelForCausalLM.from_pretrained(a.model,local_files_only=True,
                                                 use_safetensors=True).float()
    model.config.use_cache = False

    def batch(samples):
        prompts = ["Rule: "+r["rule"]+"\nCondition: "+r["code"]+
                   "\nA=valid, B=violation. Answer:" for r in samples]
        x = tok(prompts,padding=True,add_special_tokens=False,return_tensors="pt")
        if x.input_ids.size(1)>128:
            raise ValueError("Keep each sanitized sample below 128 tokens")
        y = torch.tensor([0 if r["label"]=="A" else 1 for r in samples])
        return x,y

    def predict(samples):
        x,y = batch(samples)
        logits = model(**x, logits_to_keep=1).logits[:,-1,ids]
        return torch.nn.functional.cross_entropy(logits,y), int((logits.argmax(-1)==y).sum())

    @torch.no_grad()
    def metrics():
        model.eval()
        results = {}
        for split,data in rows.items():
            total_loss,correct=0,0
            for i in range(0,len(data),8):
                block = data[i:i+8]
                loss,ok = predict(block)
                total_loss += float(loss)*len(block)
                correct += ok
            results[split] = dict(n=len(data),correct=correct,loss=round(total_loss/len(data),5))
        return results

    result = dict(base=metrics())
    if a.evaluate:
        model = PeftModel.from_pretrained(model,a.out,local_files_only=True)
    else:
        if a.out.exists() and any(a.out.iterdir()):
            raise ValueError("Use a fresh output directory or --evaluate")
        n = model.config.num_hidden_layers
        model = get_peft_model(model, LoraConfig(task_type="CAUSAL_LM", r=4, lora_alpha=8,
                  lora_dropout=0, target_modules=["q_proj","v_proj"],layers_to_transform=[n-2,n-1]))
        trainable = [param for param in model.parameters() if param.requires_grad]
        result.update(trainable=sum(p.numel() for p in trainable),steps=a.steps)
        opt = torch.optim.AdamW(trainable,lr=0.002)
        model.train()
        for step in range(a.steps):
            start = step*8 % len(rows["train"])
            opt.zero_grad()
            loss,_ = predict(rows["train"][start:start+8])
            loss.backward()
            torch.nn.utils.clip_grad_norm_(trainable,1.)
            opt.step()
        model.save_pretrained(a.out,safe_serialization=True)
    result["adapter"] = metrics()
    print(json.dumps(result,indent=2))
    if not a.evaluate:
        (a.out/"metrics.json").write_text(json.dumps(result,indent=2),"utf8")


if __name__=="__main__":
    main()
