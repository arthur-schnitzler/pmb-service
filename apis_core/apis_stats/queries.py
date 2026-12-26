"""Queries of the stats endpoints: aggregations, lookups and lists.

Everything is filtered and aggregated in SQL on the live relation tables, whose
foreign keys are indexed. Labels are looked up afterwards and only for the
returned rows.
"""

import re
from collections import defaultdict

from django.conf import settings
from django.db import connection
from django.db.models import (
    Case,
    CharField,
    Count,
    F,
    IntegerField,
    Q,
    Value,
    When,
    Window,
)
from django.db.models.functions import Concat, Extract, NullIf, RowNumber
from rest_framework.exceptions import NotFound, ValidationError

from apis_core.apis_entities.models import Event, Institution, Person, Place, Work
from apis_core.apis_labels.models import Label
from apis_core.apis_relations.models import AbstractRelation, PlacePlace
from apis_core.apis_vocabularies.models import ProfessionType

ENTITIES = {
    "person": Person,
    "place": Place,
    "institution": Institution,
    "event": Event,
    "work": Work,
}
RELATIONS = {x.__name__.lower(): x for x in AbstractRelation.get_all_relation_classes()}
UNKNOWN = "unknown"
DATE_FIELDS = ("start_date", "start_date_written", "end_date", "end_date_written")
DATE_PARTS = {"year": 1, "decade": 10, "century": 1}
# labels which are no names of the entity
NO_NAME_LABELS = ["Werk_Bibliografische-Angabe", "Werk_Link"]
# related entities per listed entity
MAX_INCLUDED = 10


def kind_model(entity_type):
    """The vocabulary of ``kind``; None for persons, they have no kind."""
    if entity_type == "person":
        return None
    return ENTITIES[entity_type]._meta.get_field("kind").related_model


def relation_type_model(relation_class):
    return relation_class._meta.get_field("relation_type").related_model


VOCABULARIES = {
    **{name: relation_type_model(x) for name, x in RELATIONS.items()},
    **{name: kind_model(name) for name in ENTITIES if name != "person"},
    "profession": ProfessionType,
}


def sides(relation_class):
    """((field, entity type) of the source, (field, entity type) of the target)"""
    return (
        (
            relation_class.get_related_entity_field_namea(),
            relation_class.get_related_entity_classa().__name__.lower(),
        ),
        (
            relation_class.get_related_entity_field_nameb(),
            relation_class.get_related_entity_classb().__name__.lower(),
        ),
    )


def relation_between(*entity_types):
    """The relation class of two entity types, in whichever order."""
    return next(
        x
        for x in RELATIONS.values()
        if sorted(name for _, name in sides(x)) == sorted(entity_types)
    )


def find_types(model, value, include_subtypes):
    """The types with the id or exact name ``value``, by default with all their
    subtypes, as ``{id: name}``; empty if there is no such type."""
    fields = ["pk", "name", "parent_class_id"]
    is_relation_type = hasattr(model, "canonical_inverse")
    if is_relation_type:
        fields.append("canonical_inverse_id")
    rows = {row[0]: row for row in model.objects.order_by().values_list(*fields)}
    if value.isdecimal():
        found = [int(value)] if int(value) in rows else []
    else:
        found = [pk for pk, r in rows.items() if r[1].casefold() == value.casefold()]
    if is_relation_type:
        for pk in found:
            if rows[pk][3]:
                canonical = rows.get(rows[pk][3])
                raise ValidationError(
                    {
                        "relation_type": (
                            f"'{rows[pk][1]}' ({pk}) is deprecated, no relations are "
                            f"stored with it. Use its inverse '{canonical[1]}' "
                            f"({canonical[0]}) with source and target swapped."
                        )
                    }
                )
    children = defaultdict(list)
    if include_subtypes:
        for pk, row in rows.items():
            children[row[2]].append(pk)
    result = {}
    while found:
        pk = found.pop()
        if pk not in result:
            result[pk] = rows[pk][1]
            found.extend(children[pk])
    return result


