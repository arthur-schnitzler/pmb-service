"""Duplicate places of birth and death of a person (#198).

A person may have only one relation of type ``settings.BIRTH_REL`` ("geboren
in", 88) and one of ``settings.DEATH_REL`` ("gestorben in", 89); subtypes such
as "vielleicht geboren in" are not affected. Duplicates mostly come from
merging two persons. They are resolved automatically only if all of them point
to the same place:

1. If some are dated and others are not, the dated one is kept.
2. If they carry different dates, the one whose date is exactly the person's
   date of birth (``start_date_written``) or death (``end_date_written``) is
   kept.
3. Otherwise, and whenever the places differ, a human has to decide.

The kept relation absorbs collections, texts, notes, references, uris and
labels of the dropped ones (see ``absorb_relation``).
"""

from django.conf import settings
from django.db.models import Count

RESOLVED = "resolved"
ASK_HUMAN = "ask_human"

# reasons
SAME = "identische Duplikate"
DATED = "datiert schlägt undatiert"
LIFESPAN = "Datum entspricht den Lebensdaten"
DIFFERENT_PLACES = "verschiedene Orte"
NO_LIFESPAN = "unterschiedlich datiert, Person hat kein Datum"
NO_MATCH = "unterschiedlich datiert, keines entspricht den Lebensdaten"


def birth_death_kinds():
    """(label, relation type ids, field of the person holding the date)"""
    return [
        ("geboren", list(getattr(settings, "BIRTH_REL", [])), "start_date_written"),
        ("gestorben", list(getattr(settings, "DEATH_REL", [])), "end_date_written"),
    ]


def _date(value):
    return (value or "").strip()


def date_key(relation):
    return (_date(relation.start_date_written), _date(relation.end_date_written))


def is_dated(relation):
    return any(date_key(relation))


def choose_relation(relations, life_date):
    """Returns ``(kept, reason)``; ``kept`` is None if a human has to decide."""
    if len({r.related_place_id for r in relations}) > 1:
        return None, DIFFERENT_PLACES
    candidates = [r for r in relations if is_dated(r)] or list(relations)
    reason = DATED if len(candidates) < len(relations) else SAME
    if len({date_key(r) for r in candidates}) > 1:
        life_date = _date(life_date)
        if not life_date:
            return None, NO_LIFESPAN
        candidates = [
            r for r in candidates if _date(r.start_date_written) == life_date
        ]
        if len({date_key(r) for r in candidates}) != 1:
            return None, NO_MATCH
        reason = LIFESPAN
    return min(candidates, key=lambda r: r.pk), reason


def describe(relation):
    start, end = date_key(relation)
    date = start if not end else f"{start}–{end}"
    return f"{relation.pk}: {relation.related_place} ({date or 'undatiert'})"


def resolve_person(person, apply=True, log=None):
    """Resolves duplicate places of birth and death of ``person``.

    Returns one dict per kind (birth, death) that has duplicates. If ``apply``
    is False nothing is changed. A merge ``log`` (see ``Person.merge_with``)
    records the deleted relations so the merge can be undone.
    """
    from apis_core.apis_metainfo.models import absorb_and_log
    from apis_core.apis_relations.models import PersonPlace

    rows = []
    for kind, type_ids, life_field in birth_death_kinds():
        if not type_ids:
            continue
        relations = list(
            PersonPlace.objects.filter(
                related_person=person, relation_type_id__in=type_ids
            )
            .select_related("related_place")
            .order_by("pk")
        )
        if len(relations) < 2:
            continue
        life_date = getattr(person, life_field)
        kept, reason = choose_relation(relations, life_date)
        dropped = [r for r in relations if kept is not None and r.pk != kept.pk]
        rows.append(
            {
                "action": RESOLVED if kept else ASK_HUMAN,
                "person_id": person.pk,
                "person": f"{person}",
                "kind": kind,
                "life_date": _date(life_date),
                "reason": reason,
                "kept": describe(kept) if kept else "",
                "dropped": " | ".join(describe(r) for r in dropped),
                "relations": " | ".join(describe(r) for r in relations),
            }
        )
        if apply:
            for relation in dropped:
                absorb_and_log(kept, relation, log)
    return rows


def duplicate_person_ids():
    """Ids of persons with more than one place of birth or of death."""
    from apis_core.apis_relations.models import PersonPlace

    ids = set()
    for _, type_ids, _ in birth_death_kinds():
        if not type_ids:
            continue
        ids.update(
            PersonPlace.objects.filter(
                relation_type_id__in=type_ids, related_person__isnull=False
            )
            .values("related_person_id")
            .annotate(n=Count("id"))
            .filter(n__gt=1)
            .values_list("related_person_id", flat=True)
        )
    return ids
