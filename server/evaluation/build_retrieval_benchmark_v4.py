from __future__ import annotations

"""
Build retrieval benchmark v4 (dev / test) over the CURRENT corpus.

Why v4
------
The v3 test split was scored once (2026-12-08) and may no longer select methods
(docs/retrieval_v3_preregistration.md section 6). v4 is a fresh benchmark: same deterministic
gold predicates as v3 (curriculum, minors, suggested programmes, term-aware syllabi), a new
seed, so a different component split, and wording written for v4 only.

What is new in the wording
--------------------------
- Every template is new; the builder refuses any v2 or v3 question.
- Profile-style questions: a real student rarely types their programme and catalog year; the
  app supplies them from the profile (the item's ``scope_policy``). Programme-scoped families
  (programme total, category minimum, rule) therefore get templates that name neither, e.g.
  "Çekirdek seçmeliler için kaç kredi almam gerekiyor?". Course-level families keep the
  programme in the wording, because the production ``course_detail`` scope is not
  programme-filtered and a profile-style course question would have no unique gold.
- Held-out templates (test only) keep the v3 discipline: they avoid the vocabulary any
  current cue list is built on (no "syllabus", "izlence", "minimum", "toplam", "kural",
  "assessment", "not") so a method cannot pass them by matching a word list.

Hygiene is unchanged from v3: gold-chunk connected components, stratified by family, 40% dev /
60% test; held-out templates render test items only; production scope per item.

Usage:  .venv/bin/python server/evaluation/build_retrieval_benchmark_v4.py
"""

import argparse
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

SERVER_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER_ROOT))
sys.path.insert(0, str(SERVER_ROOT / "evaluation"))

from build_retrieval_benchmark_v2 import Fact  # noqa: E402
from build_retrieval_benchmark_v3 import (  # noqa: E402
    FAMILY_INFO,
    V3FactBuilder,
    scope_filter,
    sha256_file,
    split_facts,
)
from retrieval_lab.corpus import PROJECT_ROOT, load_corpus  # noqa: E402

SEED = 20261209
BENCH_DIR = PROJECT_ROOT / "data" / "benchmark"
PREFIX = "retrieval_v4"
TR_SHARE = 0.5   # the product's students mostly write Turkish; v3 used 0.4

T = dict[str, list[tuple[str, str, bool]]]

