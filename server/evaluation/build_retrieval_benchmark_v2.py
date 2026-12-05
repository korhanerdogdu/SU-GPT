from __future__ import annotations

"""
Build retrieval benchmark v2 (train / dev / test) over the CURRENT retrieval corpus.

Why a v2 instead of regenerating v1
-----------------------------------
v1 (`retrieval_{train,dev,test}.jsonl`, corpus 9918ab2b1f34ebe9, 30,343 chunks) covered only
degree requirements and minors. The corpus the shipped retriever indexes has since grown to
include official syllabi (`data/syllabi/*.chunks.jsonl`) and suggested programs
(`data/suggested_programs/**`), and the degree-requirement rows themselves grew (an 11th
programme). v1 stays frozen and untouched as the historical regression set; v2 is a new
benchmark with its own splits, manifest and preregistration
(`docs/retrieval_v2_preregistration.md`).

Ground truth is derived from the corpus, never from a model
------------------------------------------------------------
Every answerable item is generated from real corpus rows. `expected_chunk_ids` is computed by a
deterministic predicate over the corpus (the row(s) a question is about), and `verify()` checks
every id. No LLM is called anywhere in this file.

Syllabus items additionally carry a document-level gold (`gold_doc`: CRNs + evidence anchor)
so the chunking ablation can re-derive chunk-level gold for ANY chunking of the same syllabus
text (`syllabus_gold_ids`). Under the shipped chunks that predicate reproduces
`expected_chunk_ids` exactly; the builder asserts it.

Benchmark hygiene (Goodhart controls)
-------------------------------------
1. Split by gold-chunk connected component: no chunk is gold in two splits.
2. Any component touching a v1 train/dev gold chunk (rows the existing metadata-boost phrase
   lists were tuned on) is barred from v2 test.
3. Template hold-out: each family has templates that only test may use. Half of the test
   items are rendered with held-out templates (`template_heldout=true`), so dev tuning cannot
   fit test phrasing; the slice is reported separately.
4. Every item carries the production scoping filter for its intent
   (`modules.retrieval_policy.build_metadata_filter`) under two conditions: `scope_policy`
   (profile = the item's programme/term, what a signed-in student gets) and `scope_none`
   (no filter at all, the stress condition comparable to v1). Every retriever is evaluated
   under the SAME filter (CLAUDE.md section 3).

Faculty profiles are NOT in this benchmark: `data/faculty_profiles/current.jsonl` holds a single
record, it is answered by the deterministic `modules.official_lookup` path, and the retrieval
corpus does not index it. n=1 is not a measurable slice.

Usage (from the repo root):
    .venv/bin/python server/evaluation/build_retrieval_benchmark_v2.py
"""

import argparse
import hashlib
import json
import random
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SERVER_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER_ROOT))

from retrieval_lab.corpus import PROJECT_ROOT, Chunk, load_corpus  # noqa: E402
from retrieval_lab.text import fold  # noqa: E402

SEED = 20261205
BENCH_DIR = PROJECT_ROOT / "data" / "benchmark"
PREFIX = "retrieval_v2"

# --- templates -------------------------------------------------------------------------
# Each family: language -> list of (template_id, template, heldout). `heldout=True` templates
# are only ever used to render test items. Slots: {course} {title} {prog} {progname} {term}
# {termlabel} {category} {name} {plan} {year} {sem} {track} {section} {clause}.

T = dict[str, list[tuple[str, str, bool]]]

