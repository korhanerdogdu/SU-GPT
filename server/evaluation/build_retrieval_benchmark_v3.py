from __future__ import annotations

"""
Build retrieval benchmark v3 (dev / test) over the CURRENT corpus.

Why v3
------
The v2 test split was scored once (2026-12-05) and may no longer select methods
(docs/retrieval_benchmark_202612.md section 15.7). The corpus has also changed: official
syllabi now cover more than one academic term, and degree-requirement files gained verified
rules (CS 303 / EE 321 choice, faculty-course rules). v3 is a fresh benchmark with fresh
templates, a dev split for method selection and a held-out test split scored once.

Ground truth comes from authoritative rows, never from a model
--------------------------------------------------------------
Every item is rendered from real corpus rows and its gold is computed by a deterministic
predicate over the corpus (reusing the v2 fact generators for curriculum, minors and suggested
plans). Syllabus gold is TERM-AWARE: for a question that names no term, the gold is the
syllabus of the newest academic term that has that course (an older syllabus is a wrong
answer, not a near miss); for a question that names a term, the gold is that term's syllabus.
Syllabus gold is keyed by (term, CRN) because CRN numbers are reused across terms.

Hygiene
-------
1. Split by gold-chunk connected component (no chunk is gold in both splits), stratified by
   family, 40% dev / 60% test.
2. Fresh template wording written for v3 (none copied from v2); about half of the test items use
   templates that only test may use (``template_heldout``).
3. Each item carries the production scope (``modules.retrieval_policy.build_metadata_filter``),
   identical for every system under comparison.

Usage:  .venv/bin/python server/evaluation/build_retrieval_benchmark_v3.py
"""

import argparse
import hashlib
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

SERVER_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER_ROOT))
sys.path.insert(0, str(SERVER_ROOT / "evaluation"))

from build_retrieval_benchmark_v2 import (  # noqa: E402
    Fact,
    FactBuilder,
    _norm,
    _outcome_clauses,
    _syllabus_sections,
)
from retrieval_lab.corpus import PROJECT_ROOT, load_corpus  # noqa: E402
from retrieval_lab.syllabus_terms import term_label  # noqa: E402

SEED = 20261208
BENCH_DIR = PROJECT_ROOT / "data" / "benchmark"
PREFIX = "retrieval_v3"
TR_SHARE = 0.4

T = dict[str, list[tuple[str, str, bool]]]