# (template_id, template, heldout). Held-out templates render test items only.
TEMPLATES: dict[str, T] = {
    "course_category": {
        "en": [("v4cc_en1", "{course} for a {prog} student who entered in {termlabel}: required or elective, and which kind?", False),
               ("v4cc_en2", "Where does {course} land in the {prog} ({termlabel}) degree requirements?", False),
               ("v4cc_en3", "If I take {course} as a {progname} student ({termlabel}), which part of my program does it fill?", True)],
        "tr": [("v4cc_tr1", "{prog} {termlabel} girişliyim; {course} zorunlu mu seçmeli mi, hangi tür seçmeli?", False),
               ("v4cc_tr2", "{course} {prog} ({termlabel}) mezuniyet gerekliliklerinde nereye düşüyor?", False),
               ("v4cc_tr3", "{progname} öğrencisiyim ({termlabel}); {course} alırsam programımın hangi kısmını doldurur?", True)],
    },
    "course_credits": {
        "en": [("v4cr_en1", "{course}: SU credits and ECTS in the {prog} {term} curriculum?", False),
               ("v4cr_en2", "What is {course} worth toward a {progname} degree ({termlabel})?", True)],
        "tr": [("v4cr_tr1", "{prog} {term} müfredatında {course} kaç SU kredi, kaç AKTS görünüyor?", False),
               ("v4cr_tr2", "{progname} ({termlabel}) için {course} dersi ne kadar katkı sağlar, kaç birim?", True)],
    },
    "catalog_year": {
        "en": [("v4cy_en1", "For students admitted to {prog} in {termlabel}, how is {course} classified?", False),
               ("v4cy_en2", "Under the {termlabel} intake of {progname}, what is {course} counted as?", True)],
        "tr": [("v4cy_tr1", "{termlabel} döneminde {prog} programına kabul edilenler için {course} nasıl sınıflanıyor?", False),
               ("v4cy_tr2", "{progname} programına {termlabel} girenler için {course} ne olarak sayılıyor?", True)],
    },
    "program_specific": {
        "en": [("v4ps_en1", "{progname} student here ({term}): does {course} count, and as what?", False),
               ("v4ps_en2", "As someone in {progname} ({termlabel}), what role does {course} play for me?", True)],
        "tr": [("v4ps_tr1", "{progname} öğrencisiyim ({term}): {course} sayılıyor mu, ne olarak?", False),
               ("v4ps_tr2", "{progname} ({termlabel}) öğrencisi olarak {course} benim için ne işe yarar?", True)],
    },
    "program_total": {
        "en": [("v4pt_en1", "How many credits does my degree need overall?", False),
               ("v4pt_en2", "{progname}, {termlabel} intake: credits needed to graduate?", False),
               ("v4pt_en3", "What does it take credit-wise to get my diploma?", True)],
        "tr": [("v4pt_tr1", "Mezun olmak için toplamda kaç kredi tamamlamam gerekiyor?", False),
               ("v4pt_tr2", "{progname} {termlabel} girişliler mezuniyet için kaç kredi biriktirmeli?", False),
               ("v4pt_tr3", "Diplomayı almam için kaç SU kredisi biriktirmem lazım?", True)],
    },
    "category_minimum": {
        "en": [("v4cm_en1", "How many credits of {category} do I need?", False),
               ("v4cm_en2", "{progname} ({termlabel}): the {category} requirement is how many SU?", False),
               ("v4cm_en3", "How much {category} do I have to take?", True)],
        "tr": [("v4cm_tr1", "{category} için kaç kredi almam gerekiyor?", False),
               ("v4cm_tr2", "{progname} ({termlabel}) {category} şartı kaç SU?", False),
               ("v4cm_tr3", "{category} tarafında ne kadar ders almalıyım?", True)],
    },
    "rule": {
        "en": [("v4ru_en1", "Is there a special condition on {category} in my program?", False),
               ("v4ru_en2", "{progname} ({termlabel}): what restrictions apply to {category}?", False),
               ("v4ru_en3", "What should I watch out for when choosing {category}?", True)],
        "tr": [("v4ru_tr1", "Programımda {category} ile ilgili özel bir koşul var mı?", False),
               ("v4ru_tr2", "{progname} ({termlabel}) için {category} seçiminde hangi kısıtlar var?", False),
               ("v4ru_tr3", "{category} seçerken nelere dikkat etmeliyim?", True)],
    },
    "minor_profile": {
        "en": [("v4mp_en1", "What is required for the {name} minor?", False),
               ("v4mp_en2", "Which conditions does the {name} minor have ({termlabel} catalog)?", False),
               ("v4mp_en3", "I'm thinking of a {name} minor. What am I signing up for?", True)],
        "tr": [("v4mp_tr1", "{name} yandalı için ne gerekiyor?", False),
               ("v4mp_tr2", "{termlabel} kataloğunda {name} yandalının koşulları neler?", False),
               ("v4mp_tr3", "{name} yandalı yapmayı düşünüyorum, beni neler bekliyor?", True)],
    },
    "minor_course": {
        "en": [("v4mc_en1", "Can I use {course} for the {name} minor?", False),
               ("v4mc_en2", "Does {course} help me toward a {name} minor?", True)],
        "tr": [("v4mc_tr1", "{course} dersini {name} yandalında kullanabilir miyim?", False),
               ("v4mc_tr2", "{course} {name} yandalı için işime yarar mı?", True)],
    },
    "sp_semester": {
        "en": [("v4ss_en1", "In the {prog} {plan} sample schedule, what is taken in {yearsem}?", False),
               ("v4ss_en2", "Which classes does the {progname} {plan} roadmap put in {yearsem}?", True)],
        "tr": [("v4ss_tr1", "{prog} {plan} örnek planında {yearsem_tr} hangi dersler var?", False),
               ("v4ss_tr2", "{progname} {plan} yol haritası {yearsem_tr} için hangi dersleri koyuyor?", True)],
    },
    "sp_course_when": {
        "en": [("v4sw_en1", "In which semester of the {prog} {plan} sample plan is {course}?", False),
               ("v4sw_en2", "When am I expected to take {course} on the {progname} {plan} roadmap?", True)],
        "tr": [("v4sw_tr1", "{prog} {plan} örnek planında {course} hangi dönemde?", False),
               ("v4sw_tr2", "{progname} {plan} yol haritasına göre {course} dersini ne zaman almam bekleniyor?", True)],
    },
    "sp_track": {
        "en": [("v4st_en1", "{prog} {track} track: which courses are suggested?", False),
               ("v4st_en2", "I want to specialise in {track} within {progname}. What should I take?", True)],
        "tr": [("v4st_tr1", "{prog} {track} yönelimi için hangi dersler öneriliyor?", False),
               ("v4st_tr2", "{progname} içinde {track} konusunda uzmanlaşmak istiyorum, ne almalıyım?", True)],
    },
    "sp_total": {
        "en": [("v4sx_en1", "How many SU does the {prog} {plan} sample plan add up to?", False),
               ("v4sx_en2", "Credit sum of the {progname} {plan} roadmap?", True)],
        "tr": [("v4sx_tr1", "{prog} {plan} örnek planı kaç SU ediyor?", False),
               ("v4sx_tr2", "{progname} {plan} yol haritasının kredi toplamı ne?", True)],
    },
    "syl_outcomes": {
        "en": [("v4so_en1", "{course}: which outcomes does the course list?", False),
               ("v4so_en2", "What will {course} teach me to do?", True)],
        "tr": [("v4so_tr1", "{course} dersinin öğrenme çıktıları neler?", False),
               ("v4so_tr2", "{course} bana neyi yapmayı öğretecek?", True)],
    },
    "syl_title": {
        "en": [("v4sl_en1", "Learning outcomes of the course {title}?", False),
               ("v4sl_en2", "What do students get out of {title}?", True)],
        "tr": [("v4sl_tr1", "{title} dersinin öğrenme çıktıları neler?", False),
               ("v4sl_tr2", "{title} dersinden öğrenciler ne kazanıyor?", True)],
    },
    "syl_section": {
        "en": [("v4sc_en1", "{course} section {section}: what is in its syllabus?", False),
               ("v4sc_en2", "I'm in {course} {section}. What does my section's course page say?", True)],
        "tr": [("v4sc_tr1", "{course} {section} şubesinin izlencesinde ne yazıyor?", False),
               ("v4sc_tr2", "{course} {section} grubundayım, benim grubun ders sayfası ne diyor?", True)],
    },
    "syl_sdg": {
        "en": [("v4sd_en1", "Which Sustainable Development Goals are tied to {course}?", False),
               ("v4sd_en2", "Does {course} connect to any UN goals?", True)],
        "tr": [("v4sd_tr1", "{course} için belirtilen Sürdürülebilir Kalkınma Amaçları hangileri?", False),
               ("v4sd_tr2", "{course} BM hedeflerinden herhangi birine bağlı mı?", True)],
    },
    "syl_topic": {
        "en": [("v4sp_en1", "Which course has the outcome: {clause}?", False),
               ("v4sp_en2", "I want a class where I would {clause}. Which one?", True)],
        "tr": [("v4sp_tr1", "Hangi dersin çıktısı şu: {clause}?", False),
               ("v4sp_tr2", "Şunu yapabileceğim bir ders istiyorum: {clause}. Hangisi?", True)],
    },
    "syl_assessment": {
        "en": [("v4sa_en1", "What is the exam and homework split in {course}?", False),
               ("v4sa_en2", "How are students evaluated in {course}?", False),
               ("v4sa_en3", "What do I have to do to pass {course}?", True)],
        "tr": [("v4sa_tr1", "{course} dersinde sınav ve ödev dağılımı nasıl?", False),
               ("v4sa_tr2", "{course} dersinde öğrenciler nasıl değerlendiriliyor?", False),
               ("v4sa_tr3", "{course} dersini geçmek için neler yapmam gerekiyor?", True)],
    },
    "syl_term": {
        "en": [("v4sy_en1", "Learning outcomes of {course} as given in {synterm}?", False),
               ("v4sy_en2", "When {course} ran in {synterm_cal}, what was it meant to teach?", True)],
        "tr": [("v4sy_tr1", "{synterm_tr} döneminde {course} dersinin çıktıları nelerdi?", False),
               ("v4sy_tr2", "{course} {synterm_cal_tr} döneminde açıldığında neyi öğretmeyi hedefliyordu?", True)],
    },
}

