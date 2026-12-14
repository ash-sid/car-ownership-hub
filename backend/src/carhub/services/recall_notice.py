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


def official_recall_url(source: str, campaign_number: str) -> str:
    """The recall's page on the publisher's own site."""
    if source == "TC":
        return (
            "https://wwwapps.tc.gc.ca/Saf-Sec-Sur/7/VRDB-BDRV/search-recherche/"
            f"detail.aspx?lang=eng&rn={campaign_number}"
        )
    return f"https://www.nhtsa.gov/recalls?nhtsaId={campaign_number}"