# Fresh wording for v3. (template_id, template, heldout). Held-out templates render test items only.
TEMPLATES: dict[str, T] = {
    "course_category": {
        "en": [("v3cc_en1", "Under {prog} rules for the {term} intake, is {course} a required, core, area or free course?", False),
               ("v3cc_en2", "{progname}, entry {termlabel}: what kind of requirement does {course} satisfy?", False),
               ("v3cc_en3", "Would {course} go to my core, area or free bucket? I'm {prog}, admitted {termlabel}.", True)],
        "tr": [("v3cc_tr1", "{termlabel} girişli {prog} için {course} zorunlu mu, çekirdek mi, alan mı, serbest mi?", False),
               ("v3cc_tr2", "{prog} {term} kataloğuna göre {course} hangi gereklilik türünü karşılıyor?", False),
               ("v3cc_tr3", "{progname} bölümündeyim ({termlabel}); {course} benim için hangi havuzda?", True)],
    },
    "course_credits": {
        "en": [("v3cr_en1", "Credit value of {course} (SU and ECTS) in {prog}, {term} curriculum?", False),
               ("v3cr_en2", "How much does {course} weigh in credits for a {termlabel} {prog} student?", True)],
        "tr": [("v3cr_tr1", "{prog} {term} müfredatında {course} kaç SU ve kaç AKTS?", False),
               ("v3cr_tr2", "{termlabel} girişli {progname} öğrencisi için {course} dersinin kredisi ne kadar?", True)],
    },
    "catalog_year": {
        "en": [("v3cy_en1", "Only for the {term} {prog} catalog: where is {course} counted?", False),
               ("v3cy_en2", "My catalog year is {termlabel} ({prog}). Which category is {course} under that year?", True)],
        "tr": [("v3cy_tr1", "Sadece {term} {prog} kataloğu için: {course} nereye sayılıyor?", False),
               ("v3cy_tr2", "Katalog yılım {termlabel} ({prog}). O yıl {course} hangi kategoride?", True)],
    },
    "program_specific": {
        "en": [("v3ps_en1", "Within {progname} ({prog}, {term}), what does {course} count toward?", False),
               ("v3ps_en2", "Not other majors, only {prog} ({termlabel} entry): how is {course} classified?", True)],
        "tr": [("v3ps_tr1", "{progname} ({prog}, {term}) içinde {course} neye sayılıyor?", False),
               ("v3ps_tr2", "Diğer bölümler değil, sadece {prog} ({termlabel} girişi): {course} nasıl sınıflanıyor?", True)],
    },
    "program_total": {
        "en": [("v3pt_en1", "Graduation credit total for {prog}, {term} curriculum?", False),
               ("v3pt_en2", "How many SU credits in all does a {termlabel} {progname} student need for the diploma?", True)],
        "tr": [("v3pt_tr1", "{prog} {term} müfredatında mezuniyet için toplam kredi kaç?", False),
               ("v3pt_tr2", "{termlabel} girişli {progname} öğrencisi diploma için toplam kaç SU kredisi tamamlamalı?", True)],
    },
    "category_minimum": {
        "en": [("v3cm_en1", "Minimum {category} credits for {prog} ({term})?", False),
               ("v3cm_en2", "How many SU of {category} must a {termlabel} {progname} student finish?", True)],
        "tr": [("v3cm_tr1", "{prog} ({term}) için en az kaç kredi {category} gerekiyor?", False),
               ("v3cm_tr2", "{termlabel} girişli {progname} öğrencisi {category} için kaç SU tamamlamalı?", True)],
    },
    "rule": {
        "en": [("v3ru_en1", "Which {category} rule applies to {prog} {term} students?", False),
               ("v3ru_en2", "Anything I should know about how {category} works for {progname}, {termlabel} entry?", True)],
        "tr": [("v3ru_tr1", "{prog} {term} öğrencileri için {category} kuralı nedir?", False),
               ("v3ru_tr2", "{termlabel} girişli {progname} için {category} nasıl işliyor, bilmem gereken bir şart var mı?", True)],
    },
    "minor_profile": {
        "en": [("v3mp_en1", "Requirements for the {name} minor, {term} catalog?", False),
               ("v3mp_en2", "What would it take to finish a {name} minor under the {termlabel} rules?", True)],
        "tr": [("v3mp_tr1", "{term} kataloğunda {name} yandalının gereklilikleri neler?", False),
               ("v3mp_tr2", "{termlabel} kurallarına göre {name} yandalını bitirmek için neler gerekiyor?", True)],
    },
    "minor_course": {
        "en": [("v3mc_en1", "Is {course} accepted in the {name} minor ({term})?", False),
               ("v3mc_en2", "Would {course} count for a {name} minor on the {termlabel} catalog?", True)],
        "tr": [("v3mc_tr1", "{course} {name} yandalında ({term}) kabul ediliyor mu?", False),
               ("v3mc_tr2", "{termlabel} kataloğunda {course} {name} yandalına sayılır mı?", True)],
    },
    "sp_semester": {
        "en": [("v3ss_en1", "{prog} {plan} course plan, {yearsem}: which courses?", False),
               ("v3ss_en2", "According to the {progname} {plan} plan, what goes into {yearsem}?", True)],
        "tr": [("v3ss_tr1", "{prog} {plan} ders planında {yearsem_tr} hangi dersler alınıyor?", False),
               ("v3ss_tr2", "{progname} {plan} planına göre {yearsem_tr} neler var?", True)],
    },
    "sp_course_when": {
        "en": [("v3sw_en1", "When does the {prog} {plan} plan schedule {course}?", False),
               ("v3sw_en2", "Which semester is {course} placed in by the {progname} recommended plan ({plan})?", True)],
        "tr": [("v3sw_tr1", "{prog} {plan} planı {course} dersini hangi döneme koyuyor?", False),
               ("v3sw_tr2", "{progname} önerilen planında ({plan}) {course} kaçıncı dönemde?", True)],
    },
    "sp_track": {
        "en": [("v3st_en1", "Suggested courses for a {track} focus in {prog}?", False),
               ("v3st_en2", "If I lean toward {track} in {progname}, which courses does the plan suggest?", True)],
        "tr": [("v3st_tr1", "{prog} içinde {track} odağı için önerilen dersler?", False),
               ("v3st_tr2", "{progname} bölümünde {track} alanına yönelirsem plan hangi dersleri öneriyor?", True)],
    },
    "sp_total": {
        "en": [("v3sx_en1", "Total SU credits of the {prog} {plan} recommended plan?", False),
               ("v3sx_en2", "Adding everything up, how many credits is the {progname} {plan} plan?", True)],
        "tr": [("v3sx_tr1", "{prog} {plan} önerilen planı toplam kaç SU?", False),
               ("v3sx_tr2", "{progname} {plan} planı toplamda kaç kredi ediyor?", True)],
    },
    "syl_outcomes": {
        "en": [("v3so_en1", "List the learning outcomes stated in the {course} syllabus.", False),
               ("v3so_en2", "By the end of {course}, what should I be able to do according to the syllabus?", True)],
        "tr": [("v3so_tr1", "{course} izlencesindeki öğrenme çıktılarını listeler misin?", False),
               ("v3so_tr2", "{course} bittiğinde neleri yapabiliyor olmam bekleniyor, izlence ne diyor?", True)],
    },
    "syl_title": {
        "en": [("v3sl_en1", "Syllabus summary for {title}: what are the course goals?", False),
               ("v3sl_en2", "What skills does {title} aim to build?", True)],
        "tr": [("v3sl_tr1", "{title} dersinin izlencesine göre hedefleri neler?", False),
               ("v3sl_tr2", "{title} dersi hangi becerileri kazandırmayı amaçlıyor?", True)],
    },
    "syl_section": {
        "en": [("v3sc_en1", "Syllabus of {course}, section {section}?", False),
               ("v3sc_en2", "What does the syllabus for my section ({section}) of {course} contain?", True)],
        "tr": [("v3sc_tr1", "{course} dersinin {section} şubesi izlencesi?", False),
               ("v3sc_tr2", "{course} {section} şubesinin izlencesinde neler var?", True)],
    },
    "syl_sdg": {
        "en": [("v3sd_en1", "{course} syllabus: which SDGs does it list?", False),
               ("v3sd_en2", "Is {course} linked to any Sustainable Development Goals in its syllabus?", True)],
        "tr": [("v3sd_tr1", "{course} izlencesi hangi SKA hedeflerini listeliyor?", False),
               ("v3sd_tr2", "{course} dersi izlencesinde Sürdürülebilir Kalkınma Amaçları ile ilişkilendirilmiş mi?", True)],
    },
    "syl_topic": {
        "en": [("v3sp_en1", "Looking for a course whose syllabus says students will {clause}.", False),
               ("v3sp_en2", "Which class's syllabus promises that I will {clause}?", True)],
        "tr": [("v3sp_tr1", "İzlencesinde şu yazan bir ders arıyorum: {clause}.", False),
               ("v3sp_tr2", "Hangi dersin izlencesi şunu vaat ediyor: {clause}?", True)],
    },
    # NEW in v3: course-delivery questions (assessment, exams, assignments) about a named course.
    # Public syllabi often omit grading (it sits in the members-only view), so the gold is the
    # course's newest-term syllabus itself -- the evidence that lets the answer say what is and is
    # not published -- never another programme's pool row that merely lists the course.
    # Held-out wording deliberately avoids the assessment vocabulary ("grade ... computed",
    # "notum nasıl hesaplanıyor") so a cue list cannot be fitted to the test templates.
    "syl_assessment": {
        "en": [("v3sa_en1", "How is {course} assessed? What do the exams and assignments weigh?", False),
               ("v3sa_en2", "{course}: how much do the midterm, final and homework count?", False),
               ("v3sa_en3", "How will my grade in {course} be computed?", True)],
        "tr": [("v3sa_tr1", "{course} dersinde değerlendirme nasıl, sınav ve ödevlerin ağırlığı ne?", False),
               ("v3sa_tr2", "{course} için vize, final ve ödev yüzdeleri nedir?", False),
               ("v3sa_tr3", "{course} dersinde notum nasıl hesaplanıyor?", True)],
    },
    # NEW in v3: a question that names an academic term must get THAT term's syllabus.
    "syl_term": {
        "en": [("v3sy_en1", "What were the learning outcomes of {course} in {synterm}?", False),
               ("v3sy_en2", "{course} back in {synterm_cal}: which learning outcomes did its syllabus list?", True)],
        "tr": [("v3sy_tr1", "{synterm_tr} döneminde {course} dersinin öğrenme çıktıları nelerdi?", False),
               ("v3sy_tr2", "{synterm_cal_tr} döneminde verilen {course} izlencesinde hangi öğrenme çıktıları vardı?", True)],
    },
}