# Natural surface forms for requirement categories in the question (the v3 builder rendered the
# raw English key, e.g. "area electives"). Turkish templates get the Turkish name.
CATEGORY_TR = {
    "university courses": "üniversite dersleri",
    "required courses": "zorunlu dersler",
    "core electives": "çekirdek seçmeliler",
    "area electives": "alan seçmelileri",
    "free electives": "serbest seçmeliler",
    "faculty courses": "fakülte dersleri",
    "engineering": "mühendislik",
    "basic science": "temel bilim",
}


def render(fact: Fact, split: str, rng: random.Random, item_no: int) -> dict:
    by_lang = TEMPLATES[fact.family]
    lang = "tr" if (by_lang.get("tr") and rng.random() < TR_SHARE) else "en"
    pool = by_lang[lang]
    shared = [t for t in pool if not t[2]]
    held = [t for t in pool if t[2]]
    use_held = split == "test" and held and rng.random() < 0.5
    tid, tpl, is_held = rng.choice(held if use_held else shared)
    slots = {k: "" for k in ("yearsem", "yearsem_tr", "synterm", "synterm_tr", "synterm_cal", "synterm_cal_tr")}
    slots.update(fact.slots)
    if lang == "tr" and slots.get("category"):
        slots["category"] = CATEGORY_TR.get(str(slots["category"]).lower(), slots["category"])
    info = FAMILY_INFO[fact.family]
    question = tpl.format(**slots)
    question = question[0].upper() + question[1:]
    return {
        "id": f"v4_{item_no:05d}",
        "question": question,
        "language": lang,
        "family": fact.family,
        "qtype": info["qtype"],
        "source": info["source"],
        "intent": info["intent"],
        "hard_negative": bool(info.get("hard_negative")),
        "template_id": tid,
        "template_heldout": bool(is_held),
        # A question that names neither programme nor catalog year relies on the profile scope.
        "profile_style": "{prog" not in tpl and "{term" not in tpl and "{name}" not in tpl
                         and info["source"] in ("curriculum", "minor"),
        "program": fact.program,
        "curriculum_term": fact.curriculum_term if info["source"] in ("curriculum", "minor") else None,
        "academic_term": fact.curriculum_term if info["source"] == "syllabus" else None,
        "expected_chunk_ids": list(fact.gold),
        "multi_evidence": len(fact.gold) > 1,
        "gold_doc": fact.gold_doc,
        "notes": fact.notes,
        "origin": "generated_v4",
        "split": split,
    }


