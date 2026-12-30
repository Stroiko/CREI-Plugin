"""Signal derivation tests. Account JSON shape mirrors the live BCPAO
/api/v1/account response (verified 2026-08-23); names/addresses synthetic."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]
                       / "plugins" / "crei" / "skills" / "county-records" / "scripts"))

from enrich import derive_signals


def account(**over):
    base = {
        "account": "1234567",
        "parcelID": "29-37-33-GT-1138-22",
        "siteAddress": "1478 SUMMER ST SE PALM BAY FL 32909",
        "owner": "DOE, JOHN",
        "mailingAddress": {
            "addr1": "1478 SUMMER ST SE", "addr2": "", "city": "PALM BAY",
            "state": "FL", "zip": "32909", "country": "", "isForeign": False,
        },
        "saleInfo": "02/21/2015 $35,000 Improved",
        "propertyUse": {"code": "0110", "description": "SINGLE FAMILY RESIDENCE"},
        "marketValue": "$310,000",
    }
    base.update(over)
    return base


AS_OF = "2026-08-23"


def test_owner_occupied_not_absentee():
    s = derive_signals("DOE, JOHN", account(), "FL", AS_OF)
    assert not s["absentee_owner"] and not s["out_of_state_owner"]


def test_absentee_in_state():
    a = account(mailingAddress={"addr1": "5307 AMERSHAM LN", "addr2": "",
                                "city": "SAINT CLOUD", "state": "FL",
                                "zip": "34771", "country": "", "isForeign": False})
    s = derive_signals("DOE, JOHN", a, "FL", AS_OF)
    assert s["absentee_owner"] and not s["out_of_state_owner"]


def test_out_of_state_is_also_absentee():
    a = account(mailingAddress={"addr1": "9 PINE RD", "addr2": "", "city": "DAYTON",
                                "state": "OH", "zip": "45402", "country": "",
                                "isForeign": False})
    s = derive_signals("DOE, JOHN", a, "FL", AS_OF)
    assert s["absentee_owner"] and s["out_of_state_owner"]


def test_entity_owner_is_small_investor():
    # A single LLC on an ordinary residential parcel is the tired-landlord path.
    s = derive_signals("3ELEVEN LLC", account(owner="3ELEVEN LLC"), "FL", AS_OF)
    assert s["owner_profile"] == "SMALL_INVESTOR"


def test_individual_owner_profile():
    s = derive_signals("DOE, JOHN", account(), "FL", AS_OF)
    assert s["owner_profile"] == "INDIVIDUAL"


def test_long_tenure():
    s = derive_signals("DOE, JOHN", account(saleInfo="02/21/2015 $35,000 Improved"), "FL", AS_OF)
    assert s["tenure_years"] is not None and s["tenure_years"] > 10
    a = account(saleInfo="02/21/2024 $35,000 Improved")
    s2 = derive_signals("DOE, JOHN", a, "FL", AS_OF)
    assert s2["tenure_years"] is not None and s2["tenure_years"] < 3


def test_vacant_flag():
    a = account(propertyUse={"code": "0010",
                             "description": "VACANT RESIDENTIAL LAND (SINGLE FAMILY, PLATTED)"})
    s = derive_signals("DOE, JOHN", a, "FL", AS_OF)
    assert s["vacant_land_flag"]


def test_null_account_yields_unenriched():
    s = derive_signals("DOE, JOHN", None, "FL", AS_OF)
    assert s["enriched"] is False
    assert not s["absentee_owner"] and s["tenure_years"] is None


# --- last sale price: a token-price deed is not the purchase price ----------

def flipped_account(**over):
    """Bought for $200,000. A $100 deed recorded days later (a transfer into
    an LLC, say) now sits first in the sales history."""
    fields = {
        "marketValue": "$230,000",
        "saleInfo": "06/10/2021 $200,000 Improved",
        "salesHistory": [{"salePrice": 100, "saleDate": "2021-06-21T00:00:00"},
                         {"salePrice": 200000, "saleDate": "2021-06-10T00:00:00"},
                         {"salePrice": 60000, "saleDate": "2015-05-01T00:00:00"}],
    }
    fields.update(over)
    return account(**fields)


def test_token_price_deed_is_not_the_purchase_price():
    s = derive_signals("DOE, JOHN", flipped_account(), "FL", AS_OF, min_sale_price=1000)
    assert s["last_sale_price"] == 200000
    assert s["appreciation"] == 30000


def test_sale_at_the_minimum_price_counts_as_a_purchase():
    a = flipped_account(salesHistory=[{"salePrice": 999}, {"salePrice": 1000},
                                      {"salePrice": 60000}])
    s = derive_signals("DOE, JOHN", a, "FL", AS_OF, min_sale_price=1000)
    assert s["last_sale_price"] == 1000


def test_sale_info_supplies_the_price_when_history_holds_only_token_deeds():
    a = flipped_account(saleInfo="08/15/2002 $90,000 Improved",
                        salesHistory=[{"salePrice": None}, {"salePrice": 100}])
    s = derive_signals("DOE, JOHN", a, "FL", AS_OF, min_sale_price=1000)
    assert s["last_sale_price"] == 90000


def test_token_price_in_sale_info_is_not_the_purchase_price_either():
    a = flipped_account(saleInfo="06/21/2021 $100 Improved", salesHistory=[])
    s = derive_signals("DOE, JOHN", a, "FL", AS_OF, min_sale_price=1000)
    assert s["last_sale_price"] is None
    assert s["appreciation"] is None        # unknown, not a $229,900 gain


# --- possible no structure --------------------------------------------------

def test_improved_use_with_zero_building_area_is_flagged():
    s = derive_signals("DOE, JOHN", account(totalBaseArea=0), "FL", AS_OF)
    assert s["possible_no_structure"] is True


def test_building_area_on_record_is_not_flagged():
    s = derive_signals("DOE, JOHN", account(totalBaseArea=1455), "FL", AS_OF)
    assert s["possible_no_structure"] is False


def test_vacant_land_is_not_flagged_for_having_no_structure():
    a = account(totalBaseArea=0, propertyUse={
        "code": "0010", "description": "VACANT RESIDENTIAL LAND (SINGLE FAMILY, PLATTED)"})
    s = derive_signals("DOE, JOHN", a, "FL", AS_OF)
    assert s["possible_no_structure"] is False


def test_unreported_building_area_is_not_flagged():
    # Most appraisers don't supply the field. Missing is unknown, not zero.
    assert derive_signals("DOE, JOHN", account(), "FL", AS_OF)["possible_no_structure"] is False
    assert derive_signals("DOE, JOHN", None, "FL", AS_OF)["possible_no_structure"] is False
