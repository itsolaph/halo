"""Launch Halo 1.3.0 Environmental GRPO on Hugging Face Jobs (N vLLM servers + Trainer in one network group).

Automatically cancels all vLLM rollout jobs when the trainer exits (success or failure) via an EXIT trap.

Usage (with HF_TOKEN and WHITECIRCLE_API_KEY in env):
  uv run --no-project --with "huggingface_hub>=1.8.0" python3 scripts/hf_launch_grpo.py \
    --mode full --num-vllm 2 --vllm-flavor h200 --trainer-flavor h200x2 --timeout 4h \
    --config-in-bucket /outputs/configs/gemma4-26b-a4b-invariantgym-grpo-full.yaml
"""

from __future__ import annotations

import argparse
import os
import time
from huggingface_hub import Volume, run_job

BUCKET = "olaphlol/halo-runs"
VLLM_IMAGE = "public.ecr.aws/whitecircle/halo:vllm-0.32.0-1.3.0"
TRAINER_IMAGE = "public.ecr.aws/whitecircle/halo:hopper-1.3.0"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["pilot", "full"], default="full")
    ap.add_argument("--model", default="google/gemma-4-26B-A4B-it")
    ap.add_argument("--config-in-bucket", default="/outputs/configs/gemma4-26b-a4b-invariantgym-grpo-full.yaml")
    ap.add_argument("--num-vllm", type=int, default=2)
    ap.add_argument("--vllm-flavor", default="h200")
    ap.add_argument("--trainer-flavor", default="h200x2")
    ap.add_argument("--timeout", default="4h")
    ap.add_argument("--max-steps", type=int, default=None)
    ap.add_argument("--output-dir", default=None)
    args = ap.parse_args()

    hf_token = os.environ["HF_TOKEN"]
    wc_key = os.environ["WHITECIRCLE_API_KEY"]

    nproc_map = {"h200": 1, "h200x2": 2, "h200x4": 4, "h200x8": 8}
    nproc = nproc_map[args.trainer_flavor]
    vllm_tp = nproc_map[args.vllm_flavor]

    run_tag = f"{args.mode}-{int(time.time()) % 100000}"
    net_group = f"igym-grpo-{run_tag}"
    volumes = [Volume(type="bucket", source=BUCKET, mount_path="/outputs")]

    vllm_jobs = []
    vllm_aliases = []
    for idx in range(args.num_vllm):
        alias = f"vllm{idx}"
        vllm_aliases.append(alias)
        vllm_cmd = f"""set -ex
echo "=== Starting Halo vLLM 0.32.0 rollout server ({alias}) ==="
echo "HF_NETWORK_GROUP_PREFIX=${{HF_NETWORK_GROUP_PREFIX:-}}"
ls -lh /outputs/jinja-templates/gemma4/gemma4-reasoning-effort.jinja
exec vllm serve {args.model} \\
  --port 8000 \\
  --tensor-parallel-size {vllm_tp} \\
  --gpu-memory-utilization 0.85 \\
  --dtype auto \\
  --weight-transfer-config '{{"backend":"nccl"}}' \\
  --moe-backend triton \\
  --return-tokens-as-token-ids \\
  --logprobs-mode processed_logprobs \\
  --enable-prefix-caching \\
  --chat-template /outputs/jinja-templates/gemma4/gemma4-reasoning-effort.jinja \\
  --reasoning-parser gemma4
"""
        vj = run_job(
            image=VLLM_IMAGE,
            command=["bash", "-lc", vllm_cmd],
            flavor=args.vllm_flavor,
            timeout=args.timeout,
            name=f"igym-{alias}-{run_tag}",
            network_group=net_group,
            network_aliases=[alias],
            env={
                "VLLM_SERVER_DEV_MODE": "1",
                "NCCL_DEBUG": "WARN",
                "OMP_NUM_THREADS": "2",
                "OPENBLAS_NUM_THREADS": "1",
                "MKL_NUM_THREADS": "1",
                "HF_HOME": "/tmp/hf",
                "HF_XET_HIGH_PERFORMANCE": "1",
            },
            secrets={"HF_TOKEN": hf_token},
            volumes=volumes,
        )
        vllm_jobs.append(vj)
        print(f"VLLM_{idx}_JOB_ID: {vj.id}")
        print(f"VLLM_{idx}_JOB_URL: {vj.url}")

    vllm_ids_csv = ",".join(j.id for j in vllm_jobs)
    aliases_csv = ",".join(vllm_aliases)

    override_lines = []
    if args.max_steps is not None:
        override_lines.append(f"cfg['max_steps'] = {args.max_steps}")
    if args.output_dir is not None:
        override_lines.append(f"cfg['output_dir'] = {args.output_dir!r}")
    if nproc == 4:
        override_lines.append("cfg['gradient_accumulation_steps'] = 8")
    overrides_py = "\n".join(override_lines)

    trainer_cmd = f"""set -ex
cleanup() {{
  echo "=== EXIT trap: cancelling vLLM jobs ${{VLLM_JOB_IDS}} ==="
  python -c "import os; from huggingface_hub import HfApi; api=HfApi(); [api.cancel_job(job_id=j) for j in os.environ['VLLM_JOB_IDS'].split(',') if j]" || true
}}
trap cleanup EXIT

echo "=== 1. Unpack InvariantGym bundle and patch Halo registry ==="
mkdir -p /tmp/invariantgym
tar -xzf /outputs/assets/grpo_bundle.tar.gz -C /tmp/invariantgym
cd /workspace
git apply /tmp/invariantgym/halo-patch/0001-register-invariant-gym.patch || python - << 'PY'
from pathlib import Path
p = Path("/workspace/halo/environments/registry.py")
src = p.read_text()
if "invariant_gym" not in src:
    src += '''

def _register_invariant_gym():
    try:
        from invariantgym.halo_env import InvariantGymEnvironment
    except ImportError:
        return
    register_environment("invariant_gym", lambda c: InvariantGymEnvironment(**c))

_register_invariant_gym()
'''
    p.write_text(src)
    print("Patched halo/environments/registry.py via Python append")
else:
    print("invariant_gym already registered in halo/environments/registry.py")
PY
uv pip install --system --no-deps -e /tmp/invariantgym || pip install --no-deps -e /tmp/invariantgym

echo "=== 2. Install Foundry and pre-cache solc 0.8.28 ==="
curl -L https://foundry.paradigm.xyz | bash
export PATH="$HOME/.foundry/bin:$PATH"
"$HOME/.foundry/bin/foundryup"
mkdir -p /tmp/invariantgym/template/src
echo 'pragma solidity 0.8.28; contract _Init {{}}' > /tmp/invariantgym/template/src/_Init.sol
FOUNDRY_OFFLINE=false forge build --root /tmp/invariantgym/template --use 0.8.28
rm -f /tmp/invariantgym/template/src/_Init.sol

export INVARIANTGYM_TARGETS=/tmp/invariantgym/targets
echo "=== 3. Smoke test grader (offline forge + solc 0.8.28) ==="
python /tmp/invariantgym/tests/smoke_counter.py

echo "=== 3b. Start single shared local Ray head ==="
ray start --head --port=6379 --include-dashboard=false --object-store-memory=2000000000

echo "=== 4. Patch GRPO config with HF network group hostnames ==="
python - << 'PY'
import os, yaml
p = "{args.config_in_bucket}"
cfg = yaml.safe_load(open(p))
prefix = os.environ.get("HF_NETWORK_GROUP_PREFIX", "")
aliases = [a for a in "{aliases_csv}".split(",") if a]
trainer_host = prefix + "trainer"
cfg["model_name_or_path"] = "{args.model}"
cfg["ray_address"] = "127.0.0.1:6379"
cfg["rollout_sync_topology"] = "per_server"
cfg["rollout_server_configs"] = [
    {{"url": f"http://{{prefix}}{{alias}}:8000", "group_port": 51216 + idx, "group_host": trainer_host}}
    for idx, alias in enumerate(aliases)
]
{overrides_py}
yaml.safe_dump(cfg, open("/tmp/grpo_run.yaml", "w"), sort_keys=False)
print("=== Resolved /tmp/grpo_run.yaml ===")
print(open("/tmp/grpo_run.yaml").read())
PY

echo "=== 5. Wait for all vLLM rollout servers to be healthy ==="
IFS=',' read -ra ALIAS_ARR <<< "{aliases_csv}"
for alias in "${{ALIAS_ARR[@]}}"; do
  HOST="${{HF_NETWORK_GROUP_PREFIX:-}}${{alias}}"
  for i in $(seq 1 120); do
    if curl -sf "http://${{HOST}}:8000/health" >/dev/null 2>&1; then
      echo "vLLM ${{HOST}} is healthy after $((i*10))s!"
      break
    fi
    echo "Waiting for http://${{HOST}}:8000/health ($i/120)..."
    sleep 10
  done
  curl -sf "http://${{HOST}}:8000/health"
done

echo "=== 6. Launch Halo 1.3.0 Environmental GRPO (nproc={nproc}, vllm={args.num_vllm}) ==="
export DIST_NCCL_TIMEOUT_MINUTES=60
torchrun --nproc_per_node={nproc} scripts/training/grpo/environmental.py /tmp/grpo_run.yaml
"""

    trainer_job = run_job(
        image=TRAINER_IMAGE,
        command=["bash", "-lc", trainer_cmd],
        flavor=args.trainer_flavor,
        timeout=args.timeout,
        name=f"igym-trainer-{run_tag}",
        network_group=net_group,
        network_aliases=["trainer"],
        env={
            "VLLM_JOB_IDS": vllm_ids_csv,
            "PYTORCH_CUDA_ALLOC_CONF": "expandable_segments:True",
            "DIST_NCCL_TIMEOUT_MINUTES": "60",
            "NCCL_DEBUG": "WARN",
            "OMP_NUM_THREADS": "2",
            "OPENBLAS_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
            "HF_HOME": "/tmp/hf",
            "HF_XET_HIGH_PERFORMANCE": "1",
        },
        secrets={
            "HF_TOKEN": hf_token,
            "WHITECIRCLE_API_KEY": wc_key,
        },
        volumes=volumes,
    )
    print(f"TRAINER_JOB_ID: {trainer_job.id}")
    print(f"TRAINER_JOB_URL: {trainer_job.url}")
    print(f"NETWORK_GROUP: {net_group}")


if __name__ == "__main__":
    main()
