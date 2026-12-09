# Local runtime: Llama 3.1 8B Instruct on MLX

Local development, tests and evaluation use a local generator, so they never spend the hosted
provider's daily allowance. Groq is used only when a student picks it in the model picker (and only
if `GROQ_API_KEY` is configured); there is no automatic fallback from local to hosted.

## Components

| File | Role |
|---|---|
| `mlx_server.py` | OpenAI-compatible server on `127.0.0.1:8081` (`/health`, `/v1/models`, `/v1/chat/completions`, streaming) |
| `advisuctl.sh` | user-level launchd agents for MongoDB, the model server, the API and the web build |
| `stream_quantize.py` | memory-bounded quantization of the Hugging Face safetensors (one tensor at a time) |
| `memguard.sh` | kills a job when free memory drops below a floor |
| `heavy.sh` | runs heavy jobs one at a time (directory lock) |

## Model

Source: the official `meta-llama/Llama-3.1-8B-Instruct` bf16 safetensors (4 shards, chat template
in `tokenizer_config.json`). Runtime: MLX 3-bit, group size 64 (3.5 GB), at
`~/models/Llama-3.1-8B-Instruct-mlx-3bit`.

```bash
QBITS=3 local_llm/memguard.sh 12 ~/models/logs/quantize.log \
  ~/models/.mlx-venv/bin/python local_llm/stream_quantize.py \
  ~/models/Llama-3.1-8B-Instruct ~/models/Llama-3.1-8B-Instruct-mlx-3bit
```

Why 3-bit: on an 8 GB M2 the 4-bit build (4.5 GB) left 8% free memory and swapped down to
2 tok/s; 3-bit decodes at 17-20 tok/s and prefills at 30-90 tok/s depending on memory pressure.
`mlx_lm.convert` loads the whole model before saving and crashed the machine once; the streaming
quantizer keeps peak memory near one tensor.

Decoding: greedy (temperature 0), repetition penalty 1.1 over 64 tokens, 8-bit KV cache, prompt
limit 6,144 tokens, 512 new tokens through the API (`LOCAL_LLM_MAX_TOKENS`). The server refuses to
load below 30% free memory, stops a generation below 5%, unloads after 15 idle minutes and answers
`503 busy` with `Retry-After` when a request waits too long.

The local generator uses the compact prompt `local_compact_v1` (`server/modules/llm.py`); the
frozen, hash-bound application prompt still serves every hosted provider. Answers then go through
the same grounding, sentence pruning and confidence admission as hosted answers.

## Service commands

```bash
local_llm/advisuctl.sh install      # write the agents and start them
local_llm/advisuctl.sh status
local_llm/advisuctl.sh restart api  # mongo | llm | api | web
local_llm/advisuctl.sh logs llm
local_llm/advisuctl.sh stop
local_llm/advisuctl.sh uninstall
```

Site: <http://127.0.0.1:5173> (production build served by `vite preview`; rebuild with
`cd frontend && npm run build`, then `advisuctl.sh restart web`). Logs: `~/advisu-runtime/logs/`.
MongoDB 7 runs natively (`brew install mongodb-community@7.0`) with data in
`~/advisu-runtime/mongo-data`; the compose `mongo` service is an alternative when Docker is running.

## Evaluation without blocking the chat

`server/evaluation/local_generation_benchmark.py` waits until the model is idle before each item
and pauses between items, so a student's question waits for at most one evaluation item. Run heavy
jobs one at a time:

```bash
cd server && ../local_llm/heavy.sh ../local_llm/memguard.sh 6 ~/advisu-runtime/logs/eval.log \
  ../.venv/bin/python -m evaluation.local_generation_benchmark generate --split dev
```