def get_types(param, model, params):
    types = find_types(model, params[param], params["include_subtypes"])
    if not types:
        raise ValidationError(
            {
                param: (
                    f"'{params[param]}' is not an id or name in this vocabulary, "
                    "see the vocabulary endpoint."
                )
            }
        )
    return types


def types_as_list(types):
    return [{"id": pk, "name": types[pk]} for pk in sorted(types)]


def date_range(field, year_from, year_to):
    q = Q()
    if year_from:
        q &= Q(**{f"{field}__gte": f"{year_from:04d}-01-01"})
    if year_to:
        q &= Q(**{f"{field}__lte": f"{year_to:04d}-12-31"})
    return q


def entity_url(pk):
    return f"{settings.APIS_BASE_URI.rstrip('/')}/entity/{pk}/"


def describe_entity(entity_type, obj):
    kind = getattr(obj, "kind", None)
    return {
        "id": obj.pk,
        "type": entity_type,
        "label": str(obj),
        "url": entity_url(obj.pk),
        "kind": kind.name if kind else None,
        **describe_dates(obj),
    }


def describe_dates(obj):
    return {field: getattr(obj, field) for field in DATE_FIELDS}


def with_kind(entity_type):
    qs = ENTITIES[entity_type].objects.order_by()
    return qs if entity_type == "person" else qs.select_related("kind")


def describe_entities(keys):
    """{(entity type, id): description}, one query per entity type"""
    pks = defaultdict(set)
    for entity_type, pk in keys:
        pks[entity_type].add(pk)
    return {
        (entity_type, pk): describe_entity(entity_type, obj)
        for entity_type in pks
        for pk, obj in with_kind(entity_type).in_bulk(pks[entity_type]).items()
    }


def get_entity(pk):
    """(entity type, entity); (None, None) if there is no such entity"""
    for name in ENTITIES:
        obj = with_kind(name).filter(pk=pk).first()
        if obj:
            return name, obj
    return None, None


def subplaces(pk):
    """ids of the place and of everything that (transitively) belongs to it"""
    table = connection.ops.quote_name(PlacePlace._meta.db_table)
    # UNION (not UNION ALL) ends the recursion if places belong to each other
    sql = f"""
        WITH RECURSIVE sub(id) AS (
            SELECT %s::bigint
            UNION
            SELECT p.related_placea_id FROM {table} p
            JOIN sub ON p.related_placeb_id = sub.id
            WHERE p.relation_type_id = ANY(%s)
        )
        SELECT id FROM sub
    """
    with connection.cursor() as cursor:
        cursor.execute(sql, [pk, list(settings.PL_A_PART_OF)])
        return [row[0] for row in cursor.fetchall()]


def type_details(model, pks):
    """{id: (name, parent id, parent name)}"""
    return {
        row[0]: row[1:]
        for row in model.objects.filter(pk__in=pks)
        .order_by()
        .values_list("pk", "name", "parent_class_id", "parent_class__name")
    }


def group_row(value, details):
    name, parent_id, parent_name = details.get(value, (UNKNOWN, None, None))
    parent = {"id": parent_id, "name": parent_name} if parent_id else None
    return {"value": value, "label": name, "parent": parent}


# --- counts ----------------------------------------------------------------