TEMPLATES: dict[str, T] = {
    "course_category": {
        "en": [
            ("cc_en1", "In the {prog} {term} curriculum, which requirement category does {course} belong to?", False),
            ("cc_en2", "Which requirement group does {course} count towards for {prog} students on the {term} catalog?", False),
            ("cc_en3", "As a {progname} student admitted in {termlabel}, where would {course} count in my degree?", False),
            ("cc_en4", "I started {progname} in {termlabel}. If I take {course}, what slot does it fill?", True),
            ("cc_en5", "{course}: core, area or free elective for a {prog} student who entered in {termlabel}?", True),
        ],
        "tr": [
            ("cc_tr1", "{prog} {term} müfredatında {course} hangi kategoriye ait?", False),
            ("cc_tr2", "{progname} öğrencisiyim, {termlabel} girişliyim. {course} dersi neye sayılır?", False),
            ("cc_tr3", "{termlabel} döneminde {prog} bölümüne başladım; {course} alırsam hangi gereklilik grubundan düşer?", True),
        ],
    },
    "course_credits": {
        "en": [
            ("cr_en1", "How many SU credits and ECTS does {course} carry in the {prog} {term} curriculum?", False),
            ("cr_en2", "I'm in {progname} ({termlabel} entry) - how much credit do I get for {course}?", False),
            ("cr_en3", "What's the credit value of {course} for someone in {prog} who started in {termlabel}?", True),
        ],
        "tr": [
            ("cr_tr1", "{course} dersi {prog} {term} müfredatında kaç SU kredisidir?", False),
            ("cr_tr2", "{termlabel} girişli bir {prog} öğrencisi için {course} kaç kredi ve kaç AKTS?", True),
        ],
    },
    "program_total": {
        "en": [
            ("pt_en1", "What is the minimum total number of SU credits required to graduate from the {prog} {term} curriculum?", False),
            ("pt_en2", "I'm studying {progname} and started in {termlabel}. How many credits do I need in total to graduate?", False),
            ("pt_en3", "Total credit load needed for a {prog} diploma under the {termlabel} catalog?", True),
        ],
        "tr": [
            ("pt_tr1", "{prog} {term} müfredatında mezun olmak için gereken minimum toplam SU kredisi kaçtır?", False),
            ("pt_tr2", "{progname} okuyorum, {termlabel} girişliyim. Mezun olmak için toplam kaç kredi gerekiyor?", False),
            ("pt_tr3", "{termlabel} kataloğundaki {prog} diploması için toplamda kaç kredi tamamlamam lazım?", True),
        ],
    },
    "category_minimum": {
        "en": [
            ("cm_en1", "How many SU credits of {category} are required in the {prog} {term} curriculum?", False),
            ("cm_en2", "What is the minimum {category} credit requirement for {prog} {term}?", False),
            ("cm_en3", "For {progname} students who entered in {termlabel}, how much {category} do I have to complete?", True),
        ],
        "tr": [
            ("cm_tr1", "{prog} {term} müfredatında {category} için kaç SU kredisi gereklidir?", False),
            ("cm_tr2", "{termlabel} girişli {prog} öğrencileri {category} kapsamında en az kaç kredi almalı?", True),
        ],
    },
    "rule": {
        "en": [
            ("ru_en1", "In the {prog} {term} curriculum, what rule applies to {category}?", False),
            ("ru_en2", "What is the {category} rule for {prog} {term}?", False),
            ("ru_en3", "Is there any special condition on {category} for {progname} students from {termlabel}?", True),
        ],
        "tr": [
            ("ru_tr1", "{prog} {term} müfredatında {category} için hangi kural geçerli?", False),
            ("ru_tr2", "{termlabel} girişli {prog} öğrencileri için {category} ile ilgili özel bir şart var mı?", True),
        ],
    },
    "catalog_year": {
        "en": [
            ("cy_en1", "On the {term} {prog} catalog specifically, which requirement category is {course} in?", False),
            ("cy_en2", "Under the {termlabel} {prog} curriculum (not other years), where does {course} count?", True),
        ],
        "tr": [
            ("cy_tr1", "Özellikle {term} {prog} kataloğunda {course} hangi gereklilik kategorisinde?", False),
            ("cy_tr2", "Başka yılları değil, {termlabel} {prog} müfredatını soruyorum: {course} nereye sayılıyor?", True),
        ],
    },
    "program_specific": {
        "en": [
            ("ps_en1", "For {progname} ({prog}) students on the {term} catalog, which requirement category does {course} fall under?", False),
            ("ps_en2", "Speaking only about the {progname} programme ({termlabel} entry), what does {course} count as?", True),
        ],
        "tr": [
            ("ps_tr1", "{progname} ({prog}) öğrencileri için {term} kataloğunda {course} hangi kategoriye giriyor?", False),
            ("ps_tr2", "Yalnızca {prog} programı için ({termlabel} girişi) {course} neye sayılır?", True),
        ],
    },
    "minor_profile": {
        "en": [
            ("mp_en1", "What are the requirements of the {name} minor programme on the {term} catalog?", False),
            ("mp_en2", "What does the {name} minor require for {term}?", False),
            ("mp_en3", "I want to add a {name} minor ({termlabel} catalog). What do I have to complete?", True),
        ],
        "tr": [
            ("mp_tr1", "{term} kataloğunda {name} yandal programının şartları nelerdir?", False),
            ("mp_tr2", "{termlabel} kataloğuna göre {name} yandalını tamamlamak için ne yapmam gerekiyor?", True),
        ],
    },
    "minor_course": {
        "en": [
            ("mc_en1", "Does {course} count towards the {name} minor on the {term} catalog?", False),
            ("mc_en2", "Is {course} part of the {term} {name} minor requirements?", False),
            ("mc_en3", "Can I use {course} for my {name} minor ({termlabel})?", True),
        ],
        "tr": [
            ("mc_tr1", "{course} dersi {term} kataloğunda {name} yandalına sayılıyor mu?", False),
            ("mc_tr2", "{termlabel} kataloğundaki {name} yandalı için {course} alabilir miyim?", True),
        ],
    },
    "sp_semester": {
        "en": [
            ("ss_en1", "Which courses does the {progname} {plan} suggested plan list for {yearsem}?", False),
            ("ss_en2", "What should a {prog} student take in {yearsem} according to the recommended course plan ({plan})?", False),
            ("ss_en3", "Recommended {prog} schedule, {plan} plan: what is in {yearsem}?", True),
        ],
        "tr": [
            ("ss_tr1", "{prog} {plan} önerilen ders planında {yearsem_tr} hangi dersler var?", False),
            ("ss_tr2", "{progname} için önerilen programa ({plan}) göre {yearsem_tr} ne almalıyım?", True),
        ],
    },
    "sp_course_when": {
        "en": [
            ("sw_en1", "In which semester does the {prog} {plan} suggested plan place {course}?", False),
            ("sw_en2", "When is {course} recommended in the {progname} course plan ({plan})?", False),
            ("sw_en3", "Following the {prog} {plan} recommended sequence, which term should I take {course} in?", True),
        ],
        "tr": [
            ("sw_tr1", "{prog} {plan} önerilen planında {course} hangi dönemde?", False),
            ("sw_tr2", "{progname} önerilen ders planına ({plan}) göre {course} dersini kaçıncı dönem almalıyım?", True),
        ],
    },
    "sp_track": {
        "en": [
            ("st_en1", "Which courses are suggested for the {track} concentration in {prog}?", False),
            ("st_en2", "What does the {progname} course plan recommend for the {track} focus area?", False),
            ("st_en3", "I want to specialise in {track} within {prog}. Which courses are suggested?", True),
        ],
        "tr": [
            ("st_tr1", "{prog} programında {track} odak alanı için hangi dersler öneriliyor?", False),
            ("st_tr2", "{prog} içinde {track} alanında uzmanlaşmak istiyorum, önerilen dersler neler?", True),
        ],
    },
    "sp_total": {
        "en": [
            ("sx_en1", "How many SU credits does the {progname} {plan} suggested course plan add up to?", False),
            ("sx_en2", "What is the total credit and ECTS load of the {prog} {plan} recommended plan?", True),
        ],
        "tr": [
            ("sx_tr1", "{prog} {plan} önerilen ders planı toplam kaç SU kredisi?", False),
            ("sx_tr2", "{progname} önerilen planı ({plan}) toplamda kaç kredi ve AKTS ediyor?", True),
        ],
    },
    "syl_outcomes": {
        "en": [
            ("so_en1", "What are the learning outcomes of {course}?", False),
            ("so_en2", "What will I be able to do after {course} according to its syllabus?", False),
            ("so_en3", "Syllabus check: which learning outcomes does {course} list?", True),
        ],
        "tr": [
            ("so_tr1", "{course} dersinin öğrenme çıktıları nelerdir?", False),
            ("so_tr2", "{course} ders izlencesine göre bu dersi bitirince neler yapabileceğim?", True),
        ],
    },
    "syl_title": {
        "en": [
            ("sl_en1", "What will I learn in {title}?", False),
            ("sl_en2", "What is the course {title} about?", False),
            ("sl_en3", "Thinking of taking {title} - what are its goals?", True),
        ],
        "tr": [
            ("sl_tr1", "{title} dersinde neler öğreneceğim?", False),
            ("sl_tr2", "{title} dersi ne hakkında, kazanımları neler?", True),
        ],
    },
    "syl_section": {
        "en": [
            ("sc_en1", "Show me the syllabus for {course} section {section}.", False),
            ("sc_en2", "I'm registered in section {section} of {course}. What does that section's syllabus say?", True),
        ],
        "tr": [
            ("sc_tr1", "{course} {section} şubesinin ders izlencesini göster.", False),
            ("sc_tr2", "{course} dersinin {section} şubesindeyim, o şubenin syllabus'ı ne diyor?", True),
        ],
    },
    "syl_sdg": {
        "en": [
            ("sd_en1", "Which Sustainable Development Goals is {course} related to?", False),
            ("sd_en2", "Does {course} address any UN SDGs, and which ones?", True),
        ],
        "tr": [
            ("sd_tr1", "{course} dersi hangi Sürdürülebilir Kalkınma Amaçları ile ilişkili?", False),
            ("sd_tr2", "{course} hangi SDG hedeflerine katkı sağlıyor?", True),
        ],
    },
    "syl_topic": {
        "en": [
            ("sp_en1", "Which course teaches students to {clause}?", False),
            ("sp_en2", "I want a course where I learn to {clause}. Which one?", True),
        ],
        "tr": [
            ("sp_tr1", "Hangi derste şunu öğreniyoruz: {clause}?", False),
            ("sp_tr2", "Şunu öğrenebileceğim bir ders arıyorum: {clause}. Hangisi?", True),
        ],
    },
}

