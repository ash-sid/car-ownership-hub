from dataclasses import dataclass
from datetime import date

import pytest

from carhub.services.recall_pairing import (
    campaign_codes,
    categories,
    group_same,
    same_recall,
)


@dataclass(frozen=True)
class R:
    source: str
    component: str | None
    recall_date: date | None
    manufacturer_campaign_number: str | None = None
    name: str = ""


def test_categories_map_both_vocabularies() -> None:
    assert categories("NHTSA", "STEERING:ELECTRIC POWER ASSIST SYSTEM") == {"steering"}
    assert categories("TC", "Steering") == {"steering"}
    assert categories("NHTSA", "AIR BAGS:SENSOR; SEAT BELTS:FRONT") == {"restraints"}
    assert categories("TC", "Seats And Restraints") == {"restraints"}
    assert categories("TC", "Lights And Instruments") == {"lights", "electrical"}
    assert categories("NHTSA", "SOMETHING NEW:PART") == {"other"}
    assert categories("TC", None) == {"other"}


@pytest.mark.parametrize(
    ("raw", "codes"),
    [
        ("HP27 / HP28 & AM19 / AM20", {"HP27", "HP28", "AM19", "AM20"}),
        ("22S10", {"22S10"}),
        ("Refer to Comments", set()),
        ("KGC, KGD", set()),  # no digit: too likely to be a word
        ("Recall 2018", set()),  # bare year
        (None, set()),
    ],
)
def test_campaign_codes(raw: str | None, codes: set[str]) -> None:
    assert campaign_codes(raw) == codes


def test_unmapped_components_are_not_paired_on_date_alone() -> None:
    nhtsa = R("NHTSA", "EQUIPMENT", date(2023, 3, 1))
    tc = R("TC", None, date(2023, 3, 6))
    assert not same_recall(nhtsa, tc)


def test_same_recall_by_date_and_system() -> None:
    nhtsa = R("NHTSA", "STEERING:ELECTRIC POWER ASSIST SYSTEM", date(2018, 9, 27), "C2N, P2O")
    tc = R("TC", "Steering", date(2018, 9, 27), "HN49")
    assert same_recall(nhtsa, tc)
    assert same_recall(tc, nhtsa)


def test_same_recall_by_shared_manufacturer_code_months_apart() -> None:
    nhtsa = R("NHTSA", "EQUIPMENT:OTHER", date(2022, 1, 10), "22S10")
    tc = R("TC", "Electrical", date(2022, 4, 2), "22S10 / 22C05")
    assert same_recall(nhtsa, tc)


@pytest.mark.parametrize(
    ("a", "b"),
    [
        # Same source never pairs.
        (R("TC", "Steering", date(2018, 9, 27)), R("TC", "Steering", date(2018, 9, 27))),
        # Close dates, different systems.
        (
            R("NHTSA", "FUEL SYSTEM, GASOLINE", date(2023, 3, 9)),
            R("TC", "Steering", date(2023, 3, 9)),
        ),
        # Same system, too far apart, no shared code.
        (R("NHTSA", "STEERING", date(2018, 1, 1)), R("TC", "Steering", date(2018, 3, 1))),
        # Shared code but years apart: a reused code.
        (
            R("NHTSA", "STEERING", date(2010, 1, 1), "AB12"),
            R("TC", "Brakes", date(2016, 1, 1), "AB12"),
        ),
        # Unknown date.
        (R("NHTSA", "STEERING", None), R("TC", "Steering", date(2018, 3, 1))),
    ],
)
def test_not_the_same_recall(a: R, b: R) -> None:
    assert not same_recall(a, b)


def test_group_same_merges_twins_and_puts_nhtsa_first() -> None:
    tc_steer = R("TC", "Steering", date(2018, 9, 27), name="tc-steer")
    fuel = R("NHTSA", "FUEL SYSTEM, GASOLINE", date(2017, 7, 13), name="fuel")
    nhtsa_steer = R("NHTSA", "STEERING", date(2018, 9, 26), name="nhtsa-steer")

    groups = group_same([tc_steer, fuel, nhtsa_steer])

    assert [[r.name for r in g] for g in groups] == [["nhtsa-steer", "tc-steer"], ["fuel"]]


def test_group_same_joins_a_recall_nhtsa_split_in_two() -> None:
    tc = R("TC", "Seats And Restraints", date(2023, 3, 9), "HP27 / AM19", name="tc")
    belts = R("NHTSA", "SEAT BELTS", date(2023, 3, 9), name="belts")
    bags = R("NHTSA", "AIR BAGS", date(2023, 3, 10), name="bags")

    [group] = group_same([tc, belts, bags])

    assert [r.name for r in group] == ["belts", "bags", "tc"]
