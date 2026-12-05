from __future__ import annotations

"""Intent-v2 model comparison on the frozen family-split dataset.

Protocol (preregistered in docs/intent_benchmark_202612.md §3 before the first dev run):

* every candidate is fit on ``train`` only; hyper-parameters, temperature and the abstention
  threshold are chosen on ``dev`` only;
* the integration winner is chosen on dev by ``SELECTION_RULE``;
* ``test`` is evaluated once, after the selection file exists; the run refuses a second test
  evaluation unless ``--force-retest`` is given, and records that it was forced;
* artifacts hold metrics, row ids and digests only -- never utterance text or model output.

Stages::

    .venv/bin/python server/evaluation/benchmark_intent_v2.py --stage dev
    .venv/bin/python server/evaluation/benchmark_intent_v2.py --stage test
    .venv/bin/python server/evaluation/benchmark_intent_v2.py --stage export   # winner artifact
    .venv/bin/python server/evaluation/benchmark_intent_v2.py --stage llm-reference

The LLM zero/few-shot reference is ineligible for selection, so it runs as its own stage after the
single test look (addendum 2 in the report): a provider daily cap then leaves it BLOCKED without
forcing a second test evaluation of the eligible candidates.
"""

import argparse
import gc
import hashlib
import json
import os
import platform
import random
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evaluation.intent_v2_dataset import LABELS, DEFINITIONS, FROZEN_PATH, MANIFEST_PATH, load_rows  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "outputs" / "intent_v2"
CACHE_DIR = OUT_DIR / "cache"
DEV_RESULTS = OUT_DIR / "dev_results.json"
SELECTION_PATH = ROOT / "data" / "benchmark" / "intent_v2" / "model_selection.json"
TEST_RESULTS = OUT_DIR / "test_results.json"
TEST_LOCK = OUT_DIR / "test_touched.json"
RUN_MANIFEST = OUT_DIR / "manifest.json"
ARTIFACT_PATH = ROOT / "server" / "models" / "intent_v2_classifier.joblib"

LABEL_INDEX = {label: i for i, label in enumerate(LABELS)}
LEGACY_TO_V2 = {
    "mezuniyet_durumu": "graduation_status",
    "ders_onerisi": "course_recommendation",
    "calisma_plani": "study_plan",
    "major_secimi": "major_selection",
    "alanda_ozellesme": "specialization",
    "ders_ayrintisi": "course_detail",
    "diger": "other",
}
ENCODERS = {
    "minilm": ("sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2", ""),
    "e5-small": ("intfloat/multilingual-e5-small", "query: "),
    "e5-base": ("intfloat/multilingual-e5-base", "query: "),
}
SEEDS = (13, 42, 2026)
C_GRID = (0.3, 1.0, 3.0, 10.0, 30.0, 100.0)
K_GRID = (1, 3, 5, 7, 9)
TAU_GRID = tuple(round(x, 2) for x in np.arange(0.0, 0.96, 0.05))
BOOTSTRAP = 2000
ABSTAIN_LABEL = "other"

#: Cost order used by the tie-break (lower = cheaper to ship and run).
COST_RANK = {
    "tfidf_lr": 0,
    "knn_minilm": 1, "lr_minilm": 1,
    "knn_e5-small": 2, "lr_e5-small": 2,
    "knn_e5-base": 3, "lr_e5-base": 3,
    "setfit_minilm": 5, "ft_top4_minilm": 5, "ft_full_minilm": 6,
}
SELECTION_RULE = (
    "Eligible: every non-LLM candidate (an LLM call per routed question would consume the "
    "student's provider allowance and add ~1 s; it is a reference only). Primary: dev macro-F1 of "
    "the full routing stack (guards + candidate at its dev-calibrated threshold and dev-chosen "
    "stack mode; amendment 1, made after the first dev plumbing run and before any test look, "
    "added the stack mode to the dev-tuned configuration). Tie-break: among "
    "candidates within 0.01 of the best primary score, prefer the lowest COST_RANK; then the higher "
    "standalone dev macro-F1. The winner must beat the shipped classifier's stack dev macro-F1."
)


# ----------------------------------------------------------------------------------- metrics
def macro_f1(gold: list[str], pred: list[str]) -> float:
    from sklearn.metrics import f1_score

    return float(f1_score(gold, pred, labels=list(LABELS), average="macro", zero_division=0))


def per_class_f1(gold: list[str], pred: list[str]) -> dict[str, float]:
    from sklearn.metrics import f1_score

    values = f1_score(gold, pred, labels=list(LABELS), average=None, zero_division=0)
    return {label: round(float(v), 4) for label, v in zip(LABELS, values)}


def recall_of(gold: list[str], pred: list[str], label: str) -> float:
    hits = [p == label for g, p in zip(gold, pred) if g == label]
    return float(sum(hits) / len(hits)) if hits else float("nan")


def ece(confidence: np.ndarray, correct: np.ndarray, bins: int = 10) -> float:
    total = len(confidence)
    error = 0.0
    edges = np.linspace(0.0, 1.0, bins + 1)
    for low, high in zip(edges[:-1], edges[1:]):
        mask = (confidence >= low) & ((confidence < high) | (high == 1.0) & (confidence <= high))
        if mask.any():
            error += mask.sum() / total * abs(confidence[mask].mean() - correct[mask].mean())
    return float(error)


def reliability_bins(confidence: np.ndarray, correct: np.ndarray, bins: int = 10) -> list[dict]:
    rows = []
    edges = np.linspace(0.0, 1.0, bins + 1)
    for low, high in zip(edges[:-1], edges[1:]):
        mask = (confidence >= low) & ((confidence < high) | (high == 1.0) & (confidence <= high))
        if mask.any():
            rows.append({
                "bin": f"{low:.1f}-{high:.1f}", "n": int(mask.sum()),
                "mean_confidence": round(float(confidence[mask].mean()), 4),
                "accuracy": round(float(correct[mask].mean()), 4),
            })
    return rows


def fit_temperature(probs: np.ndarray, gold_idx: np.ndarray) -> float:
    logits = np.log(np.clip(probs, 1e-12, 1.0))
    best_t, best_nll = 1.0, float("inf")
    for t in np.exp(np.linspace(np.log(0.05), np.log(20.0), 400)):
        scaled = logits / t
        scaled -= scaled.max(axis=1, keepdims=True)
        log_p = scaled - np.log(np.exp(scaled).sum(axis=1, keepdims=True))
        nll = -log_p[np.arange(len(gold_idx)), gold_idx].mean()
        if nll < best_nll:
            best_t, best_nll = float(t), float(nll)
    return best_t