TR_SHARE = 0.35

# Family metadata: source slice + the canonical intent production would resolve.
FAMILY_INFO: dict[str, dict[str, Any]] = {
    "course_category": {"source": "curriculum", "intent": "course_detail"},
    "course_credits": {"source": "curriculum", "intent": "course_detail"},
    "catalog_year": {"source": "curriculum", "intent": "course_detail", "hard_negative": True},
    "program_specific": {"source": "curriculum", "intent": "course_detail", "hard_negative": True},
    "program_total": {"source": "curriculum", "intent": "graduation_status"},
    "category_minimum": {"source": "curriculum", "intent": "graduation_status"},
    "rule": {"source": "curriculum", "intent": "graduation_status"},
    "minor_profile": {"source": "minor", "intent": "minor"},
    "minor_course": {"source": "minor", "intent": "minor"},
    "sp_semester": {"source": "suggested_program", "intent": "study_plan"},
    "sp_course_when": {"source": "suggested_program", "intent": "study_plan"},
    "sp_track": {"source": "suggested_program", "intent": "study_plan"},
    "sp_total": {"source": "suggested_program", "intent": "study_plan"},
    # Syllabus questions that name the syllabus / learning outcomes are routed to the
    # `syllabus` policy by rag_router.SYLLABUS_RE; the rest resolve to course_detail.
    "syl_outcomes": {"source": "syllabus", "intent": "syllabus"},
    "syl_section": {"source": "syllabus", "intent": "syllabus", "hard_negative": True},
    "syl_title": {"source": "syllabus", "intent": "course_detail"},
    "syl_sdg": {"source": "syllabus", "intent": "course_detail"},
    "syl_topic": {"source": "syllabus", "intent": "course_detail"},
}


