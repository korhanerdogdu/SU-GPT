"""Memory-bounded MLX quantization (QBITS=3 or 4, default 4) of a Hugging Face Llama checkpoint.

Why: `mlx_lm.convert` materialises the whole model before saving. On an 8 GB Mac that exhausted
memory (Metal timeout once, a full system crash once). This script reads one tensor at a time
from the safetensors files (header + byte range, no full-file load), quantizes it on the CPU and
flushes output shards of ~512 MB, so peak memory stays near the largest single tensor (~1 GB).

Output layout matches mlx_lm: config.json gains {"quantization": {"group_size", "bits"}} and
every quantized Linear/Embedding stores weight/scales/biases; mlx_lm.load quantizes exactly the
modules whose ".scales" are present.

Resumable: shards already written (listed in progress.json) are skipped.
"""
import gc, json, os, shutil, struct, sys, time
import numpy as np
import mlx.core as mx

mx.set_default_device(mx.cpu)
GROUP, BITS = 64, int(os.environ.get("QBITS", "4"))
FLUSH_BYTES = 512 * 1024 * 1024
SRC, DST = sys.argv[1], sys.argv[2]
os.makedirs(DST, exist_ok=True)
progress_path = os.path.join(DST, "progress.json")
progress = json.load(open(progress_path)) if os.path.exists(progress_path) else {"done": [], "weight_map": {}, "shard": 0}

def header(path):
    with open(path, "rb") as f:
        n = struct.unpack("<Q", f.read(8))[0]
        return json.loads(f.read(n)), 8 + n

def read_tensor(path, base, meta):
    start, end = meta["data_offsets"]
    with open(path, "rb") as f:
        f.seek(base + start)
        raw = f.read(end - start)
    assert meta["dtype"] == "BF16", meta["dtype"]
    arr = np.frombuffer(raw, dtype=np.uint16).reshape(meta["shape"])
    return mx.array(arr).view(mx.bfloat16)

def should_quantize(name, shape):
    return name.endswith(".weight") and len(shape) == 2 and shape[-1] % GROUP == 0 and (
        "proj" in name or "embed_tokens" in name or name.startswith("lm_head"))

pending, pending_bytes = {}, 0
def flush():
    global pending, pending_bytes
    if not pending:
        return
    progress["shard"] += 1
    fname = f"model-{progress['shard']:05d}.safetensors"
    mx.save_safetensors(os.path.join(DST, fname), pending, metadata={"format": "mlx"})
    for k in pending:
        progress["weight_map"][k] = fname
    pending, pending_bytes = {}, 0
    gc.collect()

index = json.load(open(os.path.join(SRC, "model.safetensors.index.json")))
shards = sorted(set(index["weight_map"].values()))
t0 = time.time()
for shard in shards:
    path = os.path.join(SRC, shard)
    hdr, base = header(path)
    names = [n for n in hdr if n != "__metadata__"]
    for name in sorted(names):
        if name in progress["done"] or "rotary_emb.inv_freq" in name:
            continue
        meta = hdr[name]
        w = read_tensor(path, base, meta)
        if should_quantize(name, meta["shape"]):
            wq, scales, biases = mx.quantize(w, group_size=GROUP, bits=BITS)
            stem = name[: -len(".weight")]
            out = {f"{stem}.weight": wq, f"{stem}.scales": scales.astype(mx.bfloat16), f"{stem}.biases": biases.astype(mx.bfloat16)}
        else:
            out = {name: w}
        mx.eval(*out.values())
        for k, v in out.items():
            pending[k] = v
            pending_bytes += v.nbytes
        del w, out
        progress["done"].append(name)
        if pending_bytes >= FLUSH_BYTES:
            flush()
            json.dump(progress, open(progress_path, "w"))
            print(f"{time.time()-t0:6.0f}s shard {progress['shard']} ({len(progress['done'])} tensors)", flush=True)
flush()
json.dump(progress, open(progress_path, "w"))

total = sum(os.path.getsize(os.path.join(DST, f)) for f in set(progress["weight_map"].values()))
json.dump({"metadata": {"total_size": total}, "weight_map": dict(sorted(progress["weight_map"].items()))},
          open(os.path.join(DST, "model.safetensors.index.json"), "w"), indent=2)
cfg = json.load(open(os.path.join(SRC, "config.json")))
cfg["quantization"] = {"group_size": GROUP, "bits": BITS}
cfg["quantization_config"] = cfg["quantization"]
json.dump(cfg, open(os.path.join(DST, "config.json"), "w"), indent=2)
for f in ("tokenizer.json", "tokenizer_config.json", "special_tokens_map.json", "generation_config.json", "LICENSE", "USE_POLICY.md"):
    shutil.copy(os.path.join(SRC, f), os.path.join(DST, f))
os.remove(progress_path)
print(f"done in {time.time()-t0:.0f}s, {total/1e9:.2f} GB", flush=True)
