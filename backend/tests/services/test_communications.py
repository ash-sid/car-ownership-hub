"""Finding the manufacturer communications that apply to one vehicle."""

from datetime import UTC, date, datetime

from sqlalchemy.orm import Session

from carhub.models import Communication, CommunicationVehicle
from carhub.services import communications
from carhub.services.vehicles import VehicleKey

Q50 = VehicleKey("INFINITI", "Q50")


def _add(
    session: Session,
    nhtsa_id: int,
    *,
    kind: str = "extension",
    source: str = "type",
    document_id: str | None = None,
    campaign_id: str | None = None,
    communicated_on: date | None = date(2025, 2, 4),
    components: str | None = "ENGINE",
    retired: bool = False,
    model_key: str = "Q50",
    years: tuple[int, int] = (2016, 2018),
    summary: str = "A warranty extension for the turbocharger.",
) -> None:
    comm = Communication(
        nhtsa_id=nhtsa_id,
        document_id=document_id if document_id is not None else f"DOC-{nhtsa_id}",
        campaign_id=campaign_id,
        communicated_on=communicated_on,
        added_on=date(2025, 2, 10),
        raw_type="Service Bulletin/Repair Instructions",
        kind=kind,
        kind_source=source,
        components=components,
        summary=summary,
        retired_at=datetime.now(UTC) if retired else None,
    )
    session.add(comm)
    session.flush()
    session.add(
        CommunicationVehicle(
            communication_id=comm.id,
            make="INFINITI",
            model=model_key,
            raw_make_key="INFINITI",
            raw_model_key=model_key,
            make_key="INFINITI",
            model_key=model_key,
            year_from=years[0],
            year_to=years[1],
        )
    )
    session.commit()


def test_free_repairs_include_extension_and_campaign_for_the_year_only(session: Session) -> None:
    _add(session, 1, kind="extension")
    _add(session, 2, kind="campaign")

    inside = communications.programs_for(session, Q50, 2017)
    outside = communications.programs_for(session, Q50, 2019)

    assert {p.nhtsa_id for p in inside.free_repairs} == {1, 2}
    assert outside.free_repairs == []
    assert communications.programs_for(session, Q50, 2016).free_repairs != []
    assert communications.programs_for(session, Q50, 2018).free_repairs != []


def test_text_derived_extension_is_flagged_kind_source_text(session: Session) -> None:
    _add(session, 1, source="text")

    [program] = communications.programs_for(session, Q50, 2017).free_repairs

    assert (program.kind, program.kind_source) == ("extension", "text")


def test_admin_and_plain_bulletins_are_not_free_repairs(session: Session) -> None:
    _add(session, 1, kind="admin")
    _add(session, 2, kind="bulletin")

    view = communications.programs_for(session, Q50, 2017)

    assert view.free_repairs == []
    assert view.other_total == 1  # paperwork is not counted either


def test_one_program_under_two_nhtsa_ids_is_listed_once(session: Session) -> None:
    _add(session, 1, document_id="P4A05", communicated_on=date(2025, 1, 1))
    _add(session, 2, document_id="P4A05", communicated_on=date(2025, 3, 1))
    _add(session, 3, campaign_id="C9", document_id="X", communicated_on=date(2024, 1, 1))
    _add(session, 4, campaign_id="C9", document_id="Y", communicated_on=date(2024, 2, 1))

    view = communications.programs_for(session, Q50, 2017)

    assert [p.nhtsa_id for p in view.free_repairs] == [2, 4]  # newest of each, newest first


def test_retired_communications_are_ignored(session: Session) -> None:
    _add(session, 1, retired=True)
    _add(session, 2, kind="bulletin", retired=True)

    view = communications.programs_for(session, Q50, 2017)

    assert view.free_repairs == []
    assert view.other_total == 0