FAMILY_INFO: dict[str, dict[str, Any]] = {
    "course_category": {"source": "curriculum", "intent": "course_detail", "qtype": "course_fact"},
    "course_credits": {"source": "curriculum", "intent": "course_detail", "qtype": "course_fact"},
    "catalog_year": {"source": "curriculum", "intent": "course_detail", "qtype": "course_fact", "hard_negative": True},
    "program_specific": {"source": "curriculum", "intent": "course_detail", "qtype": "course_fact", "hard_negative": True},
    "program_total": {"source": "curriculum", "intent": "graduation_status", "qtype": "aggregate"},
    "category_minimum": {"source": "curriculum", "intent": "graduation_status", "qtype": "aggregate"},
    "rule": {"source": "curriculum", "intent": "graduation_status", "qtype": "rule"},
    "minor_profile": {"source": "minor", "intent": "minor", "qtype": "aggregate"},
    "minor_course": {"source": "minor", "intent": "minor", "qtype": "course_fact"},
    "sp_semester": {"source": "suggested_program", "intent": "study_plan", "qtype": "plan"},
    "sp_course_when": {"source": "suggested_program", "intent": "study_plan", "qtype": "plan"},
    "sp_track": {"source": "suggested_program", "intent": "study_plan", "qtype": "plan"},
    "sp_total": {"source": "suggested_program", "intent": "study_plan", "qtype": "aggregate"},
    "syl_outcomes": {"source": "syllabus", "intent": "syllabus", "qtype": "syllabus_content"},
    "syl_section": {"source": "syllabus", "intent": "syllabus", "qtype": "syllabus_content", "hard_negative": True},
    "syl_title": {"source": "syllabus", "intent": "course_detail", "qtype": "syllabus_content"},
    "syl_sdg": {"source": "syllabus", "intent": "course_detail", "qtype": "syllabus_content"},
    "syl_topic": {"source": "syllabus", "intent": "course_detail", "qtype": "syllabus_topic"},
    "syl_assessment": {"source": "syllabus", "intent": "course_detail", "qtype": "syllabus_assessment"},
    "syl_term": {"source": "syllabus", "intent": "syllabus", "qtype": "syllabus_term", "hard_negative": True},
}