@dataclass
class Fact:
    family: str
    gold: list[str]
    slots: dict[str, str]
    program: str | None = None
    curriculum_term: str | None = None
    gold_doc: dict[str, Any] | None = None
    notes: str = ""
    key: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


def short_program_name(name: str) -> str:
    """How a student names a programme: no "(Previous Name: ...)", no "Undergraduate Program"."""
    name = re.sub(r"\s*\(Previous Name:[^)]*\)", "", name)
    name = re.sub(r"\s*(Minor\s+)?Undergraduate Program$", "", name).strip()
    return name


def _pretty(raw: str) -> str:
    return (raw or "").replace("_", " ").strip()


def _norm(text: str) -> str:
    """Whitespace/case/diacritic-insensitive form used for evidence-anchor matching."""
    return re.sub(r"\s+", " ", fold(text or "")).strip()


# --- syllabus document-level gold ---------------------------------------------------------

def syllabus_gold_ids(chunks: list[Chunk], gold_doc: dict[str, Any]) -> list[str]:
    """Chunk-level gold for a document-level syllabus fact, for ANY chunking of the syllabi.

    A chunk is gold when it belongs to one of the gold CRNs and contains that CRN's evidence
    anchor (normalized). An empty anchor means "any chunk of this CRN" (section questions).
    Anchors are content (the first characters of the section body, or the outcome clause),
    never a heading, so a chunker that does not repeat headings is not penalised for it.
    """
    anchors = {str(k): _norm(v or "") for k, v in gold_doc["anchors"].items()}
    out = []
    for c in chunks:
        crn = str(c.meta.get("crn"))
        if c.data_role != "course_syllabus" or crn not in anchors:
            continue
        if anchors[crn] and anchors[crn] not in _norm(c.text):
            continue
        out.append(c.chunk_id)
    return sorted(out)


_LO_KEY = "Learning Outcomes:"
_SDG_PREFIX = "Sustainable Development Goals"
_BOILER = re.compile(
    r"^(?:\d+\.\s*)?(?:by the end of (?:this|the) (?:course|module)|upon (?:successful )?completion of "
    r"(?:this|the) course|after (?:completing|taking) (?:this|the) course|at the end of (?:this|the) "
    r"(?:course|semester))[^:]*:\s*",
    re.I,
)
_ITEM_SPLIT = re.compile(r"(?:\s\(?[a-h]\)\s|;\s|\s\d{1,2}[.)]\s|\n)")


def _syllabus_sections(ledger_rows: list[dict]) -> dict[str, dict[str, str]]:
    """CRN -> {heading: body} from the official ledger (the source the chunks were built from)."""
    out: dict[str, dict[str, str]] = {}
    for r in ledger_rows:
        if r.get("publication_state") != "published":
            continue
        merged: dict[str, str] = {}
        for s in r.get("sources") or []:
            for h, b in (s.get("sections") or {}).items():
                if b and h not in merged:
                    merged[h] = b
        out[str(r["crn"])] = merged
    return out


def _outcome_clauses(lo: str) -> list[str]:
    body = _BOILER.sub("", lo.strip())
    body = re.sub(r"^\d+\.\s*", "", body)
    body = _BOILER.sub("", body)
    pieces = [p.strip(" .,:;-") for p in _ITEM_SPLIT.split(" " + body)]
    out = []
    for p in pieces:
        p = _BOILER.sub("", p).strip(" .,:;-")
        words = p.split()
        if 5 <= len(words) <= 16 and not re.search(r"[:@]|http", p):
            first = words[0].lower()
            # Keep clauses that read as an ability ("analyse ...", "design ...").
            if first.isalpha() and len(first) > 3:
                out.append(p[0].lower() + p[1:])
    return out


# --- fact generators -------------------------------------------------------------------------

