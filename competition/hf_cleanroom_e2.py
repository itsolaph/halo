"""Clean-room rerun of the submission's manifest commands (Stage E adapter, e2_ep1) on HF Jobs, one H200 per job.

Every job unpacks an archive of the submission branch (`git archive HEAD` of the fork, nothing else), reads the
commands out of competition/submission.yaml and runs them as written, one after the other, timing each:

  --what base    eval_command (base model) for seeds 0, 1, 2, in the public vLLM image (seed 0 verbatim, then the
                 same command with --seed 1|2 and the matching --out)
  --what tuned   run.command (the adapter, seed 0, verbatim) and eval_command switched to --model tuned, seeds 1, 2
  --what pbase|ptuned  the same eval_command with --model base|tuned and --system-extra prompts/strong_baseline.md
                 (the prompted arms), one seed per job (--seeds N)
  --what train   finetune.command (scripts/train_e2.sh) in the image the adapter was trained in (hopper-1.3.0), then
                 compares the new adapter with the published one: is the ck12 half identical, how close is the
                 SMPO half (cosine of each module's B @ A)
  --what quick   scores the adapter that the train job wrote: eval.sh --model tuned --adapter-dir <it> --seed N

  HF_TOKEN=... python hf_cleanroom_e2.py --what base|tuned|train [--dry-run]
  HF_TOKEN=... python hf_cleanroom_e2.py --what quick --train-run cleanroom_e2_train_<sha> [--seeds 0]

Results land in bucket evals/cleanroom_e2_<what>_<sha>/ (timing.txt, one log per command, the eval output dirs).
"""
import argparse
import os
import subprocess
from pathlib import Path

from huggingface_hub import HfApi, Volume, run_job

BUCKET = "olaphlol/halo-runs"
IMAGE = "public.ecr.aws/whitecircle/halo:vllm-0.32.0-1.3.0"
IMAGE_TRAIN = "public.ecr.aws/whitecircle/halo:hopper-1.3.0"   # the image the submitted adapter was trained in
PUBLISHED = "olaphlol/invariantgym-gemma4-26b-smpo"
HERE = Path(__file__).resolve().parent

ap = argparse.ArgumentParser()
ap.add_argument("--what", required=True, choices=["base", "tuned", "pbase", "ptuned", "train", "quick"])
ap.add_argument("--train-run", default="", help="bucket run name of the train job (for --what quick)")
ap.add_argument("--seeds", default="0", help="decoding seeds for --what quick, e.g. '0 1'")
ap.add_argument("--timeout", default="")
ap.add_argument("--dry-run", action="store_true")
args = ap.parse_args()
api = HfApi(token=os.environ["HF_TOKEN"])

