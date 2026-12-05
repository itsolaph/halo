"""Print how many round-2 epoch checkpoints with adapter weights are in the bucket. Reads only."""
import os

from huggingface_hub import HfApi

api = HfApi(token=os.environ["HF_TOKEN"])
ck = sorted({f.path.split("/")[2] for f in api.list_bucket_tree("olaphlol/halo-runs", prefix="checkpoints/sft-selfdistill-r2/",
                                                               recursive=True)
             if getattr(f, "path", "").endswith("adapter_model.safetensors")})
print(len(ck), " ".join(ck))
