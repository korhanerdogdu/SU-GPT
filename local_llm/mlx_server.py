"""OpenAI-compatible chat server for a local MLX model (Apple Silicon).

adviSU's provider adapter talks to this server exactly like a hosted OpenAI-compatible API, so the
pipeline, prompt and validators are unchanged. The server is deliberately small:

* one model, identified by an exact id; a request for another id is rejected (provider contract:
  exact model identity);
* one generation at a time (an 8 GB Mac cannot hold two KV caches next to a 3.5 GB model); other
  requests wait in line up to ``--queue-timeout`` seconds, then get a 503 with Retry-After;
* bounded context: prompts above ``--max-prompt-tokens`` are refused with a clear 400 rather than
  silently truncated; the KV cache is 8-bit quantized;
* memory safety: the model is loaded on first use and unloaded after ``--idle-unload`` seconds
  without requests; it refuses to load, and stops a running generation, when the system's free
  memory (kern.memorystatus_level) falls below a floor;
* greedy decoding at temperature 0 (the pipeline's measured decoding choice).

Only the standard library plus mlx / mlx-lm are used. Request and response bodies are never
logged; the log carries timings and token counts only.
"""
from __future__ import annotations

import argparse
import gc
import json
import logging
import subprocess
import threading
import time
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import mlx.core as mx
from mlx_lm import load, stream_generate
from mlx_lm.sample_utils import make_logits_processors, make_sampler

log = logging.getLogger("advisu-mlx")


def free_memory_percent() -> int:
    try:
        out = subprocess.run(
            ["sysctl", "-n", "kern.memorystatus_level"], capture_output=True, text=True, timeout=2
        )
        return int(out.stdout.strip())
    except Exception:  # pragma: no cover - non-macOS
        return 100


class LocalModel:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.model = None
        self.tokenizer = None
        self.lock = threading.Lock()  # one generation at a time
        self.state_lock = threading.Lock()
        self.last_used = time.monotonic()
        self.waiting = 0

    @property
    def loaded(self) -> bool:
        return self.model is not None

    def ensure_loaded(self) -> None:
        if self.model is not None:
            return
        level = free_memory_percent()
        if level < self.args.load_floor:
            raise MemoryError(
                f"not enough free memory to load the local model ({level}% free, "
                f"needs {self.args.load_floor}%)"
            )
        started = time.monotonic()
        self.model, self.tokenizer = load(self.args.model_path)
        log.info("loaded model in %.1fs (free memory %s%%)", time.monotonic() - started, free_memory_percent())

    def unload_if_idle(self) -> None:
        if self.model is None or self.lock.locked() or self.waiting:
            return
        if time.monotonic() - self.last_used < self.args.idle_unload:
            return
        with self.lock:
            self.model = None
            self.tokenizer = None
            gc.collect()
            mx.clear_cache()
        log.info("unloaded idle model (free memory %s%%)", free_memory_percent())

    def prompt_tokens(self, messages: list[dict[str, str]]) -> list[int]:
        assert self.tokenizer is not None
        return self.tokenizer.apply_chat_template(messages, add_generation_prompt=True)

    def generate(self, messages: list[dict[str, str]], max_tokens: int):
        """Yield (text_segment, finish_reason, usage) tuples; runs under self.lock."""
        self.ensure_loaded()
        prompt = self.prompt_tokens(messages)
        if len(prompt) > self.args.max_prompt_tokens:
            raise ValueError(
                f"prompt has {len(prompt)} tokens; the local model accepts at most "
                f"{self.args.max_prompt_tokens}"
            )
        sampler = make_sampler(temp=0.0)
        # Greedy decoding on a 3-bit 8B model falls into loops ("... ağırlıklarla yapılır" x20);
        # a mild repetition penalty over a short window breaks them without changing short answers.
        processors = make_logits_processors(
            repetition_penalty=self.args.repetition_penalty,
            repetition_context_size=self.args.repetition_context,
        ) if self.args.repetition_penalty and self.args.repetition_penalty != 1.0 else None
        completion = 0
        finish = None
        for response in stream_generate(
            self.model,
            self.tokenizer,
            prompt=prompt,
            max_tokens=max_tokens,
            sampler=sampler,
            logits_processors=processors,
            kv_bits=8,
            kv_group_size=64,
            quantized_kv_start=0,
            prefill_step_size=256,
        ):
            completion = response.generation_tokens
            finish = response.finish_reason
            self.last_stats = (len(prompt), response.prompt_tps, completion, response.generation_tps)
            if completion % 16 == 0 and free_memory_percent() < self.args.run_floor:
                log.warning("stopping generation: free memory below %s%%", self.args.run_floor)
                yield response.text, "length", (len(prompt), completion)
                return
            yield response.text, finish, (len(prompt), completion)
        self.last_used = time.monotonic()