def apply_temperature(probs: np.ndarray, t: float) -> np.ndarray:
    logits = np.log(np.clip(probs, 1e-12, 1.0)) / t
    logits -= logits.max(axis=1, keepdims=True)
    e = np.exp(logits)
    return e / e.sum(axis=1, keepdims=True)


def decide(probs: np.ndarray, tau: float) -> list[str]:
    out = []
    for row in probs:
        idx = int(row.argmax())
        out.append(LABELS[idx] if row[idx] >= tau else ABSTAIN_LABEL)
    return out


def cluster_bootstrap(rows: list[dict], preds: dict[str, list[str]], *, seed: int = 0) -> dict:
    """Family-cluster bootstrap CIs (rows of one paraphrase family are not independent)."""
    rng = np.random.default_rng(seed)
    families = sorted({r["family"] for r in rows})
    index_by_family: dict[str, list[int]] = {}
    for i, r in enumerate(rows):
        index_by_family.setdefault(r["family"], []).append(i)
    gold = [r["label"] for r in rows]
    samples: dict[str, list[float]] = {name: [] for name in preds}
    accs: dict[str, list[float]] = {name: [] for name in preds}
    oos: dict[str, list[float]] = {name: [] for name in preds}
    for _ in range(BOOTSTRAP):
        chosen = rng.choice(len(families), size=len(families), replace=True)
        idx = [i for c in chosen for i in index_by_family[families[c]]]
        g = [gold[i] for i in idx]
        for name, pred in preds.items():
            p = [pred[i] for i in idx]
            samples[name].append(macro_f1(g, p))
            accs[name].append(float(np.mean([a == b for a, b in zip(g, p)])))
            oos[name].append(recall_of(g, p, "out_of_scope"))
    out = {}
    for name in preds:
        arr = np.array(samples[name])
        o = np.array([v for v in oos[name] if not np.isnan(v)])
        out[name] = {
            "macro_f1_ci95": [round(float(np.percentile(arr, 2.5)), 4), round(float(np.percentile(arr, 97.5)), 4)],
            "accuracy_ci95": [round(float(np.percentile(accs[name], 2.5)), 4), round(float(np.percentile(accs[name], 97.5)), 4)],
            "oos_recall_ci95": [round(float(np.percentile(o, 2.5)), 4), round(float(np.percentile(o, 97.5)), 4)] if len(o) else None,
            "_samples": arr,
        }
    return out


def paired_difference(a: np.ndarray, b: np.ndarray) -> dict:
    diff = a - b
    return {
        "mean": round(float(diff.mean()), 4),
        "ci95": [round(float(np.percentile(diff, 2.5)), 4), round(float(np.percentile(diff, 97.5)), 4)],
        "p_le_0": round(float((diff <= 0).mean()), 4),
    }


def mcnemar_exact(gold: list[str], a: list[str], b: list[str]) -> dict:
    """Exact two-sided McNemar test on per-row correctness (a vs b, same rows)."""
    from scipy.stats import binomtest

    a_only = sum(1 for g, x, y in zip(gold, a, b) if x == g and y != g)
    b_only = sum(1 for g, x, y in zip(gold, a, b) if x != g and y == g)
    n = a_only + b_only
    p = 1.0 if n == 0 else float(binomtest(a_only, n, 0.5).pvalue)
    return {"a_right_b_wrong": a_only, "a_wrong_b_right": b_only, "p_exact": round(p, 6)}


def risk_coverage(probs: np.ndarray, gold: list[str], grid=TAU_GRID) -> list[dict]:
    """Descriptive selective-classification curve (standalone): coverage and accuracy when covered."""
    conf = probs.max(1)
    pred = [LABELS[i] for i in probs.argmax(1)]
    rows = []
    for tau in grid:
        mask = conf >= tau
        covered = [p == g for p, g, m in zip(pred, gold, mask) if m]
        rows.append({"tau": tau, "coverage": round(float(mask.mean()), 4),
                     "selective_accuracy": round(float(np.mean(covered)), 4) if covered else None})
    return rows


# ---------------------------------------------------------------------------------- encoders
def _texts_digest(texts: list[str]) -> str:
    return hashlib.sha256("\n".join(texts).encode("utf-8")).hexdigest()[:16]


def encode(encoder_key: str, texts: list[str], *, model=None) -> np.ndarray:
    name, prefix = ENCODERS[encoder_key]
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / f"emb_{encoder_key}_{_texts_digest(texts)}.npy"
    if model is None and path.exists():
        return np.load(path)
    from sentence_transformers import SentenceTransformer

    encoder = model or SentenceTransformer(name, device="cpu")
    vectors = encoder.encode([prefix + t for t in texts], normalize_embeddings=True,
                             batch_size=32, show_progress_bar=False)
    if model is None:
        np.save(path, vectors)
        del encoder
        gc.collect()
    return np.asarray(vectors)


# -------------------------------------------------------------------------------- candidates
@dataclass
class Candidate:
    name: str
    family: str
    predict_proba: Callable[[list[str]], np.ndarray]
    single_latency: Callable[[str], None]
    params: dict = field(default_factory=dict)
    artifact: dict | None = None
    can_out_of_scope: bool = True


def _align(classes, probs: np.ndarray) -> np.ndarray:
    out = np.zeros((probs.shape[0], len(LABELS)))
    for j, cls in enumerate(classes):
        out[:, LABEL_INDEX[cls]] += probs[:, j]
    return out


def _lr(C: float, seed: int = 42):
    from sklearn.linear_model import LogisticRegression

    return LogisticRegression(C=C, max_iter=5000, class_weight="balanced", random_state=seed)


def legacy_candidate() -> Candidate:
    import joblib
    from sentence_transformers import SentenceTransformer

    bundle = joblib.load(ROOT / "server" / "models" / "intent_bert_classifier.joblib")
    encoder = SentenceTransformer(bundle["model_name"], device="cpu")
    clf = bundle["classifier"]
    classes = [LEGACY_TO_V2[c] for c in clf.classes_]

    def proba(texts):
        emb = encoder.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        return _align(classes, clf.predict_proba(emb))

    return Candidate("legacy_minilm_lr", "legacy", proba, lambda t: proba([t]),
                     params={"model": bundle["model_name"], "threshold": 0.3, "labels": "legacy 7"},
                     can_out_of_scope=False)


