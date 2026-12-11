"""Duplicate places of birth and death of a person (#198).

A person may have only one relation of type ``settings.BIRTH_REL`` ("geboren
in", 88) and one of ``settings.DEATH_REL`` ("gestorben in", 89); subtypes such
as "vielleicht geboren in" are not affected. Duplicates mostly come from
merging two persons. They are resolved automatically only if all of them point
to the same place. Birth and death are points in time, so only the written
start date of a relation counts; its end date is ignored.

1. If some are dated and others are not, only the dated ones are considered.
   If they all have the same date, one is kept (preferably one whose end
   date is empty or the same as its start date).
2. If they carry different dates, all of them have to be in the year of the
   person's date of birth (``start_date_written``) or death
   (``end_date_written``), the "life date".
3. If the life date is less precise than a day (e.g. only a year), a relation
   with an exact day within it wins; "-01-01" counts as a placeholder, not
   as a day.
4. Otherwise the relation whose date is exactly the life date is kept.
5. Everything else, and whenever the places differ, a human has to decide.

The kept relation absorbs collections, texts, notes, references, uris and
labels of the dropped ones (see ``absorb_relation``).
"""

import re

from django.conf import settings
from django.db.models import Count

from apis_core.helper_functions.DateParser import parse_date

RESOLVED = "resolved"
ASK_HUMAN = "ask_human"

# reasons
SAME = "gleiches Datum"
DATED = "datiert schlägt undatiert"
PRECISE = "genaueres Datum im Rahmen der Lebensdaten"
LIFESPAN = "Datum entspricht den Lebensdaten"
DIFFERENT_PLACES = "verschiedene Orte"
NO_LIFESPAN = "unterschiedlich datiert, Person hat kein Datum"
OTHER_YEAR = "unterschiedlich datiert, nicht alle im Jahr der Lebensdaten"
SEVERAL_PRECISE = "unterschiedlich datiert, mehrere genauere Daten"
NO_MATCH = "unterschiedlich datiert, keines entspricht den Lebensdaten"

ISO_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
ISO_IN_BRACKETS = re.compile(r"<([^>]*)>")
YEAR = re.compile(r"\d{3,4}")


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


def start(relation):
    return _date(relation.start_date_written)


def is_dated(relation):
    return any(date_key(relation))


def _iso(value):
    """The ISO part of a written date: '1943?<1943-01-01>' -> '1943-01-01'."""
    value = _date(value)
    match = ISO_IN_BRACKETS.search(value)
    return (match.group(1) if match else value).strip()


def exact_day(value):
    """The ISO day of a written date; None if it is less precise or a
    '-01-01' placeholder."""
    iso = _iso(value)
    if ISO_DAY.fullmatch(iso) and not iso.endswith("-01-01"):
        return iso
    return None


def year(value):
    """The year of a written date, also of old formats like 'um 1430'."""
    parsed = parse_date(_date(value))[0]  # None if it can not be parsed
    if parsed:
        return parsed.year
    match = YEAR.search(_date(value))
    return int(match.group()) if match else None


def best(relations):
    """The oldest relation, preferring a clean one (no end date or the same
    as the start date)."""
    return min(
        relations,
        key=lambda r: (_date(r.end_date_written) not in ("", start(r)), r.pk),
    )


def choose_relation(relations, life_date):
    """Returns ``(kept, reason)``; ``kept`` is None if a human has to decide."""
    if len({r.related_place_id for r in relations}) > 1:
        return None, DIFFERENT_PLACES
    candidates = [r for r in relations if is_dated(r)] or list(relations)
    if len({start(r) for r in candidates}) == 1:
        reason = DATED if len(candidates) < len(relations) else SAME
        return best(candidates), reason
    life_date = _date(life_date)
    if not life_date:
        return None, NO_LIFESPAN
    life_year = year(life_date)
    if life_year is None or any(year(start(r)) != life_year for r in candidates):
        return None, OTHER_YEAR
    if exact_day(life_date) is None:
        prefix = _iso(life_date).removesuffix("-01-01")
        precise = [
            r
            for r in candidates
            if exact_day(start(r)) and exact_day(start(r)).startswith(prefix)
        ]
        if len({exact_day(start(r)) for r in precise}) > 1:
            return None, SEVERAL_PRECISE
        if precise:
            return best(precise), PRECISE
    matching = [r for r in candidates if start(r) == life_date]
    if not matching:
        return None, NO_MATCH
    return best(matching), LIFESPAN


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
