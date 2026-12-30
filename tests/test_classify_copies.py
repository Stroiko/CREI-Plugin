"""Classifier cases that must hold in BOTH copies of classify.py.

Skills are self-contained, so score-property carries its own copy of the
county-records classifier. Every other test file imports `classify` by name,
and whichever copy is imported first wins for the whole pytest session. Each
copy is loaded here by path, so a fix applied to one and not the other fails.
All names are made up.
"""
import importlib.util
from pathlib import Path

import pytest

_SKILLS = Path(__file__).resolve().parents[1] / "plugins" / "crei" / "skills"


def _load(skill):
    path = _SKILLS / skill / "scripts" / "classify.py"
    spec = importlib.util.spec_from_file_location(
        "classify_" + skill.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(params=["county-records", "score-property"])
def classify(request):
    return _load(request.param)


# --- owner profile: a person is never an institution ------------------------

def test_person_owning_vacant_commercial_land_is_individual(classify):
    assert classify.classify_owner_profile(
        "DOE, JOHN", "VACANT COMMERCIAL LAND", 12000) == "INDIVIDUAL"


def test_person_owning_a_small_commercial_building_is_individual(classify):
    assert classify.classify_owner_profile(
        "DOE, JOHN", "COMMERCIAL OFFICE", 400000) == "INDIVIDUAL"


# The value ceiling: a commercial parcel worth $1.5M or more is an operation,
# not a household asset, whoever's name is on it.

def test_person_owning_a_large_commercial_building_is_institutional(classify):
    assert classify.classify_owner_profile(
        "DOE, JOHN", "COMMERCIAL OFFICE", 2_000_000) == "INSTITUTIONAL"


def test_commercial_value_ceiling_starts_at_1_5_million(classify):
    assert classify.classify_owner_profile(
        "DOE, JOHN", "COMMERCIAL OFFICE", 1_500_000) == "INSTITUTIONAL"
    assert classify.classify_owner_profile(
        "DOE, JOHN", "COMMERCIAL OFFICE", 1_499_999) == "INDIVIDUAL"


def test_value_ceiling_applies_to_commercial_use_only(classify):
    # An expensive house is still a person's house.
    assert classify.classify_owner_profile(
        "DOE, JOHN", "SINGLE FAMILY RESIDENCE", 2_000_000) == "INDIVIDUAL"


def test_person_on_commercial_parcel_of_unknown_value_is_individual(classify):
    assert classify.classify_owner_profile(
        "DOE, JOHN", "COMMERCIAL OFFICE", None) == "INDIVIDUAL"


def test_entity_on_commercial_use_is_still_institutional(classify):
    assert classify.classify_owner_profile(
        "EXAMPLE RENTALS LLC", "COMMERCIAL OFFICE", 400000) == "INSTITUTIONAL"


def test_commercial_use_with_no_owner_name_is_still_institutional(classify):
    # No name means nothing says a person owns it, so the use still decides.
    assert classify.classify_owner_profile(
        None, "COMMERCIAL OFFICE", 400000) == "INSTITUTIONAL"


# --- plaintiff type: insurers that hold mortgages are lenders ---------------

def test_annuity_and_life_company_is_a_lender(classify):
    assert classify.classify_plaintiff("SUNNYSIDE ANNUITY & LIFE CO") == "LENDER"


def test_life_insurance_company_is_a_lender(classify):
    assert classify.classify_plaintiff("SUNNYSIDE LIFE INSURANCE COMPANY") == "LENDER"


def test_title_insurer_is_not_a_lender(classify):
    # Title insurers file lis pendens over title disputes, not mortgage debt.
    assert classify.classify_plaintiff("SUNNYSIDE TITLE INSURANCE COMPANY") == "UNKNOWN"