def calendar_label(term: str, language: str = "en") -> str:
    """'Spring 2026' / '2026 Bahar' style (calendar year of the semester), for held-out wording."""
    year, part = int(term[:4]), term[4:]
    cal = year if part == "01" else year + 1
    en, tr = {"01": ("Fall", "Güz"), "02": ("Spring", "Bahar"), "03": ("Summer", "Yaz")}[part]
    return f"{cal} {tr}" if language == "tr" else f"{en} {cal}"


def termed_gold(chunks, anchors: dict[str, str]) -> list[str]:
    """Gold for anchors keyed ``"<term>:<crn>"`` (empty anchor = any chunk of that syllabus)."""
    want = {k: _norm(v or "") for k, v in anchors.items()}
    out = []
    for c in chunks:
        key = f"{c.meta.get('term') or c.curriculum_term}:{c.meta.get('crn')}"
        if key not in want:
            continue
        if want[key] and want[key] not in _norm(c.text):
            continue
        out.append(c.chunk_id)
    return sorted(out)


class V3FactBuilder(FactBuilder):
    def syllabi_terms(self, ledgers: dict[str, list[dict]]) -> None:
        sections = {term: _syllabus_sections(rows) for term, rows in ledgers.items()}
        chunks = [c for c in self.corpus.chunks if c.data_role == "course_syllabus"]
        crns: dict[tuple[str, str], set[str]] = defaultdict(set)   # (course, term) -> crns
        title_of: dict[str, str] = {}
        section_of: dict[tuple[str, str], str] = {}
        for c in chunks:
            term = str(c.meta.get("term") or c.curriculum_term)
            crn = str(c.meta.get("crn"))
            crns[(c.course_id, term)].add(crn)
            title_of.setdefault(c.course_id, c.course_title)
            section_of[(term, crn)] = str(c.meta.get("section") or "")
        terms_of: dict[str, list[str]] = defaultdict(list)
        for course, term in crns:
            terms_of[course].append(term)
        for course in terms_of:
            terms_of[course].sort(reverse=True)

        def sec(term: str, crn: str) -> dict[str, str]:
            return (sections.get(term) or {}).get(crn) or {}

        def lo(term: str, crn: str) -> str:
            return sec(term, crn).get("Learning Outcomes:", "")

        def sdg(term: str, crn: str) -> str:
            for h, b in sec(term, crn).items():
                if h.startswith("Sustainable Development Goals"):
                    return b
            return ""

        def anchor(body: str) -> str:
            return _norm(body)[:40]

        def make(family: str, anchors: dict[str, str], slots: dict[str, str], key: str, term: str,
                 notes: str = "") -> None:
            gold = termed_gold(chunks, anchors)
            if gold:
                self.add(Fact(family, gold, slots, None, term, gold_doc={"anchors": anchors}, key=key,
                              notes=notes))

        courses = sorted(terms_of)
        title_counts = Counter(title_of.values())
        for course in self._sample(courses, len(courses))[:420]:
            newest = terms_of[course][0]
            with_lo = {crn for crn in crns[(course, newest)] if len(_norm(lo(newest, crn))) > 40}
            if not with_lo:
                continue
            note = f"newest term {newest}; other terms {terms_of[course][1:]}"
            make("syl_outcomes", {f"{newest}:{c}": anchor(lo(newest, c)) for c in with_lo},
                 {"course": course}, f"so|{course}", newest, note)
            title = title_of[course]
            if title_counts[title] == 1 and len(title.split()) >= 2:
                make("syl_title", {f"{newest}:{c}": anchor(lo(newest, c)) for c in with_lo},
                     {"course": course, "title": title}, f"sl|{course}", newest, note)
        for course in self._sample(courses, len(courses))[:300]:
            newest = terms_of[course][0]
            make("syl_assessment", {f"{newest}:{c}": "" for c in crns[(course, newest)]},
                 {"course": course}, f"sa|{course}", newest, f"newest term {newest}")
        for course in self._sample(courses, len(courses))[:260]:
            newest = terms_of[course][0]
            group = sorted(crns[(course, newest)])
            if len(group) < 2:
                continue
            for crn in group:
                section = section_of.get((newest, crn), "")
                if section and sum(section_of.get((newest, x)) == section for x in group) == 1:
                    make("syl_section", {f"{newest}:{crn}": ""}, {"course": course, "section": section},
                         f"sc|{newest}|{crn}", newest)
        for course in self._sample(courses, len(courses))[:240]:
            newest = terms_of[course][0]
            have = {crn for crn in crns[(course, newest)] if len(_norm(sdg(newest, crn))) > 3}
            if have:
                make("syl_sdg", {f"{newest}:{c}": anchor(sdg(newest, c))[:30] for c in have},
                     {"course": course}, f"sd|{course}", newest)
        # Explicit-term questions: courses with syllabi in at least two terms; ask for an older one.
        multi = [c for c in courses if len(terms_of[c]) >= 2]
        for course in self._sample(multi, len(multi))[:260]:
            older = self.rng.choice(terms_of[course][1:])
            with_lo = {crn for crn in crns[(course, older)] if len(_norm(lo(older, crn))) > 40}
            if not with_lo:
                continue
            make("syl_term", {f"{older}:{c}": anchor(lo(older, c)) for c in with_lo},
                 {"course": course, "synterm": term_label(older), "synterm_tr": term_label(older, "tr"),
                  "synterm_cal": calendar_label(older), "synterm_cal_tr": calendar_label(older, "tr")},
                 f"sy|{course}|{older}", older, f"asked term {older}; newer {terms_of[course][0]} is a hard negative")
        # Topic: an outcome clause from a course's newest syllabus; gold = newest-term chunks
        # (per owning course) that contain the clause.
        clauses: list[tuple[str, str]] = []
        for course in courses:
            newest = terms_of[course][0]
            for crn in sorted(crns[(course, newest)]):
                clauses.extend((course, cl) for cl in _outcome_clauses(lo(newest, crn)))
        seen: set[str] = set()
        made = 0
        for course, clause in self._sample(clauses, len(clauses)):
            if made >= 240:
                break
            a = _norm(clause)
            if a in seen:
                continue
            seen.add(a)
            owners = {c.course_id for c in chunks if a in _norm(c.text)}
            if not owners or len(owners) > 3:
                continue
            anchors = {}
            for owner in owners:
                newest = terms_of[owner][0]
                for crn in crns[(owner, newest)]:
                    anchors[f"{newest}:{crn}"] = a
            gold = termed_gold(chunks, anchors)
            if not gold:
                continue
            made += 1
            self.add(Fact("syl_topic", gold, {"clause": clause}, None, None,
                          gold_doc={"anchors": anchors}, key=f"sp|{a[:60]}"))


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
    info = FAMILY_INFO[fact.family]
    return {
        "id": f"v3_{item_no:05d}",
        "question": tpl.format(**slots),
        "language": lang,
        "family": fact.family,
        "qtype": info["qtype"],
        "source": info["source"],
        "intent": info["intent"],
        "hard_negative": bool(info.get("hard_negative")),
        "template_id": tid,
        "template_heldout": bool(is_held),
        "program": fact.program,
        # curriculum_term = the student's entry/curriculum term (curriculum items only);
        # academic_term = the term a syllabus documents (syllabus items only). Never mixed.
        "curriculum_term": fact.curriculum_term if info["source"] in ("curriculum", "minor") else None,
        "academic_term": fact.curriculum_term if info["source"] == "syllabus" else None,
        "expected_chunk_ids": list(fact.gold),
        "multi_evidence": len(fact.gold) > 1,
        "gold_doc": fact.gold_doc,
        "notes": fact.notes,
        "origin": "generated_v3",
        "split": split,
    }