def tfidf_candidate(train, dev) -> Candidate:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.pipeline import FeatureUnion, Pipeline

    def build(C):
        return Pipeline([
            ("features", FeatureUnion([
                ("word", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, lowercase=True)),
                ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True, lowercase=True)),
            ])),
            ("clf", _lr(C)),
        ])

    xs, ys = [r["text"] for r in train], [r["label"] for r in train]
    best = None
    for C in C_GRID:
        model = build(C).fit(xs, ys)
        score = macro_f1([r["label"] for r in dev], list(model.predict([r["text"] for r in dev])))
        if best is None or score > best[0]:
            best = (score, C, model)
    _, C, model = best

    def proba(texts):
        return _align(model.classes_, model.predict_proba(texts))

    return Candidate("tfidf_lr", "tfidf", proba, lambda t: proba([t]), params={"C": C},
                     artifact={"kind": "tfidf_lr", "pipeline": model})


def embedding_candidates(encoder_key, train, dev, all_rows) -> list[Candidate]:
    from sentence_transformers import SentenceTransformer
    from sklearn.neighbors import KNeighborsClassifier

    texts = [r["text"] for r in all_rows]
    vectors = encode(encoder_key, texts)
    by_text = {t: v for t, v in zip(texts, vectors)}
    xtr = np.stack([by_text[r["text"]] for r in train])
    ytr = [r["label"] for r in train]
    xdv = np.stack([by_text[r["text"]] for r in dev])
    ydv = [r["label"] for r in dev]
    name, prefix = ENCODERS[encoder_key]
    live = {"encoder": None}

    def embed(batch):
        cached = [by_text.get(t) for t in batch]
        if all(v is not None for v in cached):
            return np.stack(cached)
        if live["encoder"] is None:
            live["encoder"] = SentenceTransformer(name, device="cpu")
        return live["encoder"].encode([prefix + t for t in batch], normalize_embeddings=True, show_progress_bar=False)

    def embed_live(text):
        if live["encoder"] is None:
            live["encoder"] = SentenceTransformer(name, device="cpu")
        return live["encoder"].encode([prefix + text], normalize_embeddings=True, show_progress_bar=False)

    out = []
    best = max(((macro_f1(ydv, list(_lr(C).fit(xtr, ytr).predict(xdv))), C) for C in C_GRID))
    lr = _lr(best[1]).fit(xtr, ytr)
    out.append(Candidate(
        f"lr_{encoder_key}", "frozen_encoder_lr",
        lambda b, lr=lr: _align(lr.classes_, lr.predict_proba(embed(b))),
        lambda t, lr=lr: lr.predict_proba(embed_live(t)),
        params={"C": best[1], "encoder": name},
        artifact={"kind": "encoder_lr", "encoder": name, "prefix": prefix, "classifier": lr},
    ))
    best_k = max(((macro_f1(ydv, list(KNeighborsClassifier(k, metric="cosine", weights="distance").fit(xtr, ytr).predict(xdv))), k) for k in K_GRID))
    knn = KNeighborsClassifier(best_k[1], metric="cosine", weights="distance").fit(xtr, ytr)
    out.append(Candidate(
        f"knn_{encoder_key}", "knn",
        lambda b, knn=knn: _align(knn.classes_, knn.predict_proba(embed(b))),
        lambda t, knn=knn: knn.predict_proba(embed_live(t)),
        params={"k": best_k[1], "encoder": name},
    ))
    return out


def _seed_everything(seed: int) -> None:
    import torch

    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


def _freeze_word_embeddings(st) -> None:
    # The multilingual vocabulary matrix is ~80% of MiniLM's parameters; freezing it keeps
    # optimizer state within a laptop's memory and is standard for small-data fine-tuning.
    st[0].auto_model.embeddings.word_embeddings.requires_grad_(False)


def setfit_candidate(encoder_key, train, dev, seed, *, iterations=5, lr_rate=2e-5, batch=16) -> Candidate:
    """SetFit (Tunstall et al. 2022): contrastive body fine-tuning on label pairs + LR head.

    Re-implemented on sentence-transformers (the ``setfit`` package is not installed in the
    shared environment): CosineSimilarityLoss on R positive and R negative pairs per example,
    one epoch, then a logistic-regression head on the tuned embeddings.
    """
    import torch
    import torch.nn.functional as F
    from sentence_transformers import SentenceTransformer

    _seed_everything(seed)
    name, prefix = ENCODERS[encoder_key]
    st = SentenceTransformer(name, device="cpu")
    _freeze_word_embeddings(st)
    rng = random.Random(seed)
    by_label: dict[str, list[str]] = {}
    for r in train:
        by_label.setdefault(r["label"], []).append(prefix + r["text"])
    pairs = []
    for r in train:
        anchor = prefix + r["text"]
        same = [t for t in by_label[r["label"]] if t != anchor] or by_label[r["label"]]
        others = [lab for lab in by_label if lab != r["label"]]
        for _ in range(iterations):
            pairs.append((anchor, rng.choice(same), 1.0))
            pairs.append((anchor, rng.choice(by_label[rng.choice(others)]), 0.0))
    rng.shuffle(pairs)
    params = [p for p in st.parameters() if p.requires_grad]
    optimizer = torch.optim.AdamW(params, lr=lr_rate)
    st.train()
    for start in range(0, len(pairs), batch):
        chunk = pairs[start:start + batch]
        fa = st.tokenize([a for a, _, _ in chunk])
        fb = st.tokenize([b for _, b, _ in chunk])
        ea = st(fa)["sentence_embedding"]
        eb = st(fb)["sentence_embedding"]
        target = torch.tensor([y for _, _, y in chunk], dtype=torch.float32)
        loss = F.mse_loss(F.cosine_similarity(ea, eb), target)
        optimizer.zero_grad()
        loss.backward()
        optimizer.step()
    st.eval()

    def embed(batch_texts):
        return st.encode([prefix + t for t in batch_texts], normalize_embeddings=True, show_progress_bar=False)

    xtr, ytr = embed([r["text"] for r in train]), [r["label"] for r in train]
    xdv, ydv = embed([r["text"] for r in dev]), [r["label"] for r in dev]
    best = max(((macro_f1(ydv, list(_lr(C).fit(xtr, ytr).predict(xdv))), C) for C in C_GRID))
    head = _lr(best[1]).fit(xtr, ytr)
    return Candidate(
        f"setfit_{encoder_key}", "setfit",
        lambda b: _align(head.classes_, head.predict_proba(embed(b))),
        lambda t: head.predict_proba(embed([t])),
        params={"C": best[1], "encoder": name, "seed": seed, "pair_iterations": iterations,
                "pairs": len(pairs), "lr": lr_rate, "batch": batch, "epochs": 1},
    )


