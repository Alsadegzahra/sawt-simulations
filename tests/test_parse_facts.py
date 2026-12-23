"""Value parsing of caller sentences (D37)."""

from datetime import date

import pytest

import parse_facts as pf

T = date(2027, 1, 6)  # Wednesday


@pytest.mark.parametrize("text,value,certain", [
    ("tomorrow at 8 PM", "20:00", True), ("at 8 p.m.", "20:00", True), ("8pm", "20:00", True),
    ("at 20:00", "20:00", True), ("eight thirty pm", "20:30", True),
    ("8 o'clock in the evening", "20:00", True), ("8 o'clock tomorrow night", "20:00", True),
    ("8 o'clock", "20:00", False), ("at 8", "20:00", False), ("8:30 pm", "20:30", True),
    # D87: spelled-out times
    ("seven thirty p.m.", "19:30", True), ("eight o'clock", "20:00", False),
    ("at seven thirty", "19:30", False), ("seven forty-five in the evening", "19:45", True),
    ("change the time to seven thirty p.m. instead of seven", "19:30", True),
])
def test_times(text, value, certain):
    got = pf.extract("time", text, T)
    if value is None:
        return
    assert got == (value, certain)


@pytest.mark.parametrize("text,value,certain", [
    ("tomorrow", "2027-01-07", True), ("Thursday", "2027-01-07", True),
    ("January 7th, 2027", "2027-01-07", True), ("7 January", "2027-01-07", True),
    ("2027-01-07", "2027-01-07", True), ("next Thursday", "2027-01-07", False),
    ("day after tomorrow", "2027-01-08", True),
])
def test_dates(text, value, certain):
    assert pf.extract("date", text, T) == (value, certain)


def test_spelled_time_is_not_read_as_people_or_another_hour():
    assert ("19:00", False) not in pf.parse_times("at seven thirty")
    assert pf.parse_people("a table for seven thirty p.m.") == []


def test_people_names_phones():
    line = "Hi, I'm Sara, table for 4 tomorrow at 8 PM, my number is 0551234567."
    assert pf.extract("people", line, T) == (4, True)
    assert pf.extract("name", line, T) == ("Sara", True)
    assert pf.extract("phone", "on 2027-01-07 at 20:00, +966 55 123 4567", T) == ("0551234567", True)


def test_match_is_by_value_and_uncertain_is_not_no():
    fact = {"value": "20:00"}
    assert pf.match_fact("time", "at eight p.m.", fact, T) == pf.YES
    assert pf.match_fact("time", "at 8 o'clock", fact, T) == pf.UNCERTAIN
    assert pf.match_fact("time", "at 7 PM", fact, T) == pf.NO
