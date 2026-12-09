"""Generation v2 addendum B: topic / skill / aim wording gets the official course card, and a
question that names two different courses never gets a one-course card."""

import pytest

from modules import official_lookup


@pytest.mark.parametrize("question", [
    "MATH 201 dersinde hangi konular işleniyor?",
    "CS 408 dersi hangi becerileri kazandırıyor?",
    "IE 311 dersinin amacı ne?",
    "PSY 201 dersinde neler öğreniliyor?",
    "What will I learn in MATH 201?",
    "What skills does OPIM 390 aim to build?",
    "Give me an overview of MATH 306.",
])
def test_topic_skill_and_aim_wording_is_an_overview_question(question):
    assert official_lookup.is_course_overview_question(question)


@pytest.mark.parametrize("question", [
    "NS 101 ve NS 102 arasındaki fark nedir?",
    "CS 306 vs CS 310: how are their topics different?",
    "MATH 201 ile MATH 204 içerik olarak nasıl ayrılıyor?",
])
def test_two_courses_never_get_a_one_course_card(question):
    assert not official_lookup.is_course_overview_question(question)
    assert official_lookup.course_overview(question, language="tr") is None


@pytest.mark.parametrize("question", [
    "Is PSY 201 recorded so I can watch the lectures later?",
    "MATH 204 dersinin sınıf ortalaması geçen yıl kaçtı?",
    "What topics usually come up in past exams for CS 300?",
    "CS 300 finalinde hangi konular çıkıyor?",
    "MATH 201 vizesinde hangi konular var?",
])
def test_unanswerable_specifics_are_not_overview_questions(question):
    assert not official_lookup.is_course_overview_question(question)


def test_same_course_named_twice_is_still_one_course():
    assert official_lookup.is_course_overview_question("CS 306 dersinin konuları neler, CS 306 zor mu?")