def scope_filter(item: dict) -> dict | None:
    from modules.retrieval_policy import build_metadata_filter

    profile = {}
    if item.get("program"):
        profile["major"] = item["program"]
    if item.get("curriculum_term") and item["source"] == "curriculum":
        profile["curriculum_term"] = item["curriculum_term"]
    return build_metadata_filter(item["intent"], profile)


def split_facts(facts: list[Fact], rng: random.Random) -> dict[str, list[Fact]]:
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
    by_family: dict[str, list[str]] = defaultdict(list)
    keys = sorted(comps)
    rng.shuffle(keys)
    for k in keys:
        by_family[comps[k][0].family].append(k)
    out: dict[str, list[Fact]] = {"dev": [], "test": []}
    for _family, ks in sorted(by_family.items()):
        n_dev = int(round(0.4 * len(ks)))
        out["dev"] += [f for k in ks[:n_dev] for f in comps[k]]
        out["test"] += [f for k in ks[n_dev:] for f in comps[k]]
    return out


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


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
        # identical wording with different gold -> one row, union gold
        by_q: dict[str, list[dict]] = defaultdict(list)
        for r in rows:
            by_q[r["question"]].append(r)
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
    questions = {s: {i["question"] for i in rows} for s, rows in items.items()}
    if gold["dev"] & gold["test"] or questions["dev"] & questions["test"]:
        sys.exit("LEAKAGE between dev and test")
    if any(i["template_heldout"] for i in items["dev"]):
        sys.exit("held-out template in dev")
    v2_questions = set()
    for split in ("train", "dev", "test"):
        path = BENCH_DIR / f"retrieval_v2_{split}.jsonl"
        if path.exists():
            v2_questions |= {json.loads(l)["question"] for l in path.read_text(encoding="utf-8").splitlines() if l.strip()}
    reused = sum(i["question"] in v2_questions for rows in items.values() for i in rows)
    if reused:
        sys.exit(f"{reused} v3 questions repeat v2 wording")

    out_dir = Path(args.out_dir)
    digests = {}
    for split, rows in items.items():
        path = out_dir / f"{PREFIX}_{split}.jsonl"
        path.write_text("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows),
                        encoding="utf-8")
        digests[split] = sha256_file(path)
        print(f"{split}: n={len(rows)} source={dict(Counter(r['source'] for r in rows))} "
              f"qtype={dict(Counter(r['qtype'] for r in rows))} lang={dict(Counter(r['language'] for r in rows))} "
              f"heldout={sum(r['template_heldout'] for r in rows)}")
    meta = {
        "benchmark": "retrieval_v3",
        "seed": args.seed,
        "builder": "server/evaluation/build_retrieval_benchmark_v3.py",
        "builder_sha256": sha256_file(Path(__file__)),
        "corpus_fingerprint": corpus.fingerprint,
        "corpus_chunks": len(corpus),
        "syllabus_terms": sorted(ledgers),
        "counts": {s: len(r) for s, r in items.items()},
        "sha256": digests,
        "split_policy": "gold-chunk connected components, stratified by family, 40% dev / 60% test; "
                        "held-out templates only in test",
        "ground_truth": "deterministic predicates over authoritative corpus rows; syllabus gold term-aware "
                        "(newest term unless the question names one); no model output",
    }
    (out_dir / f"{PREFIX}_meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