def _related_filter(entity_type, params, applied):
    """Restricts entities to those related to the entity ``related_to``."""
    related_type, related = get_entity(params["related_to"])
    if related is None:
        raise ValidationError({"related_to": "There is no entity with this id."})
    relation_class = relation_between(entity_type, related_type)
    applied["related_to"] = describe_entity(related_type, related)
    applied["relation"] = relation_class.__name__.lower()
    pks = [related.pk]
    if params["include_subplaces"]:
        if related_type != "place":
            raise ValidationError(
                {"include_subplaces": "Only possible if related_to is a place."}
            )
        pks = subplaces(related.pk)
        applied["places"] = len(pks)

    relations = relation_class.objects.order_by()
    if "relation_type" in params:
        types = get_types("relation_type", relation_type_model(relation_class), params)
        applied["relation_type"] = types_as_list(types)
        relations = relations.filter(relation_type__in=list(types))

    (source, source_type), (target, target_type) = sides(relation_class)
    same_type = source_type == target_type
    role = params.get("related_to_role")
    if role and not same_type:
        raise ValidationError(
            {"related_to_role": "Only possible for relations within one entity type."}
        )
    q = Q()
    if related_type == source_type and role != "target":
        q |= Q(pk__in=relations.filter(**{f"{source}__in": pks}).values(target))
    if related_type == target_type and role != "source":
        q |= Q(pk__in=relations.filter(**{f"{target}__in": pks}).values(source))
    return q


def _filter_entities(entity_type, params, applied):
    """All filters except those by date, see :func:`_date_filters`."""
    qs = with_kind(entity_type)

    for param in ("gender", "profession"):
        if param in params and entity_type != "person":
            raise ValidationError({param: "Only possible for persons."})
    if "gender" in params:
        applied["gender"] = params["gender"]
        if params["gender"] == UNKNOWN:
            qs = qs.filter(Q(gender__isnull=True) | Q(gender=""))
        else:
            qs = qs.filter(gender=params["gender"])
    if "profession" in params:
        types = get_types("profession", ProfessionType, params)
        applied["profession"] = types_as_list(types)
        through = Person.profession.through.objects.filter(
            professiontype_id__in=list(types)
        )
        qs = qs.filter(pk__in=through.values("person_id"))
    if "kind" in params:
        if entity_type == "person":
            raise ValidationError({"kind": "Persons have no kind, use profession."})
        types = get_types("kind", kind_model(entity_type), params)
        applied["kind"] = types_as_list(types)
        qs = qs.filter(kind__in=list(types))
    if "related_to" in params:
        qs = qs.filter(_related_filter(entity_type, params, applied))
    else:
        for param in ("relation_type", "related_to_role", "include_subplaces"):
            if params.get(param):
                raise ValidationError(
                    {param: "Only possible together with related_to."}
                )
    return qs


def _date_filters(params, applied):
    """(entities within the years, entities without a date that is needed)"""
    in_range, undated = Q(), Q()
    for prefix in ("start", "end"):
        year_from = params.get(f"{prefix}_year_from")
        year_to = params.get(f"{prefix}_year_to")
        if year_from or year_to:
            in_range &= date_range(f"{prefix}_date", year_from, year_to)
            undated |= Q(**{f"{prefix}_date__isnull": True})
    applied.update({x: params[x] for x in params if "_year_" in x})
    return in_range, undated


def counts(entity_type, params):
    applied = {}
    qs = _filter_entities(entity_type, params, applied)
    in_range, undated = _date_filters(params, applied)

    group_by = params.get("group_by")
    prefix, _, part = (group_by or "").partition("_")
    if part in DATE_PARTS:
        undated |= Q(**{f"{prefix}_date__isnull": True})

    numbers = _totals(qs, in_range, undated)
    result = {
        "entity_type": entity_type,
        "filters": applied,
        **numbers,
        "group_by": group_by,
        "truncated": False,
        "results": [],
    }
    if group_by:
        rows = _count_groups(entity_type, qs.filter(in_range), params)
        result["truncated"] = len(rows) > params["limit"]
        result["results"] = rows[: params["limit"]]
    return result


def _totals(qs, in_range, undated):
    """``undated`` is None if no date is needed."""
    aggregates = {"total": Count("pk", filter=in_range) if in_range else Count("pk")}
    if undated:
        aggregates["undated"] = Count("pk", filter=undated)
    return {"undated": None, **qs.aggregate(**aggregates)}


