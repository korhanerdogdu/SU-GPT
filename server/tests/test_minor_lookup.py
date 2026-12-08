"""Minor requirements are rendered from the official profile rows, every section included."""

import json
from pathlib import Path

from modules import minor_lookup

DATA = Path(__file__).resolve().parents[2] / "data" / "minors"


def test_parse_turkish_and_english_names_and_terms():
    assert minor_lookup.parse("İş analitiği yan dalı için hangi dersler gerekiyor?").code == "ANALY-MINOR"
    q = minor_lookup.parse("What does the Philosophy Minor Undergraduate Program minor require for 202201?")
    assert (q.code, q.term) == ("PHIL-MINOR", "202201")
    q = minor_lookup.parse("Can I count CS 412 towards the Business Analytics minor?")
    assert (q.code, q.courses) == ("ANALY-MINOR", ("CS 412",))
    assert minor_lookup.parse("yan dal yapmak istiyorum") is None
    assert minor_lookup.parse("Finans dersi almalı mıyım?") is None  # no minor cue


def test_every_section_and_total_come_from_the_profile_row():
    q = minor_lookup.parse("Conflict Analysis & Resolution minor requirements 202201")
    result = minor_lookup.lookup(q)
    rows = [json.loads(l) for l in (DATA / "CONF-MINOR" / "202201.jsonl").read_text().splitlines() if l.strip()]
    profile = next(r for r in rows if r["document_type"] == "minor_requirement_profile")
    body = minor_lookup.render(result, "en")
    assert f"**{profile['total_min_su_credits']} SU**" in body
    for cat in profile["categories"]:
        label = minor_lookup._CATEGORY[cat["category"]][1]
        assert f"| {label} | {cat['min_su_credits']} | {cat['min_courses']} |" in body
    assert "sabanciuniv.edu" in body


def test_pool_membership_and_term_fallback():
    yes = minor_lookup.lookup(minor_lookup.MinorQuery("ANALY-MINOR", courses=("CS 412",)))
    assert yes.course_checks == (("CS 412", "area_electives"),)
    no = minor_lookup.lookup(minor_lookup.MinorQuery("ANALY-MINOR", courses=("CS 999",)))
    assert minor_lookup.render(no, "tr").startswith("Hayır")
    later = minor_lookup.lookup(minor_lookup.MinorQuery("PHIL-MINOR"), entry_term="202601")
    assert later.term == "202501" and "202601" in minor_lookup.render(later, "en")
    none = minor_lookup.lookup(minor_lookup.MinorQuery("PHIL-MINOR"), entry_term="202101")
    assert none.status == "no_term"


def test_a_minor_that_does_not_exist_is_said_so_with_the_official_list():
    from modules import minor_lookup

    query = minor_lookup.parse("İşletme yan dalı için hangi dersler gerekiyor?")
    assert query is not None and query.code == "" and query.unknown_name == "isletme"
    result = minor_lookup.lookup(query)
    tr = minor_lookup.render(result, "tr")
    assert "bulamadım" in tr and "Finance" in tr and "Business Analytics" in tr
    en = minor_lookup.render(minor_lookup.lookup(minor_lookup.parse("Is there a minor in astrology?")), "en")
    assert "could not find" in en and "astrology" in en
    # Generic minor questions and known minors are unchanged.
    assert minor_lookup.parse("Bir yan dal yapabilir miyim?") is None
    assert minor_lookup.parse("Which minor should I take?") is None
    assert minor_lookup.parse("CS ile yan dal yapabilir miyim?") is None
    assert minor_lookup.parse("Ben bilgisayar bilimi yan dalı yapabilir miyim?").unknown_name == "bilgisayar bilimi"
    assert minor_lookup.parse("İş analitiği yan dalı için hangi dersler gerekiyor?").code == "ANALY-MINOR"