def finetune_candidate(encoder_key, train, dev, seed, *, top_layers: int | None, epochs=12,
                       batch=16, body_lr=5e-5, head_lr=1e-3) -> Candidate:
    """Encoder + linear head trained with cross-entropy (full, or only the top-N layers)."""
    import torch
    from sentence_transformers import SentenceTransformer

    _seed_everything(seed)
    name, prefix = ENCODERS[encoder_key]
    st = SentenceTransformer(name, device="cpu")
    _freeze_word_embeddings(st)
    transformer = st[0].auto_model
    if top_layers is not None:
        for p in transformer.parameters():
            p.requires_grad_(False)
        for layer in transformer.encoder.layer[-top_layers:]:
            for p in layer.parameters():
                p.requires_grad_(True)
    dim = st.get_sentence_embedding_dimension()
    head = torch.nn.Linear(dim, len(LABELS))
    optimizer = torch.optim.AdamW([
        {"params": [p for p in st.parameters() if p.requires_grad], "lr": body_lr},
        {"params": head.parameters(), "lr": head_lr},
    ])
    xs = [prefix + r["text"] for r in train]
    ys = torch.tensor([LABEL_INDEX[r["label"]] for r in train])
    ydv = [r["label"] for r in dev]
    rng = random.Random(seed)

    def logits_for(texts):
        feats = st.tokenize(texts)
        return head(st(feats)["sentence_embedding"])

    def predict_proba(texts):
        st.eval()
        out = []
        with torch.no_grad():
            for i in range(0, len(texts), 64):
                out.append(torch.softmax(logits_for([prefix + t for t in texts[i:i + 64]]), dim=-1).numpy())
        return np.concatenate(out)

    best = (-1.0, 0, None)
    curve = []
    for epoch in range(1, epochs + 1):
        st.train()
        order = list(range(len(xs)))
        rng.shuffle(order)
        for start in range(0, len(order), batch):
            idx = order[start:start + batch]
            loss = torch.nn.functional.cross_entropy(logits_for([xs[i] for i in idx]), ys[idx])
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
        dev_probs = predict_proba([r["text"] for r in dev])
        score = macro_f1(ydv, [LABELS[i] for i in dev_probs.argmax(1)])
        curve.append(round(score, 4))
        if score > best[0]:
            state = ({k: v.clone() for k, v in st.state_dict().items()},
                     {k: v.clone() for k, v in head.state_dict().items()})
            best = (score, epoch, state)
    st.load_state_dict(best[2][0])
    head.load_state_dict(best[2][1])
    variant = "full" if top_layers is None else f"top{top_layers}"
    return Candidate(
        f"ft_{variant}_{encoder_key}", "fine_tune",
        predict_proba, lambda t: predict_proba([t]),
        params={"encoder": name, "seed": seed, "unfrozen": variant, "best_epoch": best[1],
                "dev_curve": curve, "epochs_max": epochs, "body_lr": body_lr, "head_lr": head_lr},
    )


# ---------------------------------------------------------------------------- LLM reference
LLM_BATCH = 20  # shared, rate-limited key: fewer, larger calls (labels only, short output)


def llm_predict(rows: list[dict], few_shot: list[dict] | None) -> tuple[list[str], dict]:
    from evaluation.eval_llm_client import DailyCapReached
    from evaluation.intent_v2_llm import BudgetExceeded, cached_completion, extract_json

    label_text = "\n".join(f"- {k}: {v}" for k, v in DEFINITIONS.items())
    system = (
        "You classify messages sent to a Turkish/English university academic-advising assistant "
        "into exactly one intent label.\nLabels:\n" + label_text
    )
    if few_shot:
        system += "\n\nExamples:\n" + "\n".join(f"{r['text']} => {r['label']}" for r in few_shot)
    system += (
        "\n\nReturn only JSON: {\"labels\": [<one label per message, same order>]}. "
        "Use only the label names listed above."
    )
    preds: list[str] = []
    stats = {"calls": 0, "parse_failures": 0, "invalid_labels": 0, "latency_s": []}
    for start in range(0, len(rows), LLM_BATCH):
        chunk = rows[start:start + LLM_BATCH]
        user = "\n".join(f"{i + 1}. {r['text']}" for i, r in enumerate(chunk))
        t0 = time.perf_counter()
        try:
            reply = cached_completion("intent_v2_classify_" + ("few" if few_shot else "zero"), system, user)
            labels = extract_json(reply).get("labels", [])
        except (DailyCapReached, BudgetExceeded):
            raise  # stop rule: the arm is BLOCKED, not scored with imputed failures
        except Exception:
            labels = []
            stats["parse_failures"] += 1
        stats["latency_s"].append(time.perf_counter() - t0)
        stats["calls"] += 1
        if len(labels) != len(chunk):
            stats["parse_failures"] += 1 if labels else 0
            labels = (list(labels) + ["__invalid__"] * len(chunk))[: len(chunk)]
        for label in labels:
            if label not in LABEL_INDEX:
                stats["invalid_labels"] += 1
                label = "__invalid__"
            preds.append(label)
    return preds, stats


# ----------------------------------------------------------------------------------- running
STACK_MODES = ("guards_first", "arbitrated", "arbitrated_no_lookup_gate")


