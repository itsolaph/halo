"""Merge ck12 LoRA into google/gemma-4-26B-A4B-it on CPU (uses ~60 GB host RAM, 0 GPU VRAM)."""
import argparse
import time
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer, AutoProcessor
from peft import PeftModel


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="google/gemma-4-26B-A4B-it")
    ap.add_argument("--adapter", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    t0 = time.time()
    print(f"Loading base {args.base} on CPU in bf16...", flush=True)
    model = AutoModelForCausalLM.from_pretrained(
        args.base, dtype=torch.bfloat16, device_map="cpu", low_cpu_mem_usage=True
    )
    print(f"Loading adapter {args.adapter}...", flush=True)
    model = PeftModel.from_pretrained(model, args.adapter)
    print("Merging and unloading...", flush=True)
    model = model.merge_and_unload()
    print(f"Saving merged model to {args.out}...", flush=True)
    model.save_pretrained(args.out, safe_serialization=True, max_shard_size="5GB")
    tok = AutoTokenizer.from_pretrained(args.base)
    tok.save_pretrained(args.out)
    try:
        proc = AutoProcessor.from_pretrained(args.base)
        proc.save_pretrained(args.out)
    except Exception:
        pass
    print(f"Merged in {time.time() - t0:.1f}s", flush=True)


if __name__ == "__main__":
    main()