class FactBuilder:
    def __init__(self, corpus, rng: random.Random) -> None:
        self.corpus = corpus
        self.rng = rng
        self.facts: list[Fact] = []
        self.by_type: dict[str, list[Chunk]] = defaultdict(list)
        for c in corpus.chunks:
            self.by_type[c.document_type].append(c)

    def surface(self, chunk: Chunk) -> dict[str, str]:
        return {
            "prog": chunk.program,
            "progname": short_program_name(str(chunk.meta.get("program_name") or chunk.program)),
            "term": chunk.curriculum_term,
            "termlabel": str(chunk.meta.get("admit_term_label") or chunk.curriculum_term),
        }

    def add(self, fact: Fact) -> None:
        fact.key = fact.key or f"{fact.family}|{'|'.join(fact.gold[:3])}"
        self.facts.append(fact)

    def _sample(self, keys: list, limit: int) -> list:
        keys = sorted(keys)
        self.rng.shuffle(keys)
        return keys[:limit]

    # curriculum --------------------------------------------------------------------------
    def curriculum(self) -> None:
        pool = self.by_type["degree_requirement_pool_course"]
        groups: dict[tuple[str, str, str], list[Chunk]] = defaultdict(list)
        for c in pool:
            if c.course_id and c.requirement_category:
                groups[(c.program, c.curriculum_term, c.course_id)].append(c)
        single = [k for k, v in groups.items() if len({x.requirement_category for x in v}) == 1]
        for k in self._sample(single, 300):
            rows = groups[k]
            self.add(Fact("course_category", sorted({r.chunk_id for r in rows}),
                          {**self.surface(rows[0]), "course": k[2]}, k[0], k[1],
                          notes=f"category={rows[0].requirement_category}"))
        with_credits = [k for k, v in groups.items()
                        if len(v) == 1 and v[0].meta.get("su_credits") is not None]
        for k in self._sample(with_credits, 220):
            r = groups[k][0]
            self.add(Fact("course_credits", [r.chunk_id], {**self.surface(r), "course": k[2]},
                          k[0], k[1], key=f"course_credits|{r.chunk_id}"))

        by_prog_course: dict[tuple[str, str], dict[str, list[Chunk]]] = defaultdict(lambda: defaultdict(list))
        by_course_term: dict[tuple[str, str], dict[str, list[Chunk]]] = defaultdict(lambda: defaultdict(list))
        for c in pool:
            if c.course_id:
                by_prog_course[(c.program, c.course_id)][c.curriculum_term].append(c)
                by_course_term[(c.course_id, c.curriculum_term)][c.program].append(c)
        keys = [k for k, v in by_prog_course.items() if len(v) >= 3]
        n = 0
        for prog, course in self._sample(keys, 400):
            if n >= 160:
                break
            term = self.rng.choice(sorted(by_prog_course[(prog, course)]))
            rows = by_prog_course[(prog, course)][term]
            if len({r.requirement_category for r in rows}) != 1:
                continue
            n += 1
            self.add(Fact("catalog_year", sorted({r.chunk_id for r in rows}),
                          {**self.surface(rows[0]), "course": course}, prog, term,
                          notes=f"hard negatives: same course in {len(by_prog_course[(prog, course)])} terms"))
        keys = [k for k, v in by_course_term.items() if len(v) >= 3]
        n = 0
        for course, term in self._sample(keys, 400):
            if n >= 160:
                break
            prog = self.rng.choice(sorted(by_course_term[(course, term)]))
            rows = by_course_term[(course, term)][prog]
            if len({r.requirement_category for r in rows}) != 1:
                continue
            n += 1
            self.add(Fact("program_specific", sorted({r.chunk_id for r in rows}),
                          {**self.surface(rows[0]), "course": course}, prog, term,
                          notes=f"hard negatives: same course+term in {len(by_course_term[(course, term)])} programmes"))

        for p in self.by_type["degree_requirement_profile"]:
            if p.meta.get("total_min_su_credits"):
                self.add(Fact("program_total", [p.chunk_id], self.surface(p), p.program, p.curriculum_term))

        rules_by: dict[tuple, list[Chunk]] = defaultdict(list)
        for r in self.by_type["degree_requirement_rule"]:
            rules_by[(r.program, r.curriculum_term, r.requirement_category)].append(r)
        pools = [p for p in self.by_type["degree_requirement_category_pool"] if p.meta.get("min_su_credits")]
        for p in self._sample([x.chunk_id for x in pools], 260):
            pool_row = self.corpus.by_id[p]
            gold = [pool_row.chunk_id] + [
                r.chunk_id for r in rules_by[(pool_row.program, pool_row.curriculum_term, pool_row.requirement_category)]
                if r.meta.get("min_su_credits") == pool_row.meta["min_su_credits"]
            ]
            self.add(Fact("category_minimum", sorted(set(gold)),
                          {**self.surface(pool_row), "category": _pretty(pool_row.requirement_category)},
                          pool_row.program, pool_row.curriculum_term))
        # Several rule rows can share (programme, term, category); a question naming only the
        # category cannot single one out, so every such row is gold.
        rule_keys = [k for k, v in rules_by.items() if k[2] and v]
        for k in self._sample(rule_keys, 160):
            rows = rules_by[k]
            self.add(Fact("rule", sorted(r.chunk_id for r in rows),
                          {**self.surface(rows[0]), "category": _pretty(k[2])}, k[0], k[1]))

    # minors -------------------------------------------------------------------------------
    def minors(self) -> None:
        for p in self.by_type["minor_requirement_profile"]:
            name = short_program_name(str(p.meta.get("program_name") or p.program))
            self.add(Fact("minor_profile", [p.chunk_id], {**self.surface(p), "name": name},
                          p.program, p.curriculum_term))
        groups: dict[tuple, list[Chunk]] = defaultdict(list)
        for c in self.by_type["minor_requirement_pool_course"]:
            if c.course_id:
                groups[(c.program, c.curriculum_term, c.course_id)].append(c)
        for k in self._sample(list(groups), 170):
            rows = groups[k]
            name = short_program_name(str(rows[0].meta.get("program_name") or k[0]))
            self.add(Fact("minor_course", sorted(r.chunk_id for r in rows),
                          {**self.surface(rows[0]), "name": name, "course": k[2]}, k[0], k[1]))

    # suggested programs -------------------------------------------------------------------
    def suggested(self) -> None:
        def plan_id(c: Chunk) -> str:
            # CS ships three fast-track files that share plan_type="fast_track"; the file stem
            # (standard / fast_track_1 / ...) is the plan identity a student would name.
            doc = str(c.meta.get("corpus_document") or "")
            return Path(doc).stem if doc else str(c.meta.get("plan_type") or "standard")

        def plan_label(c: Chunk) -> str:
            return plan_id(c).replace("_", " ")

        def base(c: Chunk) -> dict[str, str]:
            return {"prog": c.program, "progname": short_program_name(str(c.meta.get("program_name") or c.program)),
                    "plan": plan_label(c), "term": "", "termlabel": ""}

        for s in self.by_type["suggested_program_semester"]:
            y, sem = s.meta.get("study_year"), s.meta.get("semester")
            if y in (None, "None") or sem in (None, "None"):
                continue
            label = str(s.meta.get("term_label") or f"Year {y}, Semester {sem}")
            self.add(Fact("sp_semester", [s.chunk_id],
                          {**base(s), "yearsem": label, "yearsem_tr": f"{y}. yıl {sem}. dönemde"},
                          s.program, None, extra={"plan": plan_id(s)}))
        groups: dict[tuple, list[Chunk]] = defaultdict(list)
        for c in self.by_type["suggested_program_course"]:
            if c.course_id and str(c.meta.get("is_elective_placeholder")) != "True":
                groups[(c.program, plan_id(c), c.course_id)].append(c)
        for k in self._sample(list(groups), 260):
            rows = groups[k]
            self.add(Fact("sp_course_when", sorted(r.chunk_id for r in rows),
                          {**base(rows[0]), "course": k[2]}, k[0], None))
        tracks: dict[tuple, list[Chunk]] = defaultdict(list)
        for c in self.by_type["suggested_program_track"]:
            if c.meta.get("track_name") not in (None, "None", ""):
                tracks[(c.program, c.meta.get("track_name"))].append(c)
        for (prog, track), rows in sorted(tracks.items()):
            self.add(Fact("sp_track", sorted(r.chunk_id for r in rows),
                          {**base(rows[0]), "track": str(track)}, prog, None,
                          notes=f"{len(rows)} track rows; any row is evidence"))
        for p in self.by_type["suggested_program_profile"]:
            if p.meta.get("plan_total_su_credits") not in (None, "None"):
                self.add(Fact("sp_total", [p.chunk_id], base(p), p.program, None))

    # syllabi ------------------------------------------------------------------------------
    def syllabi(self, ledger_rows: list[dict]) -> None:
        sections = _syllabus_sections(ledger_rows)
        chunks = [c for c in self.corpus.chunks if c.data_role == "course_syllabus"]
        by_course: dict[str, set[str]] = defaultdict(set)
        title_of: dict[str, str] = {}
        section_of: dict[str, str] = {}
        for c in chunks:
            crn = str(c.meta.get("crn"))
            by_course[c.course_id].add(crn)
            title_of.setdefault(c.course_id, c.course_title)
            section_of[crn] = str(c.meta.get("section") or "")

        def lo_of(crn: str) -> str:
            return (sections.get(crn) or {}).get(_LO_KEY, "")

        def sdg_of(crn: str) -> str:
            for h, b in (sections.get(crn) or {}).items():
                if h.startswith(_SDG_PREFIX):
                    return b
            return ""

        def make(family: str, anchors: dict[str, str], slots: dict[str, str], key: str) -> None:
            gold_doc = {"anchors": {k: anchors[k] for k in sorted(anchors)}}
            gold = syllabus_gold_ids(chunks, gold_doc)
            if gold:
                self.add(Fact(family, gold, slots, None, "202502", gold_doc=gold_doc, key=key))

        # Anchor = the first 40 normalized characters of the section body: the chunk holding the
        # start of that section is the evidence, however the text was split.
        def anchor_of(body: str) -> str:
            return _norm(body)[:40]

        title_counts = Counter(title_of.values())
        courses = sorted(by_course)
        for course in self._sample(courses, 360):
            crns_lo = {crn for crn in by_course[course] if len(_norm(lo_of(crn))) > 40}
            if not crns_lo:
                continue
            make("syl_outcomes", {c: anchor_of(lo_of(c)) for c in crns_lo},
                 {"course": course, "title": title_of[course]}, f"syl_lo|{course}")
        for course in self._sample(courses, 360)[:260]:
            title = title_of[course]
            crns_lo = {crn for crn in by_course[course] if len(_norm(lo_of(crn))) > 40}
            if not crns_lo or title_counts[title] > 1 or len(title.split()) < 2:
                continue
            make("syl_title", {c: anchor_of(lo_of(c)) for c in crns_lo},
                 {"course": course, "title": title}, f"syl_lo|{course}")
        multi = [c for c in courses if len(by_course[c]) >= 2]
        for course in self._sample(multi, 200):
            for crn in sorted(by_course[course]):
                sec = section_of.get(crn, "")
                if not sec or sum(1 for x in by_course[course] if section_of.get(x) == sec) > 1:
                    continue
                make("syl_section", {crn: ""}, {"course": course, "section": sec}, f"syl_sec|{crn}")
        for course in self._sample(courses, 360)[:200]:
            crns = {crn for crn in by_course[course] if len(_norm(sdg_of(crn))) > 3}
            if crns:
                make("syl_sdg", {c: anchor_of(sdg_of(c))[:30] for c in crns},
                     {"course": course}, f"syl_sdg|{course}")
        # Topic questions: an outcome clause, answered by every syllabus that states it.
        clauses: list[tuple[str, str]] = []
        for course in courses:
            for crn in sorted(by_course[course]):
                for cl in _outcome_clauses(lo_of(crn)):
                    clauses.append((course, cl))
        seen: set[str] = set()
        n = 0
        for course, cl in self._sample(clauses, len(clauses)):
            if n >= 220:
                break
            a = _norm(cl)
            if a in seen:
                continue
            seen.add(a)
            crns = {c.meta["crn"] for c in chunks if a in _norm(c.text)}
            owners = {c.course_id for c in chunks if c.meta["crn"] in crns}
            if not crns or len(owners) > 3:
                continue
            n += 1
            make("syl_topic", {str(x): a for x in crns}, {"clause": cl}, f"syl_topic|{a[:60]}")