def stack_predictions(rows, probs: np.ndarray | None, tau: float, *, mode: str = "arbitrated") -> list[dict]:
    """Route every row through the production stack with this candidate's decisions.

    Modes: ``legacy`` (shipped classifier: raw probabilities, 0.3 threshold, never confident),
    ``guards_first`` (candidate label below the historical keyword guards), ``arbitrated``
    (confident candidate labels precede the cold keyword guards -- main._resolve_intent's
    ``classifier_confident`` path) and ``arbitrated_no_lookup_gate`` (same, but the official
    course-card lookup is not deferred to a confident classifier).
    """
    import main
    from evaluation.intent_routing_stack import constant_other, route
    from modules import intents as intent_names
    from modules.intent_detector import IntentDecision

    previous_gate = main.OFFICIAL_LOOKUP_DEFERS_TO_CONFIDENT_CLASSIFIER
    main.OFFICIAL_LOOKUP_DEFERS_TO_CONFIDENT_CLASSIFIER = mode != "arbitrated_no_lookup_gate"
    try:
        out = []
        for i, r in enumerate(rows):
            if probs is None:
                classify = constant_other
            else:
                row = probs[i]
                idx = int(row.argmax())
                conf = float(row[idx])
                above = conf >= tau
                label = LABELS[idx] if above else ABSTAIN_LABEL
                confident = above and mode in {"arbitrated", "arbitrated_no_lookup_gate"}
                decision = IntentDecision(intent_names.to_canonical(label), conf, confident, mode)
                classify = (lambda q, decision=decision: decision)
            out.append(route(r["text"], classify))
        return out
    finally:
        main.OFFICIAL_LOOKUP_DEFERS_TO_CONFIDENT_CLASSIFIER = previous_gate


def latency_profile(candidate: Candidate, texts: list[str]) -> dict:
    candidate.single_latency(texts[0])  # warm-up / lazy load
    samples = []
    for t in texts[:60]:
        t0 = time.perf_counter()
        candidate.single_latency(t)
        samples.append((time.perf_counter() - t0) * 1000)
    return {"p50_ms": round(float(np.percentile(samples, 50)), 2), "p95_ms": round(float(np.percentile(samples, 95)), 2)}


def summarize(rows, pred: list[str]) -> dict:
    gold = [r["label"] for r in rows]
    by_lang = {}
    acc_by_lang = {}
    for lang in ("tr", "en", "mixed"):
        idx = [i for i, r in enumerate(rows) if r["language"] == lang]
        if idx:
            by_lang[lang] = round(macro_f1([gold[i] for i in idx], [pred[i] for i in idx]), 4)
            acc_by_lang[lang] = {"n": len(idx), "accuracy": round(float(np.mean([gold[i] == pred[i] for i in idx])), 4)}
    return {
        "macro_f1": round(macro_f1(gold, pred), 4),
        "accuracy": round(float(np.mean([g == p for g, p in zip(gold, pred)])), 4),
        "oos_recall": round(recall_of(gold, pred, "out_of_scope"), 4),
        "per_class_f1": per_class_f1(gold, pred),
        "macro_f1_by_language": by_lang,
        "accuracy_by_language": acc_by_lang,
    }


def legacy_space(rows, pred: list[str]) -> float:
    """Macro-F1 restricted to the 7 classes the shipped classifier knows (OOS folded into other)."""
    known = set(LEGACY_TO_V2.values())
    pairs = [("other" if r["label"] == "out_of_scope" else r["label"], "other" if p == "out_of_scope" else p)
             for r, p in zip(rows, pred)]
    pairs = [(g, p) for g, p in pairs if g in known]
    from sklearn.metrics import f1_score

    return round(float(f1_score([g for g, _ in pairs], [p for _, p in pairs], labels=sorted(known),
                                average="macro", zero_division=0)), 4)


def build_candidates(train, dev, all_rows, *, include_heavy: bool) -> list[Candidate]:
    candidates = [legacy_candidate(), tfidf_candidate(train, dev)]
    for key in ENCODERS:
        candidates.extend(embedding_candidates(key, train, dev, all_rows))
        gc.collect()
    if include_heavy:
        for seed in SEEDS:
            candidates.append(setfit_candidate("minilm", train, dev, seed))
            gc.collect()
            candidates.append(finetune_candidate("minilm", train, dev, seed, top_layers=4))
            gc.collect()
            candidates.append(finetune_candidate("minilm", train, dev, seed, top_layers=None))
            gc.collect()
    return candidates


def evaluate_on(candidate: Candidate, rows, *, temperature: float, tau: float, mode: str) -> dict:
    raw = candidate.predict_proba([r["text"] for r in rows])
    cal = apply_temperature(raw, temperature)
    gold_idx = np.array([LABEL_INDEX[r["label"]] for r in rows])
    argmax = [LABELS[i] for i in raw.argmax(1)]
    thresholded = decide(cal, tau)
    correct = (raw.argmax(1) == gold_idx).astype(float)
    stack = stack_predictions(rows, cal, tau, mode=mode)
    stack_labels = [s["label"] for s in stack]
    return {
        "standalone_argmax": summarize(rows, argmax),
        "standalone_thresholded": summarize(rows, thresholded),
        "stack": summarize(rows, stack_labels),
        "legacy_space_macro_f1_argmax": legacy_space(rows, argmax),
        "coverage_at_tau": round(float((cal.max(1) >= tau).mean()), 4),
        "ece_raw": round(ece(raw.max(1), correct), 4),
        "ece_temperature_scaled": round(ece(cal.max(1), correct), 4),
        "reliability_temperature_scaled": reliability_bins(cal.max(1), correct),
        "_pred": {"argmax": argmax, "thresholded": thresholded, "stack": stack_labels,
                  "stack_stage": [s["stage"] for s in stack]},
        "_probs": cal,
    }


def _strip(obj):
    if isinstance(obj, dict):
        return {k: _strip(v) for k, v in obj.items() if not k.startswith("_")}
    if isinstance(obj, list):
        return [_strip(v) for v in obj]
    return obj


