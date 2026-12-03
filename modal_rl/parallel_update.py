"""torchrun entry point for one synchronous full-weight update."""
import gzip
import json
import os
import random
import sys
from pathlib import Path

import torch
import torch.distributed as dist

from experiment import train_batches, update


def main(root, step, parent, output, metrics):
    rank = int(os.environ["LOCAL_RANK"])
    torch.cuda.set_device(rank)
    dist.init_process_group("nccl", device_id=torch.device("cuda", rank))
    try:
        cache = root / "rollouts" / f"batch-{step:02d}-{parent}"
        rng = random.Random(768 + step - 1)
        groups = []
        for issue in train_batches()[step - 1]:
            group = []
            for _ in range(4):
                seed = rng.randrange(2**30)
                with gzip.open(cache / f"{issue}-{seed}.json.gz", "rt") as f:
                    ep = json.load(f)
                if ep["id"] != issue or ep["seed"] != seed:
                    raise ValueError("Cached trajectory mismatch")
                group.append(ep)
            groups.append(group)
        print(f"Rank {rank} loaded batch {step} on {torch.cuda.get_device_name()}", flush=True)
        result = update(root / parent, groups, output, root / parent / "optimizer.pt")
        if rank == 0:
            summaries = [{k: v for k, v in ep.items() if k != "turns"} for group in groups for ep in group]
            result["training_gpus"] = dist.get_world_size()
            metrics.write_text(json.dumps({"metrics": result, "episodes": summaries}))
        dist.barrier()
    finally:
        dist.destroy_process_group()


if __name__ == "__main__":
    main(Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3], Path(sys.argv[4]), Path(sys.argv[5]))