# --- rendering -------------------------------------------------------------------------------

def render(fact: Fact, split: str, rng: random.Random, item_no: int) -> dict:
    tpl_by_lang = TEMPLATES[fact.family]
    lang = "tr" if (tpl_by_lang.get("tr") and rng.random() < TR_SHARE) else "en"
    pool = tpl_by_lang[lang]
    shared = [t for t in pool if not t[2]]
    held = [t for t in pool if t[2]]
    use_held = split == "test" and held and rng.random() < 0.5
    tid, tpl, is_held = rng.choice(held if use_held else shared)
    question = tpl.format(**{k: v for k, v in fact.slots.items()},
                          **{k: "" for k in ("yearsem", "yearsem_tr") if k not in fact.slots})
    info = FAMILY_INFO[fact.family]
    return {
        "id": f"v2_{item_no:05d}",
        "question": question,
        "language": lang,
        "family": fact.family,
        "source": info["source"],
        "intent": info["intent"],
        "hard_negative": bool(info.get("hard_negative")),
        "template_id": tid,
        "template_heldout": bool(is_held),
        "program": fact.program,
        "curriculum_term": fact.curriculum_term,
        "expected_chunk_ids": list(fact.gold),
        "multi_evidence": len(fact.gold) > 1,
        "gold_doc": fact.gold_doc,
        "notes": fact.notes,
        "origin": "generated_v2",
        "split": split,
    }


