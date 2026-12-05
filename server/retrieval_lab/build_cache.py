from __future__ import annotations

"""
Build (or extend) the dense embedding cache for the current corpus, outside the server.

The interactive server must never pay a cold embedding build on its request path: with
`ADVISU_LAB_DENSE=true` and no cache for the current corpus fingerprint, the first request
would block for minutes. Run this once after every corpus change instead; the server then
memory-maps `outputs/retrieval_cache/<model>__<fingerprint>.npy` at start-up.

Rows whose (chunk_id, text) is unchanged are copied from an older cache of the same model
(see `DenseIndex._reusable_vectors`), so a new syllabus term re-encodes only its new chunks.

Usage (from server/):
    OMP_NUM_THREADS=8 MKL_NUM_THREADS=8 ../.venv/bin/python -m retrieval_lab.build_cache \\
        --model e5_small --device cpu

A JSON manifest with timing, device, thread count, row counts and the corpus fingerprint is
written next to the cache file. It contains no corpus text.
"""

import argparse
import json
import os
import platform
import sys
import time
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def _sha256(path: Path) -> str:
    import hashlib

    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default="e5_small", help="key of retrieval_lab.dense.DENSE_CONFIGS")
    ap.add_argument("--device", default="cpu", choices=["cpu", "mps", "cuda", "auto"])
    ap.add_argument("--threads", type=int, default=int(os.getenv("OMP_NUM_THREADS", "8")))
    args = ap.parse_args(argv)

    os.environ["RETRIEVAL_LAB_DEVICE"] = args.device
    import torch

    torch.set_num_threads(max(1, args.threads))

    from retrieval_lab.corpus import load_corpus
    from retrieval_lab.dense import DENSE_CONFIGS, DenseIndex

    corpus = load_corpus()
    cfg = DENSE_CONFIGS[args.model]
    started = time.perf_counter()
    index = DenseIndex(cfg, corpus)
    wall = time.perf_counter() - started
    manifest = {
        "model_key": cfg.name,
        "model_name": cfg.model_name,
        "corpus_fingerprint": corpus.fingerprint,
        "corpus_chunks": len(corpus),
        "cache_file": index.cache_path.name,
        "embedding_dim": int(index.embeddings.shape[1]) if index.embeddings.ndim == 2 else 0,
        "cache_bytes": int(index.cache_path.stat().st_size) if index.cache_path.exists() else 0,
        "cache_sha256": _sha256(index.cache_path) if index.cache_path.exists() else None,
        "device": args.device,
        "torch_threads": torch.get_num_threads(),
        "reused_rows": int(getattr(index, "reused_rows", 0)),
        "encode_seconds": round(float(getattr(index, "build_seconds", 0.0)), 2),
        "wall_seconds_incl_model_load": round(wall, 2),
        "already_cached": not hasattr(index, "build_seconds"),
        "machine": platform.machine(),
        "platform": platform.platform(),
        "torch": torch.__version__,
        "built_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    out = index.cache_path.with_suffix(".manifest.json")
    out.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(manifest, indent=2))
    return manifest


if __name__ == "__main__":
    main()
