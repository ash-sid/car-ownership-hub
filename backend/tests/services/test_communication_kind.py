"""The classifier, checked against a hand-labelled table of real NHTSA lines.

Each case carries the NHTSA ID it came from. Summaries are the start of the real text
(the Q50 line is whole). Labels were set by reading each line, not by running the code.
"""

import pytest

from carhub.services.communication_kind import Classification, classify

BULLETIN = "Service Bulletin/Repair Instructions"
WARRANTY = "Warranty Program/Extension"
CAMPAIGN = "Service Campaign"

Q50 = (
    "***** Retailer Announcement ***** INFINITI is committed to providing the highest levels "
    "of product quality and customer satisfaction. Therefore, INFINITI is conducting a warranty "
    "extension to Full Useful Life (FUL) of 10 years or 120,000 miles, whichever occurs first, "
    "if white smoke or oil leak occurs with MIL-On condition that requires replacement of the "
    "turbocharger assembly on model year 2016-2018 Q50 and model year 2017-2018 Q60. All other "
    "warranty terms, limitations, and conditions remain unchanged. On some model year 2016-2018 "
    "INFINITI Q50 and 2017-2018 Q60 vehicles there is a possibility that the turbocharger "
    "bearing may leak engine oil internally due to premature wear. The internal turbocharger "
    "oil leak may cause one or more of the following: Excessive smoke from the exhaust, Service "
    "Engine Soon (MIL) light and in severe cases, lack of engine power or damage to the internal "
    "components of the turbocharger. During the limited emission warranty extension period, "
    "owners are eligible for free replacement of the Turbocharger if it is determined to be "
    "required by an INFINITI trained technician. Owners of eligible vehicles will receive "
    "notification of this limited emission warranty extension during February 2025. ***** What "
    "Retailers Should Do ***** 1. Verify if vehicles are eligible for this Warranty Extension "
    "using the warranty extension page of Service Comm. Then, proceed with the instructions in "
    "item (2) below. 2. If a client contacts the retailer with a Turbocharger concern in an "
    "owned or leased vehicle, retailers should use the Electronic Service Manual (ESM) and "
    "appropriate Technical Service Bulletins (TSB) to diagnose the root cause of the customer "
    "concern and identify the correct repair to resolve the customer concerns. NOTE: Retailers "
    "will need to follow the warranty process and obtain pre-approval when the repair cost "
    "exceeds a Retailer\u2019s Claims Administration/Authorization Limits (DCAL). CONFIRM: With "
    "the vehicle at operating temperature excessive smoke from exhaust, the Service Engine Soon "
    "(MIL) light on (with DTC P0106) due to excessive oil in the intake system from a "
    "turbocharger, or other damage to the turbocharger due to unusual bearing P4A05/P4A06 | "
    "Original Document wear and oil leakage. Proceed to replace the affected turbocharger(s) "
    "and update the vehicle to the latest engine software."
)