def _count_groups(entity_type, qs, params):
    group_by = params["group_by"]
    if (group_by in ("gender", "profession")) != (entity_type == "person") and (
        group_by in ("gender", "profession", "kind")
    ):
        raise ValidationError(
            {"group_by": f"'{group_by}' is not possible for '{entity_type}'."}
        )
    limit = params["limit"] + 1
    prefix, _, part = group_by.partition("_")
    if part in DATE_PARTS:
        field = f"{prefix}_date"
        rows = (
            qs.filter(**{f"{field}__isnull": False})
            .annotate(group=Extract(field, part, output_field=IntegerField()))
            .values("group")
            .annotate(count=Count("pk"))
            .order_by("group")
            .values_list("group", "count")[:limit]
        )
        return [
            {
                "value": int(value) * DATE_PARTS[part],
                "label": _date_label(part, int(value)),
                "parent": None,
                "count": count,
            }
            for value, count in rows
        ]

    if group_by == "gender":
        group = NullIf("gender", Value(""))
    else:
        group = F(group_by)
    rows = list(
        qs.annotate(group=group)
        .values("group")
        .annotate(count=Count("pk"))
        .order_by("-count", "group")
        .values_list("group", "count")[:limit]
    )
    if group_by == "gender":
        return [
            {"value": x, "label": x or UNKNOWN, "parent": None, "count": count}
            for x, count in rows
        ]
    model = ProfessionType if group_by == "profession" else kind_model(entity_type)
    details = type_details(model, [x for x, _ in rows])
    return [{**group_row(x, details), "count": count} for x, count in rows]


def _date_label(part, value):
    if part == "decade":
        return f"{value * 10}-{value * 10 + 9}"
    if part == "century":
        return f"{value * 100 - 99}-{value * 100}"
    return str(value)


# --- rankings --------------------------------------------------------------


def rankings(relation, params):
    relation_class = RELATIONS[relation]
    ranked, partner = sides(relation_class)
    if params["rank"] == "target":
        ranked, partner = partner, ranked
    ranked_field, ranked_type = ranked
    partner_field, partner_type = partner
    applied = {}
    qs = relation_class.objects.order_by()
    if "relation_type" in params:
        types = get_types("relation_type", relation_type_model(relation_class), params)
        applied["relation_type"] = types_as_list(types)
        qs = qs.filter(relation_type__in=list(types))
    if "partner_kind" in params:
        if partner_type == "person":
            raise ValidationError({"partner_kind": "Persons have no kind."})
        types = get_types("partner_kind", kind_model(partner_type), params)
        applied["partner_kind"] = types_as_list(types)
        qs = qs.filter(**{f"{partner_field}__kind__in": list(types)})
    qs = _filter_relation_years(qs, params, applied)

    limit = params["limit"]
    rows = list(
        qs.values(ranked_field)
        .annotate(partners=Count(partner_field, distinct=True), relations=Count("pk"))
        .order_by("-partners", "-relations", ranked_field)
        .values_list(ranked_field, "partners", "relations")[: limit + 1]
    )
    entities = describe_entities((ranked_type, row[0]) for row in rows[:limit])
    return {
        "relation": relation,
        "ranked_type": ranked_type,
        "partner_type": partner_type,
        "filters": applied,
        "total": qs.aggregate(total=Count(ranked_field, distinct=True))["total"],
        "truncated": len(rows) > limit,
        "results": [
            {
                "entity": entities[ranked_type, pk],
                "partners": partners,
                "relations": relations,
            }
            for pk, partners, relations in rows[:limit]
        ],
    }


def _filter_relation_years(qs, params, applied):
    for param in ("year_from", "year_to"):
        if param in params:
            applied[param] = params[param]
    in_range = date_range("start_date", params.get("year_from"), params.get("year_to"))
    return qs.filter(in_range)


# --- relations of one entity -------------------------------------------------


