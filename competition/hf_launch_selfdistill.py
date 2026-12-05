"""Self-distillation SFT on one HF Jobs H200 (public Halo trainer image, single node).

Uploads the dataset, the config and the chat template to the bucket, then runs Halo's SFT script on them.
Checkpoints (one per epoch) land in the bucket under checkpoints/sft-selfdistill.

  HF_TOKEN=... python hf_launch_selfdistill.py            # upload + launch
  HF_TOKEN=... python hf_launch_selfdistill.py --dry-run  # upload only, print the job script
  HF_TOKEN=... python hf_launch_selfdistill.py --run sft-selfdistill-r2 --data data/selfdistill_r2 --epochs 2   # round 2
"""
import argparse
import os
from pathlib import Path

from huggingface_hub import HfApi, Volume, run_job

BUCKET = "olaphlol/halo-runs"
IMAGE = "public.ecr.aws/whitecircle/halo:hopper-1.3.0"
IGYM = Path(__file__).resolve().parent / "invariantgym"
CFG = "sft-gemma4-26b-a4b-selfdistill-lora.yaml"
TPL = "gemma4-nothink-sft.jinja"

ap = argparse.ArgumentParser()
ap.add_argument("--dry-run", action="store_true")
ap.add_argument("--timeout", default="40m")
ap.add_argument("--run", default="sft-selfdistill", help="checkpoint folder name in the bucket")
ap.add_argument("--data", default="data/selfdistill", help="dataset folder under invariantgym/ (stats.json + hf/)")
ap.add_argument("--seed", type=int, default=-1, help="training seed (-1 = config default, transformers 42)")
ap.add_argument("--epochs", type=float, default=0, help="override num_train_epochs (0 = keep the config's 3)")
args = ap.parse_args()
RUN = args.run
A = "selfdistill" if RUN.startswith("sft-selfdistill") and args.data == "data/selfdistill" else RUN   # asset folder in the bucket
EPOCHS = f'cfg["num_train_epochs"] = {args.epochs}' if args.epochs else "pass"
SEED = f'cfg["seed"] = {args.seed}; cfg["data_seed"] = {args.seed}' if args.seed >= 0 else "pass"

api = HfApi(token=os.environ["HF_TOKEN"])
add = [(str(IGYM / "configs" / CFG), f"assets/{A}/{CFG}"),
       (str(IGYM / "configs" / TPL), f"assets/{A}/{TPL}"),
       (str(IGYM / args.data / "stats.json"), f"assets/{A}/stats.json")]
hf_dir = IGYM / args.data / "hf"
for p in sorted(hf_dir.rglob("*")):
    if p.is_file():
        add.append((str(p), f"assets/{A}/hf/{p.relative_to(hf_dir)}"))
api.batch_bucket_files(BUCKET, add=add)
print("uploaded", len(add), "files to", BUCKET, f"assets/{A}")

script = f"""set -exo pipefail
export HF_HOME=/tmp/hf HF_XET_HIGH_PERFORMANCE=1
mkdir -p /tmp/sd && cp -r /outputs/assets/{A}/. /tmp/sd/
python -c '
import yaml
cfg = yaml.safe_load(open("/tmp/sd/{CFG}"))
cfg["dataset"] = "/tmp/sd/hf"
cfg["chat_template"] = "/tmp/sd/{TPL}"
cfg["output_dir"] = "/outputs/checkpoints/{RUN}"
cfg["report_to"] = []
{EPOCHS}
{SEED}
yaml.safe_dump(cfg, open("/tmp/cfg.yaml", "w"))
'
mkdir -p /outputs/logs/{RUN}
PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True python scripts/training/sft.py /tmp/cfg.yaml 2>&1 | tee /outputs/logs/{RUN}/train.log
ls -la /outputs/checkpoints/{RUN}
echo DONE
"""
if args.dry_run:
    print(script)
    raise SystemExit(0)

job = run_job(image=IMAGE, command=["bash", "-c", script], flavor="h200", timeout=args.timeout,
              name=f"igym-{RUN}", env={"HF_HOME": "/tmp/hf"},
              secrets={"HF_TOKEN": os.environ["HF_TOKEN"]},
              volumes=[Volume(type="bucket", source=BUCKET, mount_path="/outputs")])
print("JOB", job.id, job.url)
