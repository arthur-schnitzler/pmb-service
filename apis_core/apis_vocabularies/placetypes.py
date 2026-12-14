"""One vocabulary for place types (#607).

Every place type has a German name. Where GeoNames knows the type, the
feature code (e.g. ``S.THTR``) is stored in ``PlaceType.geonames_code``.
Types GeoNames does not cover (Kaffeehaus, Verlag, …) have no code.

The German names of all GeoNames feature codes are kept in
``data/geonames_feature_codes_de.csv``.
"""

import csv
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from django.db import transaction
from django.db.models import Count

FEATURE_CODES_CSV = Path(__file__).parent / "data" / "geonames_feature_codes_de.csv"

# a GeoNames feature code at the start of a name: "S.THTR", "T.ISL [Insel]"
GEONAMES_CODE_RE = re.compile(r"^([A-Z])\.([A-Z0-9]+)\b")

# the code of the former PMB vocabulary at the end of a name: "Theater (K.THE)"
OLD_PMB_CODE_RE = re.compile(r"\s*\([AKN]\.[A-Z]+\)$")

# old names whose German name differs from the one in the new vocabulary;
# None means: not a place type, places lose their type
ALIASES = {
    "Anhöhe": "Hügel",
    "Bahnhofsgebäude": "Bahnhof",
    "Besiedelter Ort": "Ortschaft",
    "Filmproduktionsfirma": "Filmgesellschaft",
    "Galerie": "Kunstgalerie",
    "Monument": "Denkmal",
    "Pferderennbahn": "Rennbahn",
    "Teil eines besiedelten Ortes": "Ortsteil",
    "kein passender Code gefunden": None,
    "no type provided": None,
}


@lru_cache
def feature_codes():
    """GeoNames feature code -> dict with German name and English description"""
    with open(FEATURE_CODES_CSV, encoding="utf-8") as f:
        return {row["code"]: row for row in csv.DictReader(f)}


@lru_cache
def code_by_name():
    return {row["name"]: code for code, row in feature_codes().items()}


def geonames_code_in(name):
    """the GeoNames feature code a name starts with, if it is a known one"""
    match = GEONAMES_CODE_RE.match(name.strip())
    if match and match.group(0) in feature_codes():
        return match.group(0)
    return None


def german_name(code):
    row = feature_codes().get(code)
    return row["name"] if row else None


def description_for(code):
    row = feature_codes().get(code)
    if not row:
        return ""
    return f"{row['name_en']}: {row['description_en']}".strip(": ")


def resolve(name):
    """Where a place type of the given name belongs in the new vocabulary.

    Returns ``(german_name, geonames_code)``; the code is "" for types
    GeoNames does not know. Returns ``None`` if the name is no place type.
    """
    code = geonames_code_in(name)
    if code:
        return german_name(code), code
    base = OLD_PMB_CODE_RE.sub("", name).strip()
    if base in ALIASES:
        base = ALIASES[base]
        if base is None:
            return None
    return base, code_by_name().get(base, "")


def get_place_type_for_geonames_code(code):
    """The place type for a GeoNames feature code; created if needed.

    Used by imports from GeoNames so that they never add raw codes.
    """
    from apis_core.apis_vocabularies.models import PlaceType

    code = (code or "").strip()
    if not code:
        return None
    place_type = PlaceType.objects.filter(geonames_code=code).first()
    if place_type:
        return place_type
    name = german_name(code) or code
    place_type = PlaceType.objects.filter(name=name).first()
    if place_type:
        if not place_type.geonames_code:
            PlaceType.objects.filter(pk=place_type.pk).update(geonames_code=code)
            place_type.geonames_code = code
        return place_type
    return PlaceType.objects.create(
        name=name, geonames_code=code, description=description_for(code)
    )


def plan():
    """Planned changes as a list of dicts, one per existing place type."""
    from apis_core.apis_vocabularies.models import PlaceType

    types = list(
        PlaceType.objects.annotate(
            places=Count("place", distinct=True),
            # parent_class points to VocabsBaseClass: children of any vocabulary
            children=Count("vocabsbaseclass", distinct=True),
        ).order_by("pk")
    )
    groups = defaultdict(list)
    rows = []
    for place_type in types:
        target = resolve(place_type.name)
        if target is None:
            rows.append(row_for(place_type, "remove", "", "", None))
        else:
            groups[target].append(place_type)
    for (name, code), members in groups.items():
        # deleting a type also deletes its child types (on_delete=CASCADE),
        # so a group is only unused if it has neither places nor children
        if not any(m.places or m.children for m in members):
            for place_type in members:
                rows.append(row_for(place_type, "delete_unused", name, code, None))
            continue
        keeper = choose_keeper(members, name)
        for place_type in members:
            if place_type is keeper:
                continue
            rows.append(row_for(place_type, "merge", name, code, keeper))
        if keeper.name == name and keeper.geonames_code == code:
            rows.append(row_for(keeper, "keep", name, code, None))
        else:
            rows.append(row_for(keeper, "rename", name, code, None))
    rows.sort(key=lambda row: (row["new_name"], row["action"], row["type_id"]))
    return rows


def choose_keeper(members, name):
    """the type that survives a merge: most places > same name > lowest id

    so that as few places as possible change their type id
    """
    return min(members, key=lambda t: (-t.places, t.name != name, t.pk))


def row_for(place_type, action, new_name, code, keeper):
    return {
        "action": action,
        "type_id": place_type.pk,
        "old_name": place_type.name,
        "new_name": new_name,
        "geonames_code": code,
        "merged_into": keeper.pk if keeper else "",
        "places": place_type.places,
    }


def apply(rows):
    """Writes the changes of ``plan()``; everything or nothing."""
    from apis_core.apis_entities.models import Place
    from apis_core.apis_vocabularies.models import PlaceType, VocabsBaseClass

    with transaction.atomic():
        for row in rows:
            if row["action"] == "merge":
                old, new = row["type_id"], row["merged_into"]
                Place.objects.filter(kind_id=old).update(kind_id=new)
                VocabsBaseClass.objects.filter(parent_class_id=old).exclude(
                    pk=new
                ).update(parent_class_id=new)
                VocabsBaseClass.objects.filter(pk=new, parent_class_id=old).update(
                    parent_class=None
                )
                PlaceType.objects.filter(pk=old).delete()
            elif row["action"] in ("remove", "delete_unused"):
                Place.objects.filter(kind_id=row["type_id"]).update(kind=None)
                VocabsBaseClass.objects.filter(parent_class_id=row["type_id"]).update(
                    parent_class=None
                )
                PlaceType.objects.filter(pk=row["type_id"]).delete()
        for row in rows:
            if row["action"] == "rename":
                place_type = PlaceType.objects.get(pk=row["type_id"])
                fields = {
                    "name": row["new_name"],
                    "geonames_code": row["geonames_code"],
                }
                if row["geonames_code"] and (
                    not place_type.description
                    or "geonames.org" in place_type.description
                ):
                    fields["description"] = description_for(row["geonames_code"])
                PlaceType.objects.filter(pk=row["type_id"]).update(**fields)