def entity_relations(pk, params):
    entity_type, entity = get_entity(pk)
    if entity is None:
        raise NotFound(f"There is no entity with the id {pk}.")
    applied = {}
    querysets = _querysets_of_entity(entity_type, pk, params, applied)
    undated = _count_undated(querysets, params)

    group_by, limit = params["group_by"], params["limit"]
    total, entities, results = 0, 0, []
    for relation_class, related_type, unfiltered in querysets:
        qs = _filter_relation_years(unfiltered, params, applied)
        numbers = qs.aggregate(
            relations=Count("pk"), entities=Count("other", distinct=True)
        )
        if not numbers["relations"]:
            continue
        total += numbers["relations"]
        entities += numbers["entities"]
        if group_by == "related_type":
            results.append(
                {
                    "related_type": related_type,
                    "value": None,
                    "label": related_type,
                    "parent": None,
                    **numbers,
                }
            )
        else:
            results += _group_relations(
                relation_class, related_type, qs, group_by, limit + 1
            )
    results.sort(key=lambda x: (-x["relations"], x["related_type"], x["label"]))
    return {
        "entity": describe_entity(entity_type, entity),
        "filters": applied,
        "total": total,
        "entities": entities,
        "undated": undated,
        "group_by": group_by,
        "truncated": len(results) > limit,
        "results": results[:limit],
    }


def _count_undated(querysets, params):
    """Relations that are left out by a filter by year because of no date."""
    if "year_from" not in params and "year_to" not in params:
        return None
    return sum(qs.filter(start_date__isnull=True).count() for _, _, qs in querysets)


def list_entity_relations(pk, params):
    entity_type, entity = get_entity(pk)
    if entity is None:
        raise NotFound(f"There is no entity with the id {pk}.")
    applied = {}
    querysets = _querysets_of_entity(entity_type, pk, params, applied)
    undated = _count_undated(querysets, params)
    fields = ["relation", "related_type", "relation_pk", "relation_type_id"]
    fields += ["reverse", "other", *DATE_FIELDS]
    selected = [
        _filter_relation_years(qs, params, applied)
        .annotate(
            relation=Value(relation_class.__name__.lower(), output_field=CharField()),
            related_type=Value(related_type, output_field=CharField()),
            relation_pk=F("pk"),
        )
        .values(*fields)
        for relation_class, related_type, qs in querysets
    ]
    total, rows = _union_page(selected, ["start_date", "relation_pk"], params)

    entities = describe_entities((x["related_type"], x["other"]) for x in rows)
    included = _included(entities, params)
    type_names = {}
    for relation in {x["relation"] for x in rows}:
        pks = {x["relation_type_id"] for x in rows if x["relation"] == relation}
        type_names[relation] = _relation_type_names(RELATIONS[relation], pks)
    return {
        "entity": describe_entity(entity_type, entity),
        "filters": applied,
        "total": total,
        "undated": undated,
        "offset": params["offset"],
        "truncated": params["offset"] + len(rows) < total,
        "results": [
            {
                "id": x["relation_pk"],
                "relation": x["relation"],
                "relation_type": {
                    "id": x["relation_type_id"],
                    "name": type_names[x["relation"]][x["relation_type_id"]][
                        x["reverse"]
                    ],
                },
                **{field: x[field] for field in DATE_FIELDS},
                "entity": entities[x["related_type"], x["other"]],
                "included": included.get((x["related_type"], x["other"])),
            }
            for x in rows
        ],
    }


def _union_page(querysets, order_by, params):
    """(number of all rows, rows of the page) of several querysets"""
    if not querysets:
        return 0, []
    total = sum(qs.count() for qs in querysets)
    offset = params["offset"]
    if offset >= total:
        return total, []
    rows = querysets[0].union(*querysets[1:], all=True).order_by(*order_by)
    return total, list(rows[offset : offset + params["limit"]])


