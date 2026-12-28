from carhub.naming import name_key
from carhub.services import recall_notice


def test_every_manufacturer_page_is_https_and_keyed_canonically() -> None:
    assert recall_notice.MANUFACTURER_PAGES
    for key, (label, url) in recall_notice.MANUFACTURER_PAGES.items():
        assert key == name_key(key), key
        assert url.startswith("https://"), key
        assert label, key


def test_notice_lists_nhtsa_then_the_manufacturer_then_canada_for_a_known_make() -> None:
    checks = recall_notice.notice_checks("HONDA")

    assert checks[0].label == "NHTSA recall lookup (US)"
    assert "Honda" in checks[1].label
    assert checks[1].url == recall_notice.MANUFACTURER_PAGES["HONDA"][1]
    assert checks[-1].label == "Manufacturer or dealer (Canada)"
    assert len(checks) == 3


def test_notice_has_no_manufacturer_entry_for_an_unknown_make() -> None:
    assert recall_notice.manufacturer_check("NOSUCHMAKE") is None
    assert recall_notice.notice_checks("NOSUCHMAKE") == recall_notice.VIN_CHECKS


def test_manufacturer_entry_does_not_promise_warranty_extensions() -> None:
    check = recall_notice.manufacturer_check("TOYOTA")

    assert check is not None
    assert "warranty" not in check.how.lower()
