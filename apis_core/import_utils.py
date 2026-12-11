from django.core.exceptions import ObjectDoesNotExist

from apis_core.apis_entities.models import Event, Institution, Person, Place, Work
from apis_core.apis_metainfo.models import Uri
from apis_core.apis_relations.models import (
    EventWork,
    InstitutionEvent,
    PersonEvent,
    PlaceEvent,
)
from apis_core.apis_vocabularies.models import (
    EventWorkRelation,
    InstitutionEventRelation,
    PersonEventRelation,
    PlaceEventRelation,
)
from apis_core.utils import get_object_from_pk_or_uri


def _add_event_relations(
    event,
    relation_string,
    entity_model,
    relation_model,
    relation_type_model,
    target_field,
):
    event = Event.objects.get(id=event.id)
    for x in relation_string.split("|"):
        x = x.replace("}", "")
        relation_type_id = x.split(":")[0][1:]
        relation_type = relation_type_model.objects.get(id=relation_type_id)
        target_id = x.split(":", 1)[1].split("{")[0]
        if target_id.startswith("http"):
            try:
                entity = Uri.objects.get(uri=target_id).entity
            except ObjectDoesNotExist:
                print(f"{target_id} does not exist")
                continue
            target_id = entity.id
        try:
            target_entity = entity_model.objects.get(id=target_id)
        except ObjectDoesNotExist:
            target_entity = get_object_from_pk_or_uri(target_id)
        if "{" in x:
            start_date_written = x.split("{")[-1]
        else:
            start_date_written = ""
        relation_model.objects.get_or_create(
            **{target_field: target_entity},
            related_event=event,
            relation_type=relation_type,
            start_date_written=start_date_written,
            end_date_written=start_date_written,
        )


def add_event_person_relations(event: Event, relation_string: str):
    """Create person-event relations from a pipe-separated string.

    Each item has the format ``r<relation_type_id>:<person_id_or_uri>{<date>}``.
    The person can be identified by a database ID or a URI. The date in braces
    is optional and is used as both the start and end date of the relation.
    For example:
    ``r1256:https://ibsenstage.hf.uio.no/pages/contributor/446793{1928-03-19}|``
    ``r1256:11224{1928-03-19}``.
    """
    _add_event_relations(
        event,
        relation_string,
        Person,
        PersonEvent,
        PersonEventRelation,
        "related_person",
    )


def add_event_work_relations(event: Event, relation_string: str):
    """Create event-work relations using the format of add_event_person_relations."""
    _add_event_relations(
        event, relation_string, Work, EventWork, EventWorkRelation, "related_work"
    )


def add_event_place_relations(event: Event, relation_string: str):
    """Create place-event relations using the format of add_event_person_relations."""
    _add_event_relations(
        event, relation_string, Place, PlaceEvent, PlaceEventRelation, "related_place"
    )


def add_event_institution_relations(event: Event, relation_string: str):
    """Create institution-event relations using the format of add_event_person_relations."""
    _add_event_relations(
        event,
        relation_string,
        Institution,
        InstitutionEvent,
        InstitutionEventRelation,
        "related_institution",
    )