def _relation_type_names(relation_class, pks):
    """{id: (name, name read from the target)}"""
    return {
        pk: (name, name_reverse or name)
        for pk, name, name_reverse in relation_type_model(relation_class)
        .objects.filter(pk__in=pks)
        .order_by()
        .values_list("pk", "name", "name_reverse")
    }


def _included(keys, params):
    """{(entity type, id): entities of the type ``include`` related to it}, at
    most ``MAX_INCLUDED`` for each entity and side of the relation."""
    include = params.get("include")
    if not include:
        return {}
    pks = defaultdict(list)
    for entity_type, pk in keys:
        pks[entity_type].append(pk)
    found = []
    result = {
        (entity_type, pk): {"total": 0, "results": []}
        for entity_type, x in pks.items()
        for pk in x
    }
    for entity_type, own_pks in pks.items():
        relation_class = relation_between(entity_type, include)
        for reverse, (own, other) in enumerate(
            (sides(relation_class), sides(relation_class)[::-1])
        ):
            if (own[1], other[1]) != (entity_type, include):
                continue
            partition = {"partition_by": [F(own[0])]}
            rows = list(
                relation_class.objects.order_by()
                .filter(**{f"{own[0]}__in": own_pks})
                .annotate(
                    number=Window(RowNumber(), order_by=F("pk").asc(), **partition),
                    total=Window(Count("pk"), **partition),
                )
                .filter(number__lte=MAX_INCLUDED)
                .order_by(own[0], "number")
                .values_list(own[0], other[0], "relation_type_id", "number", "total")
            )
            names = _relation_type_names(relation_class, {row[2] for row in rows})
            for own_pk, other_pk, type_pk, number, total in rows:
                key = (entity_type, own_pk)
                if number == 1:
                    result[key]["total"] += total
                relation_type = {"id": type_pk, "name": names[type_pk][reverse]}
                found.append((key, relation_type, (include, other_pk)))
    entities = describe_entities(x[2] for x in found)
    for key, relation_type, other_key in found:
        result[key]["results"].append(
            {"relation_type": relation_type, "entity": entities[other_key]}
        )
    return result


def _querysets_of_entity(entity_type, pk, params, applied):
    """[(relation class, type of the other entity, relations of the entity)], not
    yet filtered by year; the relations are annotated with ``other``, ``other_kind`` and ``reverse``
    (True if the entity is the target)."""
    selected = []
    # a type can be the name of types in several vocabularies
    found = {"relation_type": {}, "related_kind": {}}
    for relation_class in AbstractRelation.get_relation_classes_of_entity_name(
        entity_type
    ):
        (source, source_type), (target, target_type) = sides(relation_class)
        related_type = target_type if source_type == entity_type else source_type
        if params.get("related_type", related_type) != related_type:
            continue
        kinds = kind_model(related_type)
        filters = {}
        if "relation_type" in params:
            filters["relation_type"] = find_types(
                relation_type_model(relation_class),
                params["relation_type"],
                params["include_subtypes"],
            )
        if "related_kind" in params:
            filters["related_kind"] = (
                find_types(kinds, params["related_kind"], params["include_subtypes"])
                if kinds
                else {}
            )
        for param, types in filters.items():
            found[param].update(types)
        if not all(filters.values()):
            continue

        qs = relation_class.objects.order_by()
        if source_type == target_type:
            is_source = When(**{source: pk}, then=F(target))
            qs = qs.filter(Q(**{source: pk}) | Q(**{target: pk})).annotate(
                other=Case(is_source, default=F(source)),
                reverse=Case(
                    When(**{source: pk}, then=Value(0)),
                    default=Value(1),
                    output_field=IntegerField(),
                ),
            )
            if kinds:
                qs = qs.annotate(
                    other_kind=Case(
                        When(**{source: pk}, then=F(f"{target}__kind")),
                        default=F(f"{source}__kind"),
                    )
                )
        else:
            own, other = (
                (source, target) if source_type == entity_type else (target, source)
            )
            qs = qs.filter(**{own: pk}).annotate(
                other=F(other),
                reverse=Value(int(own == target), output_field=IntegerField()),
            )
            if kinds:
                qs = qs.annotate(other_kind=F(f"{other}__kind"))
        if "relation_type" in filters:
            qs = qs.filter(relation_type__in=list(filters["relation_type"]))
        if "related_kind" in filters:
            qs = qs.filter(other_kind__in=list(filters["related_kind"]))
        selected.append((relation_class, related_type, qs))
    for param, types in found.items():
        if param not in params:
            continue
        if not types:
            raise ValidationError(
                {
                    param: (
                        f"'{params[param]}' is not an id or name of a type that is "
                        "possible here, see the vocabulary endpoint."
                    )
                }
            )
        applied[param] = types_as_list(types)
    if "related_type" in params:
        applied["related_type"] = params["related_type"]
    return selected


