"""End-to-end tests of the parse and score commands, run on files in a temp
directory against the real county configs. Every name, address, case number
and instrument number is made up; the legal descriptions are public plat
references already used in the parser tests.
"""
import argparse
import csv
import json
import sys
from pathlib import Path

_SCRIPTS = (Path(__file__).resolve().parents[1]
            / "plugins" / "crei" / "skills" / "county-records" / "scripts")
sys.path.insert(0, str(_SCRIPTS))

from run_pipeline import cmd_parse, cmd_score

SCORING = json.loads((_SCRIPTS.parent / "config" / "scoring.json")
                     .read_text(encoding="utf-8"))

# Constructs Brevard parcel 26-36-02-MM-10-82.
BREVARD_LEGAL = "LT 82 BLK 10 PB 28 PG 67  HOLIDAY SPRINGS AT SUNTREE S 02 T 26 R 36 SUBID MM"
BREVARD_PARCEL = "26-36-02-MM-10-82"
GOVOS_LEGAL = "Subdivision - Name: WO SMITH Lot: 11 Township: LANCASTER"

PERSON = "ROE, ROBIN"
OWNER = "DOE, JOHN"
LENDER = "SUNNYSIDE LENDING LLC"


def write_csv(path, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def acclaim_row(instrument, plaintiff, defendant, legal=BREVARD_LEGAL):
    """One row of an Acclaim export (Brevard, and the GovOS grid transcription,
    which uses the same column names)."""
    return {"U": "", "DirectName": plaintiff, "IndirectName": defendant,
            "RecordDate": "12/28/2026 9:15:00 AM", "DocTypeDescription": "LIS PENDENS",
            "InstrumentNumber": instrument, "DocLegalDescription": legal,
            "CaseNumber": "05-2026-CA-000001-XXCA-BC"}


def landmark_row(instrument, plaintiff, defendants):
    return {"Status": "V", "Direct Name": plaintiff, "Reverse Name": defendants,
            "Record Date Search": "12/28/2026", "Doc Type": "LIS PENDENS",
            "Instrument #": instrument,
            "Legal": "Case Number: 502026CA000001XXXAMB\nL: 64 SUB: SOME LAKES PARCEL K",
            "Lot": "64", "Block": "", "Unit": "", "Subdivision": "SOME LAKES PARCEL K",
            "Section": "01", "Township": "47", "Range": "41"}


def parse(tmp_path, county, rows):
    """Run the parse command; return ({instrument: record}, {instrument: reason})."""
    raw = tmp_path / "raw.csv"
    write_csv(raw, rows)
    cmd_parse(argparse.Namespace(csv=str(raw), county=county, out=str(tmp_path)))
    records = json.loads((tmp_path / "parsed.json").read_text(encoding="utf-8"))["records"]
    review_path = tmp_path / "review.csv"
    review = {}
    if review_path.exists():
        with open(review_path, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                key = r.get("InstrumentNumber") or r.get("Instrument #")
                review[key] = r["review_reason"]
    return {r["instrument"]: r for r in records}, review


def score(tmp_path, parcels, scoring=None):
    """Run the score command on tmp_path/parsed.json; return (leads, csv rows, summary)."""
    (tmp_path / "parcels.json").write_text(json.dumps(parcels), encoding="utf-8")
    scoring_path = None
    if scoring is not None:
        scoring_path = tmp_path / "scoring.json"
        scoring_path.write_text(json.dumps(scoring), encoding="utf-8")
    cmd_score(argparse.Namespace(
        parsed=str(tmp_path / "parsed.json"), parcels=str(tmp_path / "parcels.json"),
        county="brevard-fl", out=str(tmp_path), as_of="2026-12-30",
        scoring=str(scoring_path) if scoring_path else None))
    leads = json.loads((tmp_path / "leads.json").read_text(encoding="utf-8"))
    with open(tmp_path / "leads.csv", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    return leads, rows, (tmp_path / "summary.md").read_text(encoding="utf-8")


def brevard_account(**over):
    acct = {
        "parcelID": BREVARD_PARCEL,
        "owner": OWNER,
        "siteAddress": "12 EXAMPLE ST MELBOURNE FL 32940",
        "mailingAddress": {"addr1": "12 EXAMPLE ST", "city": "MELBOURNE",
                           "state": "FL", "isForeign": False},
        "propertyUse": {"description": "SINGLE FAMILY RESIDENCE"},
        "marketValue": "$230,000",
        "saleInfo": "06/10/2021 $200,000 Improved",
        "salesHistory": [{"salePrice": 100, "saleDate": "2021-06-21T00:00:00"},
                         {"salePrice": 200000, "saleDate": "2021-06-10T00:00:00"}],
        "valueSummary": [{"marketVal": 230000, "assessedVal": 230000}],
        "totalBaseArea": 1400,
    }
    acct.update(over)
    return acct


# --- parse: a lender named as defendant is not a lead -----------------------

def test_individual_suing_a_lender_goes_to_review(tmp_path):
    records, review = parse(tmp_path, "brevard-fl", [
        acclaim_row("2026000001", PERSON, LENDER),
        acclaim_row("2026000002", LENDER, OWNER),
        acclaim_row("2026000003", PERSON, OWNER),
    ])
    assert review == {"2026000001": "lender_is_defendant"}
    assert sorted(records) == ["2026000002", "2026000003"]


def test_association_suing_a_lender_stays_a_lead(tmp_path):
    # A lender that took title and stopped paying HOA dues is the owner. Only
    # an individual plaintiff marks the defendant as a creditor.
    records, review = parse(tmp_path, "brevard-fl", [
        acclaim_row("2026000004", "SOME HOA INC", LENDER),
    ])
    assert review == {}
    assert sorted(records) == ["2026000004"]


def test_lender_defendant_rows_do_not_trip_the_format_warning(tmp_path, capsys):
    # Half the rows land in review, but none of them failed to parse.
    parse(tmp_path, "brevard-fl", [
        acclaim_row("2026000001", PERSON, LENDER),
        acclaim_row("2026000002", LENDER, OWNER),
    ])
    assert "WARNING" not in capsys.readouterr().err


def test_landmark_lender_defendant_goes_to_review(tmp_path):
    # Landmark takes the defendant from the first line of Reverse Name, after
    # the common fields are read.
    records, review = parse(tmp_path, "palm-beach-fl", [
        landmark_row("20260000001", "ROE ROBIN", LENDER),
        landmark_row("20260000002", "SOME HOA INC", "DOE JOHN\nDOE JANE"),
    ])
    assert review == {"20260000001": "lender_is_defendant"}
    assert sorted(records) == ["20260000002"]


def test_inverted_county_checks_the_resolved_parties(tmp_path):
    # Bexar: the grantor (DirectName) is the owner and the grantee is the
    # plaintiff. The second row is an ordinary lender foreclosure there, and
    # would look like "person sues lender" if the columns were read as-is.
    records, review = parse(tmp_path, "bexar-tx", [
        acclaim_row("20260000001", LENDER, PERSON, GOVOS_LEGAL),
        acclaim_row("20260000002", OWNER, LENDER, GOVOS_LEGAL),
    ])
    assert review == {"20260000001": "lender_is_defendant"}
    assert sorted(records) == ["20260000002"]


def test_undifferentiated_county_skips_the_lender_check(tmp_path):
    # Collin lists every party under both roles, so who sued whom is unknown.
    records, review = parse(tmp_path, "collin-tx", [
        acclaim_row("20260000001", PERSON, LENDER, GOVOS_LEGAL),
    ])
    assert review == {}
    assert sorted(records) == ["20260000001"]


# --- score: config reaches enrichment, flags reach the outputs --------------

def test_minimum_sale_price_is_read_from_scoring_config(tmp_path):
    parse(tmp_path, "brevard-fl", [acclaim_row("2026000002", LENDER, OWNER)])
    leads, rows, _ = score(tmp_path, {BREVARD_PARCEL: brevard_account()})
    assert leads[0]["signals"]["last_sale_price"] == 200000
    assert rows[0]["last_sale_price"] == "200000"

    lowered = json.loads(json.dumps(SCORING))
    lowered["equity"]["minSalePrice"] = 50
    leads, _, _ = score(tmp_path, {BREVARD_PARCEL: brevard_account()}, lowered)
    assert leads[0]["signals"]["last_sale_price"] == 100


def test_possible_no_structure_is_flagged_in_the_lead_list(tmp_path):
    parse(tmp_path, "brevard-fl", [acclaim_row("2026000002", LENDER, OWNER)])
    _, rows, summary = score(tmp_path, {BREVARD_PARCEL: brevard_account(totalBaseArea=0)})
    assert rows[0]["flags"] == "possible_no_structure"
    assert "possible no structure" in summary


def test_lead_with_a_building_on_record_has_no_flags(tmp_path):
    parse(tmp_path, "brevard-fl", [acclaim_row("2026000002", LENDER, OWNER)])
    _, rows, summary = score(tmp_path, {BREVARD_PARCEL: brevard_account()})
    assert rows[0]["flags"] == ""
    assert "possible no structure" not in summary