def stage_dev(include_heavy: bool) -> None:
    train, dev = load_rows("train"), load_rows("dev")
    all_rows = load_rows()
    candidates = build_candidates(train, dev, all_rows, include_heavy=include_heavy)
    guards = stack_predictions(dev, None, 0.0, mode="guards_first")
    results = {"guards_only": {"stack": summarize(dev, [s["label"] for s in guards])}}
    gold_dev = [r["label"] for r in dev]
    for cand in candidates:
        raw = cand.predict_proba([r["text"] for r in dev])
        gold_idx = np.array([LABEL_INDEX[r["label"]] for r in dev])
        # The shipped classifier is replayed exactly as deployed: raw probabilities, 0.3 cut-off.
        temperature = 1.0 if cand.family in {"knn", "legacy"} else fit_temperature(raw, gold_idx)
        cal = apply_temperature(raw, temperature)
        sweep = []
        modes = ("legacy",) if cand.family == "legacy" else STACK_MODES
        for mode in modes:
            for tau in (0.3,) if cand.family == "legacy" else TAU_GRID:
                stack = [s["label"] for s in stack_predictions(dev, cal, tau, mode=mode)]
                sweep.append({"mode": mode, "tau": tau, "stack_macro_f1": round(macro_f1(gold_dev, stack), 4),
                              "standalone_macro_f1": round(macro_f1(gold_dev, decide(cal, tau)), 4),
                              "coverage": round(float((cal.max(1) >= tau).mean()), 4)})
        best = _best_operating_point(sweep)
        best_tau, best_mode = best["tau"], best["mode"]
        evaluated = evaluate_on(cand, dev, temperature=temperature, tau=best_tau, mode=best_mode)
        key = cand.name if cand.family not in {"setfit", "fine_tune"} else f"{cand.name}@seed{cand.params['seed']}"
        results[key] = {
            "name": cand.name, "family": cand.family, "params": cand.params,
            "temperature": round(temperature, 4), "tau": best_tau, "stack_mode": best_mode, "tau_sweep": sweep,
            "latency": latency_profile(cand, [r["text"] for r in dev]),
            **_strip(evaluated),
        }
        print(key, results[key]["standalone_argmax"]["macro_f1"], results[key]["stack"]["macro_f1"], flush=True)
        gc.collect()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    DEV_RESULTS.write_text(json.dumps(results, indent=1) + "\n", encoding="utf-8")
    select(results)


def _best_operating_point(sweep: list[dict]) -> dict:
    # Ties: prefer the default arbitrated mode, then the *highest* threshold on the plateau --
    # the most conservative operating point that loses nothing on dev.
    return max(sweep, key=lambda s: (s["stack_macro_f1"], s["mode"] == "arbitrated", s["tau"]))


def stage_retie() -> None:
    """Amendment 2: re-apply the documented tie-break to the *recorded* dev sweep (no refit).

    The first dev run picked the first maximum (lowest tau) on a plateau. This only re-reads
    ``tau_sweep``; scores at the chosen operating point are identical by construction.
    """
    if TEST_LOCK.exists():
        raise SystemExit("test already evaluated; dev operating points are frozen")
    results = json.loads(DEV_RESULTS.read_text(encoding="utf-8"))
    previous = json.loads(SELECTION_PATH.read_text(encoding="utf-8"))
    changes = {}
    for key, value in results.items():
        if key == "guards_only":
            continue
        best = _best_operating_point(value["tau_sweep"])
        if (best["tau"], best["mode"]) != (value["tau"], value["stack_mode"]):
            changes[key] = {"from": {"tau": value["tau"], "mode": value["stack_mode"]},
                            "to": {"tau": best["tau"], "mode": best["mode"]},
                            "stack_macro_f1": best["stack_macro_f1"], "dev_coverage": best["coverage"]}
            value["tau_first_recorded"] = value["tau"]
            value["stack_mode_first_recorded"] = value["stack_mode"]
            value["metrics_below_evaluated_at_tau"] = value["tau"]
            value["tau"], value["stack_mode"] = best["tau"], best["mode"]
    DEV_RESULTS.write_text(json.dumps(results, indent=1) + "\n", encoding="utf-8")
    selection = select(results)
    selection["selected_at_first"] = previous.get("selected_at")
    selection["winner_threshold_first_recorded"] = previous.get("winner_threshold")
    selection["amendments"] = [{
        "id": 2,
        "at": datetime.now(timezone.utc).isoformat(),
        "before_test": True,
        "what": "documented tie-break (highest tau on the dev plateau) re-applied to the recorded dev sweep",
        "changes": changes,
    }]
    SELECTION_PATH.write_text(json.dumps(selection, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(changes))


def _aggregate_seeds(results: dict) -> dict[str, dict]:
    grouped: dict[str, list[dict]] = {}
    for key, value in results.items():
        if key == "guards_only":
            continue
        grouped.setdefault(value["name"], []).append(value)
    agg = {}
    for name, runs in grouped.items():
        agg[name] = {
            "stack": float(np.mean([r["stack"]["macro_f1"] for r in runs])),
            "standalone": float(np.mean([r["standalone_argmax"]["macro_f1"] for r in runs])),
            "seeds": len(runs),
        }
    return agg


def select(results: dict) -> dict:
    agg = _aggregate_seeds(results)
    eligible = {k: v for k, v in agg.items() if k in COST_RANK}
    best = max(v["stack"] for v in eligible.values())
    near = [k for k, v in eligible.items() if v["stack"] >= best - 0.01]
    winner = sorted(near, key=lambda k: (COST_RANK[k], -eligible[k]["standalone"]))[0]
    legacy_stack = agg["legacy_minilm_lr"]["stack"]
    winner_runs = [v for v in results.values() if v.get("name") == winner]
    selection = {
        "selected_at": datetime.now(timezone.utc).isoformat(),
        "rule": SELECTION_RULE,
        "dataset_manifest_sha256": hashlib.sha256(MANIFEST_PATH.read_bytes()).hexdigest(),
        "candidates_dev": {k: {kk: round(vv, 4) if isinstance(vv, float) else vv for kk, vv in v.items()} for k, v in agg.items()},
        "within_0.01_of_best": sorted(near),
        "winner": winner,
        "winner_params": winner_runs[0]["params"],
        "winner_temperature": winner_runs[0]["temperature"],
        "winner_threshold": winner_runs[0]["tau"],
        "winner_stack_mode": winner_runs[0]["stack_mode"],
        "shipped_classifier_stack_dev_macro_f1": round(legacy_stack, 4),
        "winner_stack_dev_macro_f1": round(agg[winner]["stack"], 4),
        "beats_shipped": agg[winner]["stack"] > legacy_stack,
    }
    SELECTION_PATH.write_text(json.dumps(selection, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: selection[k] for k in ("winner", "winner_threshold", "winner_stack_dev_macro_f1", "shipped_classifier_stack_dev_macro_f1")}))
    return selection