def _group_relations(relation_class, related_type, qs, group_by, limit):
    numbers = {"relations": Count("pk"), "entities": Count("other", distinct=True)}
    if group_by == "relation_type":
        rows = list(
            qs.values("relation_type", "reverse")
            .annotate(**numbers)
            .order_by("-relations", "relation_type", "reverse")
            .values_list("relation_type", "reverse", "relations", "entities")[:limit]
        )
        model = relation_type_model(relation_class)
        details = type_details(model, {row[0] for row in rows})
        reverse_names = dict(
            model.objects.filter(pk__in=list(details)).values_list("pk", "name_reverse")
        )
        result = []
        for value, reverse, relations, entities in rows:
            row = group_row(value, details)
            if reverse:
                row["label"] = reverse_names[value]
            row |= {"relations": relations, "entities": entities}
            result.append({"related_type": related_type, **row})
        return result

    kinds = kind_model(related_type)
    if kinds is None:
        numbers = qs.aggregate(**numbers)
        if not numbers["relations"]:
            return []
        row = {"related_type": related_type, **group_row(None, {}), **numbers}
        return [{**row, "label": related_type}]
    rows = list(
        qs.values("other_kind")
        .annotate(**numbers)
        .order_by("-relations", "other_kind")
        .values_list("other_kind", "relations", "entities")[:limit]
    )
    details = type_details(kinds, [row[0] for row in rows])
    return [
        {
            "related_type": related_type,
            **group_row(value, details),
            "relations": relations,
            "entities": entities,
        }
        for value, relations, entities in rows
    ]


# --- lookup and lists --------------------------------------------------------


def search(params):
    """Entities whose names contain all words of ``q``: best matches first."""
    words = [x for x in re.split(r"[\s,;]+", params["q"]) if x]
    if not words:
        raise ValidationError({"q": "Must contain at least one word."})
    # looked up only once, not for each entity type
    named = {
        word: set(
            _names().filter(label__icontains=word).values_list("temp_entity", flat=True)
        )
        for word in words
    }
    exactly_named = set(
        _names().filter(label__iexact=params["q"]).values_list("temp_entity", flat=True)
    )
    selected = []
    for entity_type, model in ENTITIES.items():
        if params.get("type", entity_type) != entity_type:
            continue
        person = entity_type == "person"
        qs = model.objects.order_by()
        for word in words:
            q = Q(name__icontains=word) | Q(pk__in=named[word])
            if person:
                q |= Q(first_name__icontains=word)
            qs = qs.filter(q)
        exact, start = Q(name__iexact=params["q"]), Q(name__istartswith=params["q"])
        if person:
            qs = qs.annotate(
                forward=Concat("first_name", Value(" "), "name"),
                backward=Concat("name", Value(", "), "first_name"),
            )
            for name in ("forward", "backward"):
                exact |= Q(**{f"{name}__iexact": params["q"]})
                start |= Q(**{f"{name}__istartswith": params["q"]})
        selected.append(
            qs.annotate(
                entity_type=Value(entity_type, output_field=CharField()),
                entity_pk=F("pk"),
                match=Case(
                    When(exact, then=Value(0)),
                    When(pk__in=exactly_named, then=Value(1)),
                    When(start, then=Value(2)),
                    default=Value(3),
                    output_field=IntegerField(),
                ),
            ).values("entity_type", "entity_pk", "match")
        )
    total, rows = _union_page(selected, ["match", "entity_pk"], params)
    keys = [(x["entity_type"], x["entity_pk"]) for x in rows]
    entities = describe_entities(keys)
    names = defaultdict(list)
    for pk, label in (
        _names()
        .filter(temp_entity__in=[pk for _, pk in keys])
        .order_by("pk")
        .values_list("temp_entity", "label")
    ):
        if label and label not in names[pk]:
            names[pk].append(label)
    return {
        "total": total,
        "offset": params["offset"],
        "truncated": params["offset"] + len(rows) < total,
        "results": [
            {**entities[key], "alternative_names": names[key[1]]} for key in keys
        ],
    }