def scope_filters(item: dict) -> tuple[dict | None, dict | None]:
    """(scope_policy, scope_none) using the production policy code, not a re-implementation."""
    from modules.retrieval_policy import build_metadata_filter

    profile = {}
    if item.get("program"):
        profile["major"] = item["program"]
    if item.get("curriculum_term") and item["source"] == "curriculum":
        profile["curriculum_term"] = item["curriculum_term"]
    return build_metadata_filter(item["intent"], profile), None


# --- split -----------------------------------------------------------------------------------

def v1_tuned_gold() -> set[str]:
    out: set[str] = set()
    for split in ("train", "dev"):
        path = BENCH_DIR / f"retrieval_{split}.jsonl"
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    out.update(json.loads(line).get("expected_chunk_ids") or [])
    return out


def split_facts(facts: list[Fact], rng: random.Random, barred: set[str]) -> dict[str, list[Fact]]:
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for f in facts:
        for cid in f.gold[1:]:
            ra, rb = find(f.gold[0]), find(cid)
            if ra != rb:
                parent[ra] = rb
    comps: dict[str, list[Fact]] = defaultdict(list)
    for f in facts:
        comps[find(f.gold[0])].append(f)
    keys = sorted(comps)
    rng.shuffle(keys)
    # Stratify by the family of the component's first fact so every family appears in all splits.
    by_family: dict[str, list[str]] = defaultdict(list)
    for k in keys:
        by_family[comps[k][0].family].append(k)
    buckets: dict[str, list[str]] = {"train": [], "dev": [], "test": []}
    for fam, ks in sorted(by_family.items()):
        n = len(ks)
        n_train, n_dev = int(round(0.25 * n)), int(round(0.25 * n))
        free_for_test = [k for k in ks if not any(c in barred for f in comps[k] for c in f.gold)]
        barred_ks = [k for k in ks if k not in set(free_for_test)]
        # Barred components (touching v1 tuning rows) fill train/dev first.
        ordered = barred_ks + free_for_test
        tr = ordered[:n_train]
        dv = ordered[n_train:n_train + n_dev]
        rest = ordered[n_train + n_dev:]
        # Anything barred that spilled into the remainder goes to train, never test.
        spill = [k for k in rest if k in set(barred_ks)]
        rest = [k for k in rest if k not in set(barred_ks)]
        buckets["train"] += tr + spill
        buckets["dev"] += dv
        buckets["test"] += rest
    return {s: [f for k in ks for f in comps[k]] for s, ks in buckets.items()}


def verify(items: list[dict], corpus) -> None:
    known = set(corpus.by_id)
    bad = [(i["id"], c) for i in items for c in i["expected_chunk_ids"] if c not in known]
    if bad:
        sys.exit(f"ground truth references unknown chunk_ids: {bad[:10]}")
    syl = [c for c in corpus.chunks if c.data_role == "course_syllabus"]
    for it in items:
        if it.get("gold_doc"):
            again = syllabus_gold_ids(syl, it["gold_doc"])
            if again != sorted(it["expected_chunk_ids"]):
                sys.exit(f"syllabus gold predicate does not reproduce gold for {it['id']}")
    print(f"verified: {sum(len(i['expected_chunk_ids']) for i in items):,} gold references "
          f"against {len(known):,} corpus chunks; syllabus predicate reproduces every gold set")


