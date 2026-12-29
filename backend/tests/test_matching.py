"""Tests for the matching rules. Run from the project folder: python -m pytest"""

import pytest

from backend.app.matching import (
    Entry,
    Recipient,
    differences,
    find_matches,
    is_confident,
    is_kim_address,
    name_tokens,
    normalise_street,
    normalise_text,
)


def entry(id, name, street, postcode="48488", town="Emsbüren", kim="x@a.kim.telematik"):
    return Entry(id=id, display_name=name, street=street, postcode=postcode, town=town, kim_address=kim)


def test_normalise_text_spells_out_umlauts_and_drops_punctuation():
    assert normalise_text("Müller-Lüdenscheidt, Dr.") == "mueller luedenscheidt dr"
    assert normalise_text("Straße") == "strasse"


def test_name_tokens_drop_titles():
    assert name_tokens("Dr. med. Anna Müller") == {"anna", "mueller"}
    assert name_tokens("Frau Prof. Dr. Anna Mueller") == {"anna", "mueller"}


def test_street_spellings_meet():
    assert normalise_street("Lindenstr. 12") == ("lindenstr", "12")
    assert normalise_street("Linden-Straße 12") == ("lindenstr", "12")
    assert normalise_street("Lindenstrasse 12 a") == ("lindenstr", "12a")
    assert normalise_street("Am Markt 3") == ("am markt", "3")


def test_sample_letter_finds_its_entry():
    # The sample address from the test letter, 21 Dec 2026.
    letter = Recipient(name="Erika Mustermann", street="Lindenstr. 12", postcode="48488", town="Emsbüren")
    book = [entry(1, "Dr. med. Erika Mustermann", "Lindenstraße 12")]
    matches = find_matches(letter, book)
    assert [m.entry.id for m in matches] == [1]
    assert matches[0].score == 1.0
    assert is_confident(matches)


def test_other_postcode_never_matches():
    letter = Recipient(name="Anna Müller", street="Hauptstr. 1", postcode="48488")
    assert find_matches(letter, [entry(1, "Anna Müller", "Hauptstr. 1", postcode="48149")]) == []


def test_same_building_other_doctor_is_not_shown():
    # Same street and number, different person: street alone is not enough.
    letter = Recipient(name="Anna Müller", street="Hauptstr. 1", postcode="48488")
    assert find_matches(letter, [entry(1, "Peter Schmidt", "Hauptstr. 1")]) == []


def test_practice_entry_still_matches_doctor_name():
    letter = Recipient(name="Dr. Anna Müller", street="Hauptstr. 1", postcode="48488")
    matches = find_matches(letter, [entry(1, "Gemeinschaftspraxis Müller und Kollegen", "Hauptstr. 1")])
    assert len(matches) == 1
    assert 0.5 <= matches[0].score < 0.85  # shown, but not "confident"


def test_two_close_matches_are_not_confident():
    letter = Recipient(name="Anna Müller", street="Hauptstr. 1", postcode="48488")
    book = [entry(1, "Anna Müller", "Hauptstr. 1"), entry(2, "Anna Müller", "Hauptstr. 1", kim="y@a.kim.telematik")]
    matches = find_matches(letter, book)
    assert len(matches) == 2
    assert not is_confident(matches)


def test_kim_address_format():
    assert is_kim_address("praxis-mueller@anbieter.kim.telematik")
    assert not is_kim_address("praxis-mueller@gmail.com")
    assert not is_kim_address("no at sign.kim.telematik")


@pytest.mark.parametrize("name, street, expected", [
    ("Dr. med. Anna Müller", "Hauptstr. 1", []),            # title and spelling do not count
    ("Anna Mueller", "Haupt-Straße 1", []),
    ("Müller", "Hauptstraße 1", ["name"]),                  # first name unconfirmed
    ("Gemeinschaftspraxis Dr. Anna Müller", "Hauptstraße 1", ["name"]),
    ("Anna Müller", "Hauptstraße 2", ["street"]),           # other house number
    ("Peter Müller", "Bergweg 9", ["name", "street"]),
])
def test_differences_to_check(name, street, expected):
    entry = Entry(id=1, display_name="Dr. Anna Müller", street="Hauptstraße 1", postcode="48488",
                  town="Emsbüren", kim_address="a@test.kim.telematik")
    assert differences(Recipient(name=name, street=street, postcode="48488"), entry) == expected