# (nhtsa_id, raw_type, summary, kind, source)
CASES = [
    # Extensions found only through the wording, filed as plain bulletins.
    (11014069, BULLETIN, Q50, "extension", "text"),
    (
        10108586,
        BULLETIN,
        "Service bulletin - American Honda is extending the warranty coverage on the Piston "
        "Rings and Pistons for 2008-11 Accord L4 to 8 years from the original date of "
        "purchase or 125,000 miles, whichever comes first.",
        "extension",
        "text",
    ),
    (
        10107448,
        BULLETIN,
        '"SERVICE BULLETIN - AMERICAN HONDA IS EXTENDING THE WARRANTY ON THE FRONT SUSPENSION '
        'REAR LOWER ARM (COMPLIANCE) BUSHINGS TO 7 YEARS FROM THE ORIGINAL DATE OF PURCHASE"',
        "extension",
        "text",
    ),
    (
        10162052,
        BULLETIN,
        "WTY014_PSM: This document is the notification to the Parts and Service Managers "
        "advising them of the warranty extension on the Headlamp Assembly on 2011-2013 MY "
        "Optima and Optima Hybrid vehicles.",
        "extension",
        "text",
    ),
    (
        10222374,
        BULLETIN,
        "WARRANTY EXTENSION: DEALER PARTS AND SERVICE MANAGER MEMO - This document is the "
        "announcement to the dealer Parts and Service Managers that Kia America, Inc., is "
        "extending the Hybrid System Warranty coverage for the high-voltage battery safety "
        "plug fuse in 2013-2016 MY Optima Hybrid vehicles from 10 years / 100,000 miles.",
        "extension",
        "text",
    ),
    (
        10089802,
        BULLETIN,
        "AS PART OF OUR DEDICATION TO CUSTOMER SATISFACTION, SUBARU OF AMERICA, INC. IS "
        "INITIATING A PROGRAM TO EXTEND THE ORIGINAL NEW CAR LIMITED WARRANTY COVERAGE OF THE "
        "INSTRUMENT PANEL (IP) OR DASHBOARD",
        "extension",
        "text",
    ),
    (
        10242556,
        BULLETIN,
        "Customer Satisfaction Program. Opened more VINs for repair.",
        "extension",
        "text",
    ),
    (
        10248976,
        BULLETIN,
        "Customer Satisfaction Program. Certain vehicles may have been built and shipped with "
        "the incorrect A/C compressor installed. Dealers are to replace the A/C compressor.",
        "extension",
        "text",
    ),
    # Extensions NHTSA itself typed as warranty programs.
    (
        11028142,
        WARRANTY,
        "SSPD8 - Check Engine Light ON with DTC P0126:00 - WARRANTY EXTENSION For certain "
        "2018-2025MY CX-5, 2019-2023MY Mazda3 that are equipped with the suspected coolant "
        "control valve, the warranty coverage for specific repair is extended to: 15 years",
        "extension",
        "type",
    ),
    (
        11033702,
        WARRANTY,
        "Certain Palisade (LX2) vehicles may exhibit a clunking or thumping noise from the "
        "rear of the vehicle while driving over rough roads. Hyundai is extending the warranty",
        "extension",
        "type",
    ),
    (
        11009011,
        WARRANTY,
        "EVAP SYSTEM PURGE (VENT) VALVE EXT LTD WTY (ELW) 15 YEARS/150,000 MILES",
        "extension",
        "type",
    ),
    (
        11033404,
        WARRANTY,
        "Although the Mirai Electric Heater Assemblies are covered by Toyota\u2019s New "
        "Vehicle Limited Warranty for 3 years or 36,000 miles (whichever comes first), we at "
        "Toyota care about the customers\u2019 ownership experience. Under this program, "
        "Toyota is providing additional coverage",
        "extension",
        "type",
    ),
    (
        11029694,
        WARRANTY,
        "D-26-06 (XU1) High Voltage Battery Pack - Select 2021 - 2025 Jeep Wrangler (JL) and "
        "2022 - 2026 Jeep Grand Cherokee/ Grand Cherokee (WL)",
        "extension",
        "type",
    ),
    (
        11004260,
        WARRANTY,
        "WARRANTY EXTENSION CAMPAIGN: DEALER PARTS AND SERVICE MANAGER MEMO (WTY038) - This "
        "document is the announcement to the dealer Parts and Service Managers that Kia is "
        "extending the New Vehicle Limited Warranty coverage, to all owners",
        "extension",
        "type",
    ),
    # Paperwork that surrounds programs but is not itself a repair program.
    (11007076, WARRANTY, '"WARRANTY OPERATIONS NEWSLETTER VOLUME 10, ISSUE 8"', "admin", "type"),
    (11021047, WARRANTY, "Warranty Newsletter \u2013 Volume 11, Issue 7", "admin", "type"),
    (
        11000354,
        WARRANTY,
        "WARRANTY EXTENSION CAMPAIGN: REIMBURSEMENT FORM (WTY034) - This document is a "
        "Reimbursement Request form that was mailed with the customer letter advising them to "
        "submit the form if they had paid for repairs for this same matter prior to the "
        "warranty extension program launch.",
        "admin",
        "type",
    ),
    (
        11033314,
        WARRANTY,
        "Claim Submission for Hurricane Spark Plug Repair",
        "admin",
        "type",
    ),
    (
        11008972,
        WARRANTY,
        "Warranty Bulletin D-23-04 Rev. F 2018 - 2024 Jeep Wrangler (JL) and 2020 - 2024 Jeep "
        "Gladiator (JT) - Corrosion Warranty Claim Simplification",
        "admin",
        "type",
    ),
    (
        11037410,
        WARRANTY,
        "REMOVAL AND REPLACEMENT LABOR ALLOWANCE SCHEDULE This summary is provided as a "
        "general guide only and allowances may vary by individual part number.",
        "admin",
        "type",
    ),
    (
        11008736,
        WARRANTY,
        "SERVICE BULLETIN M1555 (REV E): BATTERY WARRANTY GUIDELINES. PURPOSE: Revision E.",
        "admin",
        "type",
    ),
    (
        11007993,
        WARRANTY,
        "WARRANTY BULLETIN D-24-15 announces the addition of the Rear Axle Assembly "
        "replacement for 2019 - 2024 RAM 3500 Cab Chassis to the Powertrain Service Center "
        "(PTSC) Pre-Authorization Program",
        "admin",
        "type",
    ),
    (11036779, WARRANTY, "***Recall Completion Prior to Sale of Vehicle***", "admin", "type"),
    (
        11041086,
        WARRANTY,
        "Emissions Recall 51C Rev 1 - Permanent Fault Code P0440 - Dealer Notification",
        "admin",
        "type",
    ),
    (
        10247457,
        BULLETIN,
        "Warranty Bulletin D-19-28 Goodwill Alternate Transportation Guidelines for Courtesy "
        "Transportation Program / Dealer Service Loaner Program and Rental Vehicles (Rev. I)",
        "admin",
        "text",
    ),
    (
        10226082,
        BULLETIN,
        "Tech Talk is a service newsletter that was sent out to dealers. It covers various "
        "topics and reviews the previous months publications.",
        "admin",
        "text",
    ),
    (
        10130744,
        BULLETIN,
        "This document contains the VW Elsa Newsletter that contains a general overview of "
        "wiring diagrams updates, the TAB meeting, technical bulletins, pending service "
        "solutions, tech tips, campaigns, update",
        "admin",
        "text",
    ),
    # Service campaigns, by NHTSA's own type.
    (
        11004886,
        CAMPAIGN,
        "Certain vehicles may require vehicle software updates. Dealers will update the "
        "Serial Data Gateway Module and the Radio software.",
        "campaign",
        "type",
    ),
    (
        11011193,
        CAMPAIGN,
        "Service Update. On certain vehicles, while Super Cruise is engaged, DTC B19F2 "
        "(steering wheel touch sensor fault) could occur. Dealers will replace the steering "
        "wheel.",
        "campaign",
        "type",
    ),
    (
        11025051,
        CAMPAIGN,
        "Customer Satisfaction Program. Additional 2026 model year Cadillac VISTIQ vehicles "
        "have been added to this bulletin",
        "campaign",
        "type",
    ),
    # Ordinary bulletins, which must stay ordinary.
    (
        11036146,
        BULLETIN,
        "This bulletin communicates an update to the required replacement interval for the "
        "fuel cell secondary air filter on units equipped with Ballard fuel cell systems.",
        "bulletin",
        "type",
    ),
    (
        11025731,
        BULLETIN,
        "Follow the next steps before replacing the PDC: 1. Check the tightness of electrical "
        "connections. 2. Perform inspections of pins, fuses and relays.",
        "bulletin",
        "type",
    ),
    (
        10189271,
        BULLETIN,
        "TECHNICAL SERVICE BULLETIN: CLOCKSPRING REPLACEMENT FOR AIRBAG WARNING LIGHT ON - DTC "
        "B1346/B1481 - This bulletin has been revised to include additional information.",
        "bulletin",
        "type",
    ),
    (
        10179224,
        BULLETIN,
        "Service Campaign information on Porsche Workshop campaign WLC7 - Replacing Lower "
        "Pressure Pipe.",
        "bulletin",
        "type",
    ),
    (
        10119080,
        BULLETIN,
        "Hyundai Motor America is conducting a Service Campaign to perform an underbody "
        "corrosion preventative service on certain 2010 ? 2012 MY Tucsons.",
        "bulletin",
        "type",
    ),
    (
        11006213,
        "Emissions",
        "VOLUNTARY EMISSIONS SERVICE CAMPAIGN: DEALER PRINCIPAL MEMO (SC305) - This document "
        "is the announcement to the dealer principals advising that Kia is conducting a "
        "Voluntary Emissions Service Campaign",
        "bulletin",
        "type",
    ),
    (
        11020169,
        "Over The Air",
        "Quality improvements include: -Improves connectivity by preventing a network shuffle "
        "after an Over the Air update",
        "bulletin",
        "type",
    ),
    (
        11038187,
        BULLETIN,
        "Complaint Customer complaints relating to automatic transmission 725.0 (NAG3 Classic "
        "/9G-TRONIC automatic transmission)",
        "bulletin",
        "type",
    ),
    # Found by running the classifier over the real files: passing words that once
    # misfiled ordinary bulletins or program paperwork.
    (
        10224781,
        BULLETIN,
        "Some 2021-2022 Mustang Mach-E vehicles may exhibit a concern where the vehicle is "
        "unable to be charged with the mobile charger. This may be due to a broken charge "
        "handle latch. To correct the condition, replace the mobile charger. For claiming, "
        "use causal part",
        "bulletin",
        "type",
    ),
    (
        11030600,
        BULLETIN,
        "Some customers may experience the check engine light on with DTC P0126:00 "
        "(Thermostat stuck open) stored. This is due to improper PCM logic control. To "
        "eliminate the concern, the PCM control software has been modified. REPAIR "
        "PROCEDURE 1. Verify the customer c",
        "bulletin",
        "type",
    ),
    (
        10146570,
        BULLETIN,
        "?VOLUNTARY EMISSIONS RECALL CAMPAIGN 16E-A05 - N26 ENGINE: REPLACE TURBOCHARGER OIL "
        "SUPPLY LINE What's New: ? Labor allowance adjusted for xDrive vehicles .",
        "bulletin",
        "type",
    ),
    (
        10135010,
        BULLETIN,
        "BMW ENHANCED DEALER SELF-AUTHORIZED (DSA): The Dealer Self-Authorized Goodwill "
        "Program (DSA) provides your center with a tool to build and maintain customer "
        "confidence with the BMW brand during difficult situations.",
        "admin",
        "text",
    ),
    (10082088, BULLETIN, "MERITOR EXTENDED COVERAGE CLAIM CHANGES", "admin", "text"),
    # Found by the PR review: "extended warranty" wording that is not a program.
    (
        10087305,
        BULLETIN,
        "VOLVO GOODWILL ASSISTANCE: REQUESTS FOR GOODWILL ASSISTANCE ... VIP EXTENDED "
        "WARRANTY DOES NOT APPLY ...",
        "bulletin",
        "type",
    ),
    (10230675, BULLETIN, "NEW EXTENDED WARRANTY OPTIONS \u2013TOWING", "bulletin", "type"),
    (
        11022496,
        BULLETIN,
        "Letter updated; any applicable active Extended Warranty verbiage was removed",
        "bulletin",
        "type",
    ),
    (
        10216757,
        BULLETIN,
        'MINI "Enhanced" dealer self authorized (DSA)K goodwill program',
        "admin",
        "text",
    ),
]


def test_the_table_is_big_enough_to_mean_something() -> None:
    assert len(CASES) >= 25
    assert {case[3] for case in CASES} == {"extension", "campaign", "bulletin", "admin"}


@pytest.mark.parametrize(
    ("nhtsa_id", "raw_type", "summary", "kind", "source"),
    CASES,
    ids=[str(case[0]) for case in CASES],
)
def test_classify_matches_the_hand_labels(
    nhtsa_id: int, raw_type: str, summary: str, kind: str, source: str
) -> None:
    assert classify(raw_type, summary) == Classification(kind, source)  # type: ignore[arg-type]


def test_type_matching_ignores_case_and_spacing() -> None:
    result = classify("  warranty program/extension ", "Hyundai is extending the warranty")

    assert result == Classification("extension", "type")