def check_leakage(splits: dict[str, list[dict]]) -> None:
    gold = {s: {c for i in its for c in i["expected_chunk_ids"]} for s, its in splits.items()}
    qs = {s: {i["question"] for i in its} for s, its in splits.items()}
    for a, b in (("train", "dev"), ("train", "test"), ("dev", "test")):
        g, q = gold[a] & gold[b], qs[a] & qs[b]
        print(f"  {a:5s} vs {b:5s}: shared gold chunks={len(g)}  identical questions={len(q)}")
        if g or q:
            print("   e.g.", sorted(q)[:3]); sys.exit("LEAKAGE DETECTED")
    v1 = v1_tuned_gold()
    hit = gold["test"] & v1
    print(f"  test vs v1 train/dev gold: shared={len(hit)}")
    if hit:
        sys.exit("v2 test touches v1 tuning rows")
    held_dev = sum(1 for i in splits["dev"] + splits["train"] if i["template_heldout"])
    if held_dev:
        sys.exit("held-out templates leaked into train/dev")
    print("  leakage checks passed")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--out-dir", default=str(BENCH_DIR))
    args = ap.parse_args()

    rng = random.Random(args.seed)
    corpus = load_corpus()
    fb = FactBuilder(corpus, rng)
    fb.curriculum()
    fb.minors()
    fb.suggested()
    ledger = PROJECT_ROOT / "data" / "syllabi" / "202502.jsonl"
    ledger_rows = [json.loads(l) for l in ledger.read_text(encoding="utf-8").splitlines() if l.strip()]
    fb.syllabi(ledger_rows)

    # One fact per key (e.g. syl_outcomes and syl_title share a gold set on purpose but are
    # distinct facts; identical keys are true duplicates).
    seen, facts = set(), []
    for f in fb.facts:
        k = (f.family, f.key)
        if k not in seen:
            seen.add(k)
            facts.append(f)

    splits_f = split_facts(facts, rng, v1_tuned_gold())
    items_by_split: dict[str, list[dict]] = {}
    n = 0
    for split in ("train", "dev", "test"):
        rows = []
        for f in splits_f[split]:
            n += 1
            it = render(f, split, rng, n)
            pol, none = scope_filters(it)
            it["scope_policy"] = pol
            it["scope_none"] = none
            rows.append(it)
        items_by_split[split] = rows

    # Ambiguity guard: identical wording with different gold -> union the gold, keep one row.
    for split, rows in items_by_split.items():
        by_q: dict[str, list[dict]] = defaultdict(list)
        for r in rows:
            by_q[r["question"]].append(r)
        kept = []
        for q, dupes in by_q.items():
            head = dupes[0]
            if len(dupes) > 1:
                head["expected_chunk_ids"] = sorted({c for d in dupes for c in d["expected_chunk_ids"]})
                head["multi_evidence"] = len(head["expected_chunk_ids"]) > 1
                head["notes"] = (head["notes"] + f" | merged {len(dupes)} identical wordings").strip(" |")
                if head.get("gold_doc"):
                    head["gold_doc"] = None  # union of syllabus facts is no longer one doc predicate
            kept.append(head)
        items_by_split[split] = sorted(kept, key=lambda r: r["id"])

    all_items = [i for rows in items_by_split.values() for i in rows]
    verify(all_items, corpus)
    print("\nleakage audit:")
    check_leakage(items_by_split)

    out_dir = Path(args.out_dir)
    digests = {}
    for split, rows in items_by_split.items():
        path = out_dir / f"{PREFIX}_{split}.jsonl"
        path.write_text("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows),
                        encoding="utf-8")
        digests[split] = sha256_file(path)
        fam = Counter(r["family"] for r in rows)
        src = Counter(r["source"] for r in rows)
        lang = Counter(r["language"] for r in rows)
        print(f"\n{split:5s} n={len(rows):5d} sources={dict(src)} lang={dict(lang)} "
              f"multi={sum(r['multi_evidence'] for r in rows)} heldout_tpl={sum(r['template_heldout'] for r in rows)}")
        print(f"      families={dict(sorted(fam.items()))}")
    meta = {
        "benchmark": "retrieval_v2",
        "seed": args.seed,
        "builder": "server/evaluation/build_retrieval_benchmark_v2.py",
        "builder_sha256": sha256_file(Path(__file__)),
        "corpus_fingerprint": corpus.fingerprint,
        "corpus_chunks": len(corpus),
        "counts": {s: len(r) for s, r in items_by_split.items()},
        "sha256": digests,
        "split_policy": ("gold-chunk connected components, stratified by family 25/25/50; "
                         "components touching v1 train/dev gold barred from test; held-out "
                         "templates only in test (~50% of test items)"),
        "scoping": ("scope_policy = modules.retrieval_policy.build_metadata_filter(intent, profile "
                    "from the item's programme/term); scope_none = no filter"),
        "ground_truth": "derived from corpus rows by deterministic predicates; no model output",
        "limitation": ("question wording is templated (incl. held-out templates); favours lexical "
                       "retrievers; Turkish items are template renderings, not student logs"),
    }
    (out_dir / f"{PREFIX}_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"\nwrote {out_dir}/{PREFIX}_{{train,dev,test}}.jsonl and {PREFIX}_meta.json")


if __name__ == "__main__":
    main()