fork = HERE / "halo-private"
sha = subprocess.run(["git", "-C", str(fork), "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                     check=True).stdout.strip()
dirty = subprocess.run(["git", "-C", str(fork), "status", "--short", "--untracked-files=no"], capture_output=True,
                       text=True, check=True).stdout.strip()
if args.what == "quick" and dirty:   # the archive is HEAD either way; for quick evals a dirty tree only warrants a note
    print("note: uncommitted changes in the fork (not in the archive):\n" + dirty)
else:
    assert not dirty, "fork has uncommitted changes; the clean-room must run a committed state:\n" + dirty
tar = HERE / f"halo_work_{sha}.tar.gz"
if not tar.exists():
    subprocess.run(["git", "-C", str(fork), "archive", "--format=tar.gz", "-o", str(tar), "HEAD"], check=True)
asset = f"assets/halo_work_{sha}.tar.gz"
have = {f.path for f in api.list_bucket_tree(BUCKET, prefix="assets/", recursive=True) if getattr(f, "path", None)}
if asset not in have and not args.dry_run:
    print("upload", asset, tar.stat().st_size, "bytes")
    api.batch_bucket_files(BUCKET, add=[(str(tar), asset)])

RUN = f"cleanroom_e2_{args.what}_{sha}"
HEAD = r"""set -x
export HF_HOME=/tmp/hf HF_XET_HIGH_PERFORMANCE=1
OUT=/outputs/evals/@RUN@; mkdir -p $OUT
mkdir -p /tmp/halo && tar -xzf /outputs/assets/halo_work_@H@.tar.gz -C /tmp/halo
cd /tmp/halo
{ date -u; nvidia-smi --query-gpu=name,memory.total --format=csv; free -g; df -h /tmp; nproc
  echo "python: $(command -v python) python3: $(command -v python3) vllm: $(command -v vllm) hf: $(command -v hf)"; } > $OUT/env.txt 2>&1
# wait until the previous command's vLLM server has let go of the port and the GPU
gpu_free() {
  for i in $(seq 1 60); do
    m=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits 2>/dev/null | head -n 1)
    if ! curl -sf http://127.0.0.1:8000/health >/dev/null 2>&1 && [ "${m:-0}" -lt 2000 ]; then return 0; fi
    sleep 3
  done
  pkill -f "vllm serve" || true; sleep 15
}
summary() {
  python3 - $OUT <<'PY'
import json, os, sys
out = sys.argv[1]
for n in sorted(os.listdir(out)):
    p = os.path.join(out, n, "summary.json")
    if os.path.isfile(p):
        s = json.load(open(p))
        u = s["splits"].get("unseen_families", {})
        print(n, "unseen_families kill %.2f valid %.2f compile %.2f n %s secs %s" % (
            100 * u.get("kill_rate", float("nan")), 100 * u.get("valid_suite", float("nan")),
            100 * u.get("compile", float("nan")), u.get("episodes"), s.get("secs")))
PY
}
"""

SEEDS = args.seeds.split()
if args.what in ("base", "tuned", "pbase", "ptuned", "quick"):
    RUN = f"cleanroom_e2_{args.what}_s{''.join(SEEDS)}_{sha}"
if args.what in ("base", "tuned", "pbase", "ptuned"):
    timeout = args.timeout or f"{20 + 20 * len(SEEDS)}m"
    WORK = r"""
# the commands, out of the manifest: seed 0 as written, seeds 1 and 2 with only --seed/--out (and --model) changed
python3 - @WHAT@ @SEEDS@ > /tmp/cmds.tsv <<'PY'
import re, sys
what = sys.argv[1]
seeds = [int(x) for x in sys.argv[2:]]
txt = open("competition/submission.yaml").read()
try:
    import yaml
    m = yaml.safe_load(txt)
    run_cmd, eval_cmd, src = m["run"]["command"], m["finetune"]["eval_command"], "yaml"
except ImportError:
    run_cmd = re.search(r'^run:\n  command: "([^"]*)"', txt, re.M).group(1)
    eval_cmd = re.search(r'^  eval_command: "([^"]*)"', txt, re.M).group(1)
    src = "regex"
def swap(cmd, model, seed):
    for old, new in (("--model base", "--model %s" % model), ("--seed 0", "--seed %d" % seed),
                     ("results/base_s0", "results/%s_s%d" % (model, seed))):
        assert cmd.count(old) == 1, (old, cmd)
        cmd = cmd.replace(old, new)
    return cmd
if what in ("pbase", "ptuned"):
    model = "base" if what == "pbase" else "tuned"
    rows = []
    for s in (0, 1, 2):
        c = swap(eval_cmd, model, s).replace("results/%s_s%d" % (model, s), "results/%s_s%d" % (what, s))
        rows.append(("%s_s%d" % (what, s), c + " --system-extra prompts/strong_baseline.md"))
elif what == "base":
    rows = [("base_s0", eval_cmd)] + [("base_s%d" % s, swap(eval_cmd, "base", s)) for s in (1, 2)]
else:
    if run_cmd != swap(eval_cmd, "tuned", 0):
        print("NOTE: run.command is not eval_command with --model tuned:", run_cmd, file=sys.stderr)
    rows = [("tuned_s0", run_cmd)] + [("tuned_s%d" % s, swap(eval_cmd, "tuned", s)) for s in (1, 2)]
for name, cmd in rows:
    if int(name.rsplit("_s", 1)[1]) in seeds:
        print(name + "\t" + cmd)
print("manifest parsed with", src, file=sys.stderr)
PY
cp /tmp/cmds.tsv $OUT/commands.tsv; cat /tmp/cmds.tsv
while IFS=$'\t' read -r name cmd; do
  gpu_free
  t0=$(date +%s); echo "$name start $(date -u +%FT%TZ): $cmd" | tee -a $OUT/timing.txt
  ( cd /tmp/halo && bash -c "$cmd" ) < /dev/null > $OUT/$name.log 2>&1; rc=$?
  echo "$name rc=$rc secs=$(( $(date +%s) - t0 ))" | tee -a $OUT/timing.txt
  cp -r /tmp/halo/competition/invariantgym/results/$name $OUT/$name || true
  summary
done < /tmp/cmds.tsv
"""
    script = (HEAD + WORK + "summary | tee $OUT/summary.txt\necho DONE\n")
    image, shell = IMAGE, "-lc"
elif args.what == "train":
    timeout = args.timeout or "75m"
    WORK = r"""
export PYTHONUNBUFFERED=1
touch /tmp/marker
FT=$(python3 -c 'import yaml; print(yaml.safe_load(open("competition/submission.yaml"))["finetune"]["command"])')
echo "finetune.command: $FT" | tee $OUT/finetune_command.txt
set +x
t0=$(date +%s)
bash -c "$FT" < /dev/null 2>&1 | while IFS= read -r l; do printf '%s %s\n' "$(date -u +%T)" "$l"; done > $OUT/finetune_command.log
rc=${PIPESTATUS[0]}
echo "finetune_command rc=$rc secs=$(( $(date +%s) - t0 ))" | tee $OUT/timing.txt
set -x
tail -n 30 $OUT/finetune_command.log
find / -path /proc -prune -o -name adapter_model.safetensors -newer /tmp/marker -print 2>/dev/null | grep -v ^/outputs \
  | head -20 > $OUT/adapters_written.txt
for f in $(cat $OUT/adapters_written.txt); do sha256sum $f; done | tee $OUT/adapters_sha256.txt
W=/tmp/igym-e2
cp $W/smpo_e2.yaml $OUT/ 2>/dev/null || true
for d in $(ls -d $W/e2_smpo/checkpoint-* 2>/dev/null); do cp $d/trainer_state.json $OUT/smpo_$(basename $d)_trainer_state.json || true; done
mkdir -p $OUT/e2_ep1 && cp -r $W/e2_ep1/. $OUT/e2_ep1/ || true
ls -la $OUT/e2_ep1
# the new adapter against the published one
hf download @PUB@ adapter_config.json adapter_model.safetensors --local-dir /tmp/pub > /dev/null 2>&1
sha256sum /tmp/pub/adapter_model.safetensors | tee -a $OUT/adapters_sha256.txt
python3 - $W/e2_ep1 /tmp/pub > $OUT/compare.json 2> $OUT/compare.err <<'PY'
import json, sys
import torch
from safetensors.torch import load_file
new, pub = sys.argv[1], sys.argv[2]
a, b = load_file(new + "/adapter_model.safetensors"), load_file(pub + "/adapter_model.safetensors")
ca, cb = json.load(open(new + "/adapter_config.json")), json.load(open(pub + "/adapter_config.json"))
res = {"config_diff": {k: [ca.get(k), cb.get(k)] for k in sorted(set(ca) | set(cb)) if ca.get(k) != cb.get(k)},
       "r": [ca["r"], cb["r"]], "lora_alpha": [ca["lora_alpha"], cb["lora_alpha"]], "tensors": [len(a), len(b)],
       "same_keys": set(a) == set(b), "same_shapes": all(a[k].shape == b[k].shape for k in a if k in b)}
r1 = 64  # stack_lora.py puts the ck12 ranks first, then the SMPO ranks
dev = "cuda" if torch.cuda.is_available() else "cpu"
cos = torch.nn.functional.cosine_similarity
same, c_smpo, rel_smpo, ratio_smpo, c_full = 0, [], [], [], []
keys = [k for k in sorted(a) if ".lora_A." in k and k in b]
for k in keys:
    kb = k.replace(".lora_A.", ".lora_B.")
    same += int(torch.equal(a[k][:r1], b[k][:r1]) and torch.equal(a[kb][:, :r1], b[kb][:, :r1]))
    A1, B1, A2, B2 = (t.to(dev).float() for t in (a[k], a[kb], b[k], b[kb]))
    d1, d2 = B1[:, r1:] @ A1[r1:], B2[:, r1:] @ A2[r1:]
    c_smpo.append(cos(d1.flatten(), d2.flatten(), dim=0).item())
    rel_smpo.append(((d1 - d2).norm() / d2.norm()).item())
    ratio_smpo.append((d1.norm() / d2.norm()).item())
    c_full.append(cos((B1 @ A1).flatten(), (B2 @ A2).flatten(), dim=0).item())
def q(v):
    v = sorted(v)
    return {"n": len(v), "min": v[0], "median": v[len(v) // 2], "mean": sum(v) / len(v), "max": v[-1]} if v else None
res.update({"modules": len(keys), "ck12_half_identical": same, "smpo_half_cosine": q(c_smpo),
            "smpo_half_rel_diff": q(rel_smpo), "smpo_half_norm_ratio_new_over_published": q(ratio_smpo),
            "stacked_delta_cosine": q(c_full)})
print(json.dumps(res, indent=1))
PY
cat $OUT/compare.json $OUT/compare.err | head -c 4000
cat $OUT/timing.txt
echo DONE
""".replace("@PUB@", PUBLISHED)
    script = HEAD + WORK
    image, shell = IMAGE_TRAIN, "-c"
else:
    assert args.train_run, "--what quick needs --train-run"
    timeout = args.timeout or "40m"
    WORK = r"""
mkdir -p /tmp/e2_retrain && cp /outputs/evals/@TR@/e2_ep1/* /tmp/e2_retrain/
sha256sum /tmp/e2_retrain/adapter_model.safetensors | tee $OUT/adapter_sha256.txt
for s in @SEEDS@; do
  name=retrain_s$s; gpu_free
  cmd="cd competition/invariantgym && bash scripts/eval.sh --model tuned --adapter-dir /tmp/e2_retrain --seed $s --out results/$name"
  t0=$(date +%s); echo "$name start $(date -u +%FT%TZ): $cmd" | tee -a $OUT/timing.txt
  ( cd /tmp/halo && bash -c "$cmd" ) < /dev/null > $OUT/$name.log 2>&1; rc=$?
  echo "$name rc=$rc secs=$(( $(date +%s) - t0 ))" | tee -a $OUT/timing.txt
  cp -r /tmp/halo/competition/invariantgym/results/$name $OUT/$name || true
done
grep -m 3 -i "lora" $OUT/retrain_s*/vllm.log | head -c 1500
summary | tee $OUT/summary.txt
echo DONE
""".replace("@TR@", args.train_run).replace("@SEEDS@", args.seeds)
    script = HEAD + WORK
    image, shell = IMAGE, "-lc"

script = script.replace("@RUN@", RUN).replace("@H@", sha).replace("@WHAT@", args.what).replace("@SEEDS@", args.seeds)
if args.dry_run:
    print(script)
    raise SystemExit(0)
job = run_job(image=image, command=["bash", shell, script], flavor="h200", timeout=timeout, name=f"igym-{RUN}",
              env={"HF_HOME": "/tmp/hf"}, secrets={"HF_TOKEN": os.environ["HF_TOKEN"]},
              volumes=[Volume(type="bucket", source=BUCKET, mount_path="/outputs")])
print("JOB", job.id, job.url, "RUN", RUN, "IMAGE", image, "TIMEOUT", timeout)