def _names():
    return Label.objects.exclude(label_type__name__in=NO_NAME_LABELS).order_by()


def entity_details(pk, params):
    entity_type, entity = get_entity(pk)
    if entity is None:
        raise NotFound(f"There is no entity with the id {pk}.")
    is_person = entity_type == "person"
    return {
        **describe_entity(entity_type, entity),
        "gender": (entity.gender or None) if is_person else None,
        "professions": (
            list(entity.profession.order_by("name").values("id", "name"))
            if is_person
            else []
        ),
        "lat": getattr(entity, "lat", None),
        "lng": getattr(entity, "lng", None),
        "alternative_names": [
            {"name": name, "type": label_type}
            for name, label_type in _names()
            .filter(temp_entity=pk)
            .exclude(label="")
            .order_by("pk")
            .values_list("label", "label_type__name")
        ],
        "same_as": [x.uri for x in entity.get_sorted_uris() if x.uri],
    }


def list_entities(entity_type, params):
    applied = {}
    qs = _filter_entities(entity_type, params, applied)
    in_range, undated = _date_filters(params, applied)
    numbers = _totals(qs, in_range, undated)
    offset = params["offset"]
    # undated entities are last
    page = qs.filter(in_range).order_by("start_date", "pk")
    entities = list(page[offset : offset + params["limit"]])
    included = _included([(entity_type, x.pk) for x in entities], params)
    return {
        "entity_type": entity_type,
        "filters": applied,
        **numbers,
        "offset": offset,
        "truncated": offset + len(entities) < numbers["total"],
        "results": [
            {
                **describe_entity(entity_type, x),
                "included": included.get((entity_type, x.pk)),
            }
            for x in entities
        ],
    }


# --- vocabulary --------------------------------------------------------------


def vocabulary(params):
    model = VOCABULARIES[params["type"]]
    is_relation = params["type"] in RELATIONS
    qs = model.objects.order_by("name", "pk")
    if "q" in params:
        q = Q(name__icontains=params["q"])
        if is_relation:
            q |= Q(name_reverse__icontains=params["q"])
        qs = qs.filter(q)
    fields = ["pk", "name", "parent_class_id", "parent_class__name"]
    if is_relation:
        fields += ["name_reverse", "canonical_inverse_id"]
    limit = params["limit"]
    rows = list(qs.values(*fields)[: limit + 1])
    return {
        "type": params["type"],
        "total": qs.count(),
        "truncated": len(rows) > limit,
        "results": [
            {
                "id": row["pk"],
                "name": row["name"],
                "name_reverse": row.get("name_reverse"),
                "parent": (
                    {"id": row["parent_class_id"], "name": row["parent_class__name"]}
                    if row["parent_class_id"]
                    else None
                ),
                "deprecated_use_inverse": row.get("canonical_inverse_id"),
            }
            for row in rows[:limit]
        ],
    }