def stage_test(force: bool, include_heavy: bool) -> None:
    if not SELECTION_PATH.exists():
        raise SystemExit("run --stage dev first: no selection file")
    if TEST_LOCK.exists() and not force:
        raise SystemExit("test split already evaluated; refusing a second look (use --force-retest, which is recorded)")
    selection = json.loads(SELECTION_PATH.read_text(encoding="utf-8"))
    dev_results = json.loads(DEV_RESULTS.read_text(encoding="utf-8"))
    train, dev, test = load_rows("train"), load_rows("dev"), load_rows("test")
    all_rows = load_rows()
    candidates = build_candidates(train, dev, all_rows, include_heavy=include_heavy)
    gold = [r["label"] for r in test]
    results: dict = {}
    preds_for_ci: dict[str, list[str]] = {}
    standalone_for_ci: dict[str, list[str]] = {}
    guards = stack_predictions(test, None, 0.0, mode="guards_first")
    results["guards_only"] = {"stack": summarize(test, [s["label"] for s in guards])}
    preds_for_ci["guards_only"] = [s["label"] for s in guards]
    reproduced = {}
    for cand in candidates:
        key = cand.name if cand.family not in {"setfit", "fine_tune"} else f"{cand.name}@seed{cand.params['seed']}"
        recorded = dev_results[key]
        # Re-fit determinism check: the dev score must reproduce before test is trusted.
        dev_raw = cand.predict_proba([r["text"] for r in dev])
        reproduced[key] = round(macro_f1([r["label"] for r in dev], [LABELS[i] for i in dev_raw.argmax(1)]), 4) == recorded["standalone_argmax"]["macro_f1"]
        evaluated = evaluate_on(cand, test, temperature=recorded["temperature"], tau=recorded["tau"],
                                mode=recorded["stack_mode"])
        results[key] = {"name": cand.name, "family": cand.family, "tau": recorded["tau"],
                        "stack_mode": recorded["stack_mode"],
                        "temperature": recorded["temperature"], "latency_dev": recorded["latency"],
                        **_strip(evaluated)}
        preds_for_ci[key] = evaluated["_pred"]["stack"]
        standalone_for_ci[key] = evaluated["_pred"]["argmax"]
        if cand.name == selection["winner"] or cand.name == "legacy_minilm_lr":
            from sklearn.metrics import confusion_matrix

            results[key]["risk_coverage_standalone_descriptive"] = risk_coverage(evaluated["_probs"], gold)

            results[key]["confusion_matrix_stack"] = confusion_matrix(gold, evaluated["_pred"]["stack"], labels=list(LABELS)).tolist()
            results[key]["confusion_matrix_standalone"] = confusion_matrix(gold, evaluated["_pred"]["argmax"], labels=list(LABELS)).tolist()
            results[key]["row_predictions"] = [
                {"id": r["id"], "gold": r["label"], "standalone": a, "stack": s, "stage": st}
                for r, a, s, st in zip(test, evaluated["_pred"]["argmax"], evaluated["_pred"]["stack"], evaluated["_pred"]["stack_stage"])
            ]
        print(key, results[key]["standalone_argmax"]["macro_f1"], results[key]["stack"]["macro_f1"], flush=True)
        gc.collect()

    stack_ci = cluster_bootstrap(test, preds_for_ci)
    alone_ci = cluster_bootstrap(test, standalone_for_ci, seed=1)
    for key, ci in stack_ci.items():
        results[key].setdefault("ci", {})["stack"] = {k: v for k, v in ci.items() if not k.startswith("_")}
    for key, ci in alone_ci.items():
        results[key].setdefault("ci", {})["standalone"] = {k: v for k, v in ci.items() if not k.startswith("_")}
    winner_key = next(k for k, v in results.items() if isinstance(v, dict) and v.get("name") == selection["winner"])
    comparisons = {
        "winner_vs_shipped_stack": paired_difference(stack_ci[winner_key]["_samples"], stack_ci["legacy_minilm_lr"]["_samples"]),
        "winner_vs_shipped_standalone": paired_difference(alone_ci[winner_key]["_samples"], alone_ci["legacy_minilm_lr"]["_samples"]),
        "winner_stack_vs_guards_only": paired_difference(stack_ci[winner_key]["_samples"], stack_ci["guards_only"]["_samples"]),
    }
    mcnemar = {
        "winner_vs_shipped_stack": mcnemar_exact(gold, preds_for_ci[winner_key], preds_for_ci["legacy_minilm_lr"]),
        "winner_vs_shipped_standalone": mcnemar_exact(gold, standalone_for_ci[winner_key], standalone_for_ci["legacy_minilm_lr"]),
        "winner_stack_vs_guards_only": mcnemar_exact(gold, preds_for_ci[winner_key], preds_for_ci["guards_only"]),
        "winner_stack_vs_winner_standalone": mcnemar_exact(gold, preds_for_ci[winner_key], standalone_for_ci[winner_key]),
    }
    by_language_ci = {}
    for lang in ("tr", "en", "mixed"):
        idx = [i for i, r in enumerate(test) if r["language"] == lang]
        sub = [test[i] for i in idx]
        picked = {name: [preds_for_ci[name][i] for i in idx] for name in (winner_key, "legacy_minilm_lr", "guards_only")}
        ci = cluster_bootstrap(sub, picked, seed=2)
        by_language_ci[lang] = {name: {k: v for k, v in c.items() if not k.startswith("_")} for name, c in ci.items()}
    payload = {"winner": selection["winner"], "winner_key": winner_key, "comparisons": comparisons,
               "mcnemar": mcnemar, "stack_ci_by_language": by_language_ci,
               "refit_reproduced_dev_score": reproduced, "results": results}
    TEST_RESULTS.write_text(json.dumps(payload, indent=1) + "\n", encoding="utf-8")
    TEST_LOCK.write_text(json.dumps({"evaluated_at": datetime.now(timezone.utc).isoformat(), "forced": force}) + "\n")
    write_manifest()


