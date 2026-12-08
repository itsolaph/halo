"""Exact linear stacking of two LoRA adapters targeting the same modules with identical alpha/r scale.

Given W' = W + s * B1 @ A1 + s * B2 @ A2 (same scale s = alpha/r):
  B_cat = cat([B1, B2], dim=1)   # [d_out, r1 + r2]
  A_cat = cat([A1, A2], dim=0)   # [r1 + r2, d_in]
  r_new = r1 + r2, alpha_new = s * r_new
Then (alpha_new / r_new) * B_cat @ A_cat == s * (B1 @ A1 + B2 @ A2) bit-for-bit.
"""
import argparse
import json
import shutil
from pathlib import Path

import torch
from safetensors.torch import load_file, save_file


def stack_loras(dir1: Path, dir2: Path, out_dir: Path):
    cfg1 = json.loads((dir1 / "adapter_config.json").read_text())
    cfg2 = json.loads((dir2 / "adapter_config.json").read_text())
    s1 = cfg1["lora_alpha"] / cfg1["r"]
    s2 = cfg2["lora_alpha"] / cfg2["r"]
    assert abs(s1 - s2) < 1e-6, f"scale mismatch: {s1} vs {s2}"
    assert set(cfg1["target_modules"]) == set(cfg2["target_modules"]), "target_modules mismatch"

    w1 = load_file(str(dir1 / "adapter_model.safetensors"))
    w2 = load_file(str(dir2 / "adapter_model.safetensors"))
    assert set(w1.keys()) == set(w2.keys()), f"key mismatch: {len(w1)} vs {len(w2)}"

    out_w = {}
    for k in sorted(w1.keys()):
        t1, t2 = w1[k], w2[k]
        assert t1.dtype == t2.dtype, f"dtype mismatch on {k}: {t1.dtype} vs {t2.dtype}"
        if ".lora_A." in k:
            out_w[k] = torch.cat([t1, t2], dim=0).contiguous()
        elif ".lora_B." in k:
            out_w[k] = torch.cat([t1, t2], dim=1).contiguous()
        else:
            raise ValueError(f"unexpected adapter tensor key: {k}")

    out_dir.mkdir(parents=True, exist_ok=True)
    save_file(out_w, str(out_dir / "adapter_model.safetensors"))
    new_cfg = dict(cfg1)
    new_cfg["r"] = int(cfg1["r"] + cfg2["r"])
    new_cfg["lora_alpha"] = int(round(s1 * new_cfg["r"]))
    (out_dir / "adapter_config.json").write_text(json.dumps(new_cfg, indent=2) + "\n")
    for extra in ("tokenizer.json", "tokenizer_config.json", "chat_template.jinja", "processor_config.json"):
        if (dir1 / extra).is_file():
            shutil.copy2(dir1 / extra, out_dir / extra)
    print(f"Stacked {len(out_w)} tensors -> r={new_cfg['r']}, alpha={new_cfg['lora_alpha']} at {out_dir}")


def self_test():
    torch.manual_seed(0)
    d_out, d_in, r1, r2 = 16, 12, 4, 4
    A1, B1 = torch.randn(r1, d_in), torch.randn(d_out, r1)
    A2, B2 = torch.randn(r2, d_in), torch.randn(d_out, r2)
    x = torch.randn(3, d_in)
    y_ref = 2.0 * (x @ A1.T @ B1.T + x @ A2.T @ B2.T)
    A_cat = torch.cat([A1, A2], dim=0)
    B_cat = torch.cat([B1, B2], dim=1)
    y_cat = 2.0 * (x @ A_cat.T @ B_cat.T)
    err = (y_ref - y_cat).abs().max().item()
    assert err < 1e-5, f"err={err}"
    print(f"stack_lora self_test OK (max_err={err:.2e})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("dir1", nargs="?")
    ap.add_argument("dir2", nargs="?")
    ap.add_argument("out_dir", nargs="?")
    args = ap.parse_args()
    if args.self_test:
        self_test()
        return
    stack_loras(Path(args.dir1), Path(args.dir2), Path(args.out_dir))


if __name__ == "__main__":
    main()