def test_other_communications_count_and_group_by_component(session: Session) -> None:
    for i, component in enumerate(
        ["ENGINE: GASOLINE", "ENGINE", "ENGINE: DIESEL", "STEERING", None, "AIR BAGS"] * 2
    ):
        _add(session, 100 + i, kind="bulletin", components=component)

    view = communications.programs_for(session, Q50, 2017)

    assert view.other_total == 12
    assert [(c.component, c.count) for c in view.other_by_component] == [
        ("Engine", 6),
        ("Air Bags", 2),
        ("Other", 2),
        ("Steering", 2),
    ]


def test_at_most_five_component_groups(session: Session) -> None:
    for i, name in enumerate("ABCDEFG"):
        _add(session, 200 + i, kind="bulletin", components=f"PART {name}")

    assert len(communications.programs_for(session, Q50, 2017).other_by_component) == 5


def test_hybrid_model_is_not_merged_into_the_base_model(session: Session) -> None:
    _add(session, 1, model_key="Q50HYBRID")

    assert communications.programs_for(session, Q50, 2017).free_repairs == []
    hybrid = VehicleKey("INFINITI", "Q50HYBRID")
    assert len(communications.programs_for(session, hybrid, 2017).free_repairs) == 1


def test_a_bulletin_covering_two_ranges_is_counted_once(session: Session) -> None:
    _add(session, 1, kind="bulletin", years=(2016, 2018))
    comm = session.query(Communication).one()
    session.add(
        CommunicationVehicle(
            communication_id=comm.id,
            make="INFINITI",
            model="Q50",
            raw_make_key="INFINITI",
            raw_model_key="Q50",
            make_key="INFINITI",
            model_key="Q50",
            year_from=2017,
            year_to=2019,
        )
    )
    session.commit()

    assert communications.programs_for(session, Q50, 2017).other_total == 1


def test_excerpt_is_short_and_free_of_banners(session: Session) -> None:
    _add(session, 1, summary="***** Retailer Announcement ***** " + "Turbo oil leak. " * 100)

    [program] = communications.programs_for(session, Q50, 2017).free_repairs

    assert "*****" not in program.excerpt
    assert len(program.excerpt) <= 401


def test_record_url_uses_the_year_communicated_when_known() -> None:
    # NHTSA ID 10178895 was added in 2020 but its PDF sits in the 2019 folder.
    assert (
        communications.record_url(10178895, date(2019, 11, 6), date(2020, 8, 27))
        == "https://static.nhtsa.gov/odi/tsbs/2019/MC-10178895-0001.pdf"
    )
    assert (
        communications.record_url(11014069, None, date(2025, 2, 10))
        == "https://static.nhtsa.gov/odi/tsbs/2025/MC-11014069-0001.pdf"
    )


def test_search_url_escapes_the_document_number() -> None:
    assert communications.search_url("P4A05, P4A06") == (
        "https://www.nhtsa.gov/search?q=P4A05%2C%20P4A06"
    )


def test_generic_document_labels_do_not_merge_different_programs(session: Session) -> None:
    # Real case: Honda Civic 2008 has several extensions all filed as "Service Bulletin".
    for nhtsa_id in (1, 2, 3):
        _add(session, nhtsa_id, document_id="Service Bulletin")
    _add(session, 4, document_id="Customer Letter")

    view = communications.programs_for(session, Q50, 2017)

    assert {p.nhtsa_id for p in view.free_repairs} == {1, 2, 3, 4}


def test_a_specific_document_number_still_merges_filings_case_insensitively(
    session: Session,
) -> None:
    _add(session, 1, document_id="p4a05", communicated_on=date(2025, 1, 1))
    _add(session, 2, document_id="P4A05", communicated_on=date(2025, 2, 1))

    assert [p.nhtsa_id for p in communications.programs_for(session, Q50, 2017).free_repairs] == [2]


def test_a_bulletin_filed_under_two_systems_is_counted_under_both(session: Session) -> None:
    _add(session, 1, kind="bulletin", components="POWER TRAIN | FUEL SYSTEM, OTHER:STORAGE")

    view = communications.programs_for(session, Q50, 2017)

    assert view.other_total == 1
    assert {(c.component, c.count) for c in view.other_by_component} == {
        ("Power Train", 1),
        ("Fuel System, Other", 1),
    }
