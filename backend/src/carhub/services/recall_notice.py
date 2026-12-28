"""What public recall data can and can't tell an owner, and where to check a VIN."""

from dataclasses import dataclass

DISCLAIMER = (
    "Public recall data lists the vehicles a recall covers by make, model and model "
    "year. It can't show whether this particular car has already been repaired, and "
    "some recalls cover only part of a model year's production. Check the VIN with "
    "NHTSA (US vehicles) or with the manufacturer or a dealer (Canadian vehicles) to "
    "confirm."
)

NHTSA_VIN_LOOKUP_URL = "https://www.nhtsa.gov/recalls"


@dataclass(frozen=True, slots=True)
class VinCheck:
    label: str
    url: str | None
    how: str


VIN_CHECKS = (
    VinCheck(
        label="NHTSA recall lookup (US)",
        url=NHTSA_VIN_LOOKUP_URL,
        how="Enter the VIN to see recalls the manufacturer reports as unrepaired.",
    ),
    VinCheck(
        label="Manufacturer or dealer (Canada)",
        url=None,
        how=(
            "Transport Canada doesn't offer a VIN search; the manufacturer's recall "
            "site or any dealer can check a VIN."
        ),
    ),
)


# Each maker's own recall page, which asks for a VIN and can hold more recent data than the
# public files. Keyed by canonical make key (see ``carhub.naming.name_key``, which upper-cases).
# Checked 2026-12-28: these pages loaded, or answered 403/503 to an automated request but
# were confirmed as the official page by search. Makes whose page could not be confirmed
# (for example Hyundai, BMW, Audi, Honda's sister brand Acura) are left out rather than
# guessed; they still get the NHTSA lookup. Re-check these when a link is reported broken.
_GM = "https://experience.gm.com/ownercenter/recalls"
_MOPAR = "https://www.mopar.com/en-us/my-vehicle/recalls/search.html"
MANUFACTURER_PAGES: dict[str, tuple[str, str]] = {
    "TOYOTA": ("Toyota recall lookup", "https://www.toyota.com/recall/"),
    "HONDA": ("Honda recall lookup", "https://owners.honda.com/service-maintenance/recalls"),
    "NISSAN": ("Nissan recall lookup", "https://www.nissanusa.com/owners/recalls-vin.html"),
    "INFINITI": ("Infiniti recall lookup", "https://www.infinitiusa.com/owners/recalls-vin.html"),
    "FORD": ("Ford recall lookup", "https://www.ford.com/support/recalls/"),
    "CHEVROLET": ("Chevrolet recall lookup (GM Owner Center)", _GM),
    "GMC": ("GMC recall lookup (GM Owner Center)", _GM),
    "BUICK": ("Buick recall lookup (GM Owner Center)", _GM),
    "CADILLAC": ("Cadillac recall lookup (GM Owner Center)", _GM),
    "CHRYSLER": ("Chrysler recall lookup (Mopar)", _MOPAR),
    "DODGE": ("Dodge recall lookup (Mopar)", _MOPAR),
    "JEEP": ("Jeep recall lookup (Mopar)", _MOPAR),
    "RAM": ("Ram recall lookup (Mopar)", _MOPAR),
    "KIA": ("Kia recall lookup", "https://owners.kia.com/us/en/recalls.html"),
    "SUBARU": ("Subaru recall lookup", "https://www.subaru.com/recalls"),
    "MAZDA": ("Mazda recall lookup", "https://www.mazdausa.com/owners/recalls"),
    "VOLKSWAGEN": (
        "Volkswagen recall lookup",
        "https://www.vw.com/en/owners-and-services/about-my-vehicle/recalls.html",
    ),
    "MERCEDESBENZ": (
        "Mercedes-Benz recall lookup",
        "https://www.mbusa.com/en/owners/manuals/recalls",
    ),
}


def manufacturer_check(make_key: str) -> VinCheck | None:
    """The maker's own VIN recall page, if we have a confirmed one for this make."""
    page = MANUFACTURER_PAGES.get(make_key)
    if page is None:
        return None
    label, url = page
    return VinCheck(
        label=label,
        url=url,
        how=(
            "Enter the VIN on the maker's own page. It can include recent updates that "
            "the public data lacks, so a listed recall may turn out not to cover this car."
        ),
    )


def notice_checks(make_key: str) -> tuple[VinCheck, ...]:
    """Where to check a VIN for this make: NHTSA, the maker if known, then Canada."""
    maker = manufacturer_check(make_key)
    if maker is None:
        return VIN_CHECKS
    return (VIN_CHECKS[0], maker, *VIN_CHECKS[1:])


def official_recall_url(source: str, campaign_number: str) -> str:
    """The recall's page on the publisher's own site."""
    if source == "TC":
        return (
            "https://wwwapps.tc.gc.ca/Saf-Sec-Sur/7/VRDB-BDRV/search-recherche/"
            f"detail.aspx?lang=eng&rn={campaign_number}"
        )
    return f"https://www.nhtsa.gov/recalls?nhtsaId={campaign_number}"
