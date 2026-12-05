"""Stage A chain: wait for the three retrain jobs, check checkpoint-12 exists for each, launch the retrain eval,
then wait for both eval jobs and pull their rows to selfdistill/stageA/.

  HF_TOKEN=... python -u selfdistill/stageA_chain.py
"""
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from huggingface_hub import HfApi

HERE = Path(__file__).resolve().parent.parent
BUCKET = "olaphlol/halo-runs"
api = HfApi(token=os.environ["HF_TOKEN"])
ids = lambda p: re.findall(r"JOB (\w{24})", (HERE / "selfdistill" / p).read_text())  # noqa: E731
train, general = ids("retrain_jobs.txt"), ids("stageA_general_job.txt")
print("train", train, "general", general, flush=True)


def wait(jobs, cap=3 * 3600):
    t0 = time.time()
    while time.time() - t0 < cap:
        st = {j: api.inspect_job(job_id=j).status.stage for j in jobs}
        if all(s not in ("RUNNING", "SCHEDULING") for s in st.values()):
            return st
        time.sleep(90)
    return st


st = wait(train)
print(time.strftime("%H:%M"), "train jobs:", st, flush=True)
ok = []
for s in (42, 1, 2):
    files = [f.path for f in api.list_bucket_tree(BUCKET, prefix=f"checkpoints/sft-selfdistill-s{s}/checkpoint-12",
                                                   recursive=True)]
    ok.append(any(p.endswith("adapter_model.safetensors") for p in files))
    print("seed", s, "checkpoint-12 adapter:", ok[-1], flush=True)
if not all(ok):
    print("MISSING CHECKPOINT: retrain eval not launched")
    sys.exit(2)
out = subprocess.run([sys.executable, "-u", str(HERE / "hf_eval_stageA.py"), "--what", "retrain", "--timeout", "90m"],
                     capture_output=True, text=True)
print(out.stdout[-600:], out.stderr[-600:], flush=True)
(HERE / "selfdistill" / "stageA_retrain_job.txt").write_text(out.stdout)
rjob = re.findall(r"JOB (\w{24})", out.stdout)
st = wait(rjob + general)
print(time.strftime("%H:%M"), "eval jobs:", st, flush=True)
dest = HERE / "selfdistill" / "stageA"
for prefix in ("evals/stageA_general_", "evals/stageA_retrain_"):
    files = [f.path for f in api.list_bucket_tree(BUCKET, prefix=prefix.rsplit("/", 1)[0], recursive=True)
             if f.path.startswith(prefix) and not f.path.endswith("vllm.log")]
    pairs = [(p, str(dest / p.split("/", 2)[2])) for p in files]
    for _, d in pairs:
        Path(d).parent.mkdir(parents=True, exist_ok=True)
    if pairs:
        api.download_bucket_files(BUCKET, files=pairs)
    print(prefix, len(pairs), "files", flush=True)
print("CHAIN DONE")