def earlier_questions() -> set[str]:
    out: set[str] = set()
    for version, splits in (("v2", ("train", "dev", "test")), ("v3", ("dev", "test"))):
        for split in splits:
            path = BENCH_DIR / f"retrieval_{version}_{split}.jsonl"
            if path.exists():
                out |= {json.loads(l)["question"] for l in path.read_text(encoding="utf-8").splitlines() if l.strip()}
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--out-dir", default=str(BENCH_DIR))
    args = ap.parse_args()
    rng = random.Random(args.seed)
    corpus = load_corpus()
    fb = V3FactBuilder(corpus, rng)
    fb.curriculum()
    fb.minors()
    fb.suggested()
    syllabi_dir = PROJECT_ROOT / "data" / "syllabi"
    ledgers = {}
    for path in sorted(syllabi_dir.glob("2*.jsonl")):
        if path.name.endswith(".chunks.jsonl"):
            continue
        ledgers[path.stem] = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    fb.syllabi_terms(ledgers)

    seen, facts = set(), []
    for f in fb.facts:
        if (f.family, f.key) not in seen:
            seen.add((f.family, f.key))
            facts.append(f)
    splits = split_facts(facts, rng)
    items: dict[str, list[dict]] = {}
    n = 0
    for split in ("dev", "test"):
        rows = []
        for f in splits[split]:
            n += 1
            item = render(f, split, rng, n)
            item["scope_policy"] = scope_filter(item)
            rows.append(item)
        by_q: dict[str, list[dict]] = defaultdict(list)
        for r in rows:
            by_q[(r["question"], json.dumps(r["scope_policy"], sort_keys=True))].append(r)
        kept = []
        for dupes in by_q.values():
            head = dupes[0]
            if len(dupes) > 1:
                head["expected_chunk_ids"] = sorted({c for d in dupes for c in d["expected_chunk_ids"]})
                head["multi_evidence"] = len(head["expected_chunk_ids"]) > 1
                head["gold_doc"] = None
                head["notes"] = (head["notes"] + f" | merged {len(dupes)} identical wordings").strip(" |")
            kept.append(head)
        items[split] = sorted(kept, key=lambda r: r["id"])

    known = set(corpus.by_id)
    bad = [(i["id"], c) for rows in items.values() for i in rows for c in i["expected_chunk_ids"] if c not in known]
    if bad:
        sys.exit(f"unknown gold ids: {bad[:5]}")
    gold = {s: {c for i in rows for c in i["expected_chunk_ids"]} for s, rows in items.items()}
    if gold["dev"] & gold["test"]:
        sys.exit("LEAKAGE between dev and test")
    if any(i["template_heldout"] for i in items["dev"]):
        sys.exit("held-out template in dev")
    reused = sum(i["question"] in earlier_questions() for rows in items.values() for i in rows)
    if reused:
        sys.exit(f"{reused} v4 questions repeat v2/v3 wording")

    out_dir = Path(args.out_dir)
    digests = {}
    for split, rows in items.items():
        path = out_dir / f"{PREFIX}_{split}.jsonl"
        path.write_text("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows),
                        encoding="utf-8")
        digests[split] = sha256_file(path)
        print(f"{split}: n={len(rows)} source={dict(Counter(r['source'] for r in rows))} "
              f"lang={dict(Counter(r['language'] for r in rows))} "
              f"heldout={sum(r['template_heldout'] for r in rows)} profile_style={sum(r['profile_style'] for r in rows)}")
    meta = {
        "benchmark": "retrieval_v4",
        "seed": args.seed,
        "builder": "server/evaluation/build_retrieval_benchmark_v4.py",
        "builder_sha256": sha256_file(Path(__file__)),
        "corpus_fingerprint": corpus.fingerprint,
        "corpus_chunks": len(corpus),
        "syllabus_terms": sorted(ledgers),
        "counts": {s: len(r) for s, r in items.items()},
        "sha256": digests,
        "split_policy": "gold-chunk connected components, stratified by family, 40% dev / 60% test; "
                        "held-out templates only in test",
        "ground_truth": "deterministic predicates over authoritative corpus rows (v3 fact builder); "
                        "syllabus gold term-aware; no model output",
    }
    (out_dir / f"{PREFIX}_meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