def build_handler(engine: LocalModel, model_id: str):
    class Handler(BaseHTTPRequestHandler):
        server_version = "advisu-mlx/1"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:  # no bodies, no client details
            return

        def _json(self, status: int, payload: dict[str, Any], headers: dict[str, str] | None = None) -> None:
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        def _error(self, status: int, code: str, message: str, headers: dict[str, str] | None = None) -> None:
            self._json(status, {"error": {"code": code, "message": message, "type": code}}, headers)

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/health":
                self._json(200, {
                    "status": "ok",
                    "model": model_id,
                    "loaded": engine.loaded,
                    "busy": engine.lock.locked(),
                    "waiting": engine.waiting,
                    "free_memory_percent": free_memory_percent(),
                })
            elif self.path == "/v1/models":
                self._json(200, {"object": "list", "data": [{"id": model_id, "object": "model", "owned_by": "local"}]})
            else:
                self._error(404, "not_found", "unknown path")

        def do_POST(self) -> None:  # noqa: N802
            if self.path != "/v1/chat/completions":
                self._error(404, "not_found", "unknown path")
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
                if length <= 0 or length > 2_000_000:
                    raise ValueError("invalid body size")
                body = json.loads(self.rfile.read(length))
                if body.get("model") != model_id:
                    self._error(400, "model_not_found", f"this server only serves {model_id}")
                    return
                messages = [
                    {"role": str(m["role"]), "content": str(m.get("content") or "")}
                    for m in body.get("messages") or []
                ]
                if not messages:
                    raise ValueError("messages are required")
                max_tokens = max(1, min(int(body.get("max_tokens") or 1024), engine.args.max_new_tokens))
                stream = bool(body.get("stream"))
            except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
                self._error(400, "invalid_request", str(exc)[:200])
                return

            engine.waiting += 1
            acquired = engine.lock.acquire(timeout=engine.args.queue_timeout)
            engine.waiting -= 1
            if not acquired:
                self._error(503, "busy", "the local model is answering another question", {"Retry-After": "10"})
                return
            started = time.monotonic()
            request_id = f"chatcmpl-{uuid.uuid4().hex[:20]}"
            try:
                engine.last_used = time.monotonic()
                if stream:
                    self._stream(messages, max_tokens, request_id)
                else:
                    self._complete(messages, max_tokens, request_id)
            except MemoryError as exc:
                self._error(503, "insufficient_memory", str(exc), {"Retry-After": "30"})
            except ValueError as exc:
                self._error(400, "context_length_exceeded", str(exc))
            except (BrokenPipeError, ConnectionResetError):
                log.info("client disconnected")
            except Exception:  # pragma: no cover - defensive
                log.exception("generation failed")
                try:
                    self._error(500, "generation_failed", "the local model failed to answer")
                except Exception:
                    pass
            finally:
                engine.last_used = time.monotonic()
                engine.lock.release()
                stats = getattr(engine, "last_stats", None)
                if stats:
                    log.info(
                        "request done in %.1fs: prompt %d tok @ %.0f tok/s, completion %d tok @ %.1f tok/s, free memory %s%%",
                        time.monotonic() - started, stats[0], stats[1], stats[2], stats[3], free_memory_percent(),
                    )
                else:
                    log.info("request done in %.1fs", time.monotonic() - started)
                engine.last_stats = None

        def _complete(self, messages, max_tokens, request_id) -> None:
            parts: list[str] = []
            finish, usage = "stop", (0, 0)
            for text, reason, usage in engine.generate(messages, max_tokens):
                parts.append(text)
                if reason:
                    finish = reason
            self._json(200, {
                "id": request_id,
                "object": "chat.completion",
                "created": int(time.time()),
                "model": model_id,
                "choices": [{"index": 0, "message": {"role": "assistant", "content": "".join(parts)}, "finish_reason": finish}],
                "usage": {"prompt_tokens": usage[0], "completion_tokens": usage[1], "total_tokens": usage[0] + usage[1]},
            })

        def _stream(self, messages, max_tokens, request_id) -> None:
            # Load and validate before committing to a 200 so errors stay real HTTP errors.
            engine.ensure_loaded()
            prompt_len = len(engine.prompt_tokens(messages))
            if prompt_len > engine.args.max_prompt_tokens:
                raise ValueError(
                    f"prompt has {prompt_len} tokens; the local model accepts at most {engine.args.max_prompt_tokens}"
                )
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True

            def send(payload: dict[str, Any]) -> None:
                self.wfile.write(f"data: {json.dumps(payload)}\n\n".encode())
                self.wfile.flush()

            base = {"id": request_id, "object": "chat.completion.chunk", "created": int(time.time()), "model": model_id}
            finish, usage = "stop", (prompt_len, 0)
            for text, reason, usage in engine.generate(messages, max_tokens):
                if text:
                    send({**base, "choices": [{"index": 0, "delta": {"content": text}, "finish_reason": None}]})
                if reason:
                    finish = reason
            send({**base, "choices": [{"index": 0, "delta": {}, "finish_reason": finish}],
                  "usage": {"prompt_tokens": usage[0], "completion_tokens": usage[1], "total_tokens": usage[0] + usage[1]}})
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-path", required=True)
    parser.add_argument("--model-id", default="llama-3.1-8b-instruct-mlx")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8081)
    parser.add_argument("--max-prompt-tokens", type=int, default=6144)
    parser.add_argument("--max-new-tokens", type=int, default=1024)
    parser.add_argument("--queue-timeout", type=float, default=240.0)
    parser.add_argument("--idle-unload", type=float, default=900.0)
    parser.add_argument("--load-floor", type=int, default=30, help="min free memory %% to load")
    parser.add_argument("--run-floor", type=int, default=5, help="stop generating below this free %%")
    parser.add_argument("--cache-limit-mb", type=int, default=256)
    parser.add_argument("--repetition-penalty", type=float, default=1.1)
    parser.add_argument("--repetition-context", type=int, default=64)
    args = parser.parse_args()
    if args.host not in {"127.0.0.1", "localhost", "::1"}:
        parser.error("the local model server only binds to loopback")

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    mx.set_cache_limit(args.cache_limit_mb * 1024 * 1024)
    engine = LocalModel(args)

    def janitor() -> None:
        while True:
            time.sleep(30)
            try:
                engine.unload_if_idle()
            except Exception:  # pragma: no cover
                log.exception("idle unload failed")

    threading.Thread(target=janitor, daemon=True).start()
    server = ThreadingHTTPServer((args.host, args.port), build_handler(engine, args.model_id))
    log.info("serving %s on http://%s:%s", args.model_id, args.host, args.port)
    server.serve_forever()


if __name__ == "__main__":
    main()