def stage_llm_reference() -> None:
    """LLM zero/few-shot reference on test (ineligible for selection; runs after the test look)."""
    from evaluation.eval_llm_client import DailyCapReached
    from evaluation.intent_v2_llm import BudgetExceeded

    if not TEST_RESULTS.exists():
        raise SystemExit("run --stage test first")
    payload = json.loads(TEST_RESULTS.read_text(encoding="utf-8"))
    train, test = load_rows("train"), load_rows("test")
    gold = [r["label"] for r in test]
    shots = []
    for label in LABELS:
        pool = sorted((r for r in train if r["label"] == label and r["provenance"] != "legacy_v1"), key=lambda r: r["id"])
        shots.extend(pool[:2])
    winner_stack = [row["stack"] for row in payload["results"][payload["winner_key"]]["row_predictions"]]
    for mode, few in (("llm_zero_shot", None), ("llm_few_shot", shots)):
        if isinstance(payload["results"].get(mode), dict) and "macro_f1" in payload["results"][mode]:
            continue  # already scored; never re-score
        try:
            pred, stats = llm_predict(test, few)
        except (DailyCapReached, BudgetExceeded) as exc:
            payload["results"][mode] = {"status": "BLOCKED", "reason": type(exc).__name__,
                                        "at": datetime.now(timezone.utc).isoformat()}
            print(mode, "BLOCKED", type(exc).__name__, flush=True)
            for later in ("llm_zero_shot", "llm_few_shot")[("llm_zero_shot", "llm_few_shot").index(mode) + 1:]:
                payload["results"].setdefault(later, {"status": "NOT RUN", "reason": f"stopped after {mode} was BLOCKED"})
            break
        lat = stats.pop("latency_s")
        # A failed provider batch scores as wrong in the main numbers (that is what a student
        # would get); the answered-only view separates classification quality from availability.
        answered = [(r, p) for r, p in zip(test, pred) if p != "__invalid__"]
        answered_only = (
            {**summarize([r for r, _ in answered], [p for _, p in answered]), "rows": len(answered)}
            if answered else None
        )
        ci = cluster_bootstrap(test, {mode: pred}, seed=1)[mode]
        payload["results"][mode] = {
            **summarize(test, pred), "answered_only": answered_only, "llm_stats": stats,
            "latency_per_call_p50_s": round(float(np.percentile(lat, 50)), 3) if lat else None,
            "batch_size": LLM_BATCH, "ci": {"standalone": {k: v for k, v in ci.items() if not k.startswith("_")}},
            "mcnemar_vs_winner_stack": mcnemar_exact(gold, pred, winner_stack),
        }
        print(mode, payload["results"][mode]["macro_f1"], flush=True)
    TEST_RESULTS.write_text(json.dumps(payload, indent=1) + "\n", encoding="utf-8")
    write_manifest()


def stage_export() -> None:
    """Persist the selected classifier (fit on train, calibrated on dev) for the application."""
    import joblib

    selection = json.loads(SELECTION_PATH.read_text(encoding="utf-8"))
    train, dev = load_rows("train"), load_rows("dev")
    all_rows = load_rows()
    winner = selection["winner"]
    if winner == "tfidf_lr":
        cand = tfidf_candidate(train, dev)
    elif winner.startswith("lr_"):
        cand = next(c for c in embedding_candidates(winner[3:], train, dev, all_rows) if c.name == winner)
    else:
        raise SystemExit(f"export of {winner} needs fine-tuned weights; not supported by this artifact format")
    dev_raw = cand.predict_proba([r["text"] for r in dev])
    score = round(macro_f1([r["label"] for r in dev], [LABELS[i] for i in dev_raw.argmax(1)]), 4)
    bundle = {
        **cand.artifact,
        "labels": list(LABELS),
        "temperature": selection["winner_temperature"],
        "threshold": selection["winner_threshold"],
        "abstain_label": ABSTAIN_LABEL,
        "dataset_utterances_sha256": json.loads(MANIFEST_PATH.read_text())["utterances_sha256"],
        "dev_macro_f1_standalone": score,
        "params": cand.params,
    }
    ARTIFACT_PATH.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, ARTIFACT_PATH)
    print(json.dumps({"artifact": str(ARTIFACT_PATH.relative_to(ROOT)), "dev_macro_f1": score,
                      "sha256": hashlib.sha256(ARTIFACT_PATH.read_bytes()).hexdigest()}))


def write_manifest() -> None:
    import sklearn
    import sentence_transformers
    import torch

    def sha(path: Path) -> str | None:
        return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None

    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True).stdout.strip())
    except OSError:
        commit, dirty = None, None
    from evaluation.intent_v2_llm import calls_used, model_identity

    try:
        llm = {k: v for k, v in model_identity().items() if k in {"requested_provider", "requested_model", "temperature", "maximum_output_tokens"}}
    except Exception:
        llm = None
    manifest = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "base_commit": commit,
        "working_tree_dirty": dirty,
        "note": "Bounded synthetic benchmark; not a production certification.",
        "runner": "server/evaluation/benchmark_intent_v2.py",
        "runner_sha256": sha(Path(__file__)),
        "routing_stack_sha256": sha(Path(__file__).with_name("intent_routing_stack.py")),
        "dataset_manifest_sha256": sha(MANIFEST_PATH),
        "dataset_utterances_sha256": sha(FROZEN_PATH),
        "selection_sha256": sha(SELECTION_PATH),
        "dev_results_sha256": sha(DEV_RESULTS),
        "test_results_sha256": sha(TEST_RESULTS),
        "artifact_sha256": sha(ARTIFACT_PATH),
        "encoders": {k: v[0] for k, v in ENCODERS.items()},
        "seeds": list(SEEDS),
        "bootstrap": {"resamples": BOOTSTRAP, "unit": "paraphrase family"},
        "llm_reference": llm,
        "llm_calls_used_total": calls_used(),
        "versions": {"python": platform.python_version(), "sklearn": sklearn.__version__,
                     "sentence_transformers": sentence_transformers.__version__, "torch": torch.__version__},
        "contents": "metrics, row ids and digests only; no utterance text, prompts or model output",
    }
    RUN_MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=("dev", "retie", "test", "export", "manifest", "llm-reference"), required=True)
    parser.add_argument("--force-retest", action="store_true")
    parser.add_argument("--no-heavy", action="store_true", help="skip SetFit / fine-tuning arms")
    args = parser.parse_args()
    if args.stage == "dev":
        stage_dev(include_heavy=not args.no_heavy)
    elif args.stage == "test":
        stage_test(args.force_retest, include_heavy=not args.no_heavy)
    elif args.stage == "export":
        stage_export()
    elif args.stage == "retie":
        stage_retie()
    elif args.stage == "llm-reference":
        stage_llm_reference()
    else:
        write_manifest()
