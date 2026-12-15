import requests
from acdh_geonames_utils.gn_client import NS_MAP, gn_as_object, sanitize_rdf_url
from acdh_id_reconciler import geonames_to_wikidata, gnd_to_wikidata
from acdh_wikidata_pyutils import (
    WikiDataEntity,
    WikiDataOrg,
    WikiDataPerson,
    WikiDataPlace,
)
from AcdhArcheAssets.uri_norm_rules import get_normalized_uri
from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist
from django.db.utils import IntegrityError
from icecream import ic
from lxml import etree
from pylobid.pylobid import PyLobidOrg, PyLobidPerson, PyLobidPlace, PyLobidWork

from apis_core.apis_entities.models import Institution, Person, Place, Work
from apis_core.apis_metainfo.models import (
    Uri,
    get_json_with_retry,
    pick_wikidata_statement_value,
)
from apis_core.apis_relations.models import InstitutionPlace, PersonPlace, PersonWork
from apis_core.apis_vocabularies.models import (
    InstitutionPlaceRelation,
    PersonPlaceRelation,
    PersonWorkRelation,
)
from apis_core.apis_vocabularies.placetypes import (
    WIKIDATA_ID_RE,
    get_place_type_for_geonames_code,
    get_place_type_for_wikidata_ids,
)

GEONAMES_TIMEOUT = 10  # seconds; gn_as_object waits forever
WIKIDATA_CLAIMS_EP = (
    "https://www.wikidata.org/w/api.php?action=wbgetentities"
    "&ids={}&props=claims&format=json"
)
WIKIDATA_IDS_PER_REQUEST = 50  # the most wbgetentities takes

DOMAIN_MAPPING = settings.DOMAIN_MAPPING
BIRTH_REL = settings.BIRTH_REL
DEATH_REL = settings.DEATH_REL
LOCATED_REL = settings.ORG_LOCATED_IN
CREATED_REL = settings.AUTHOR_RELS

# "mul" is the language-independent default label of a wikidata item
WIKIDATA_LABEL_LANGUAGES = ("mul", "de", "en")
WIKIDATA_LABELS_EP = (
    "https://www.wikidata.org/w/api.php?action=wbgetentities"
    "&ids={}&props=labels&format=json"
)


def pick_wikidata_label(labels):
    """Returns the label to use from the "labels" of a wikidata item: the
    language-independent ("mul") one, otherwise the German, otherwise the
    English, otherwise any label. Returns an empty string if there is none."""
    for lang in WIKIDATA_LABEL_LANGUAGES:
        value = labels.get(lang, {}).get("value")
        if value:
            return value
    for label in labels.values():
        if label.get("value"):
            return label["value"]
    return ""


def fetch_wikidata_labels(wikidata_ids):
    """Returns {wikidata id: picked label} for the given wikidata ids, fetched
    with one request."""
    wikidata_ids = [x for x in wikidata_ids if x]
    if not wikidata_ids:
        return {}
    data = get_json_with_retry(WIKIDATA_LABELS_EP.format("|".join(wikidata_ids)))
    return {
        key: pick_wikidata_label(value.get("labels", {}))
        for key, value in data.get("entities", {}).items()
    }


def apply_preferred_labels(wd_entity):
    """acdh_wikidata_pyutils uses the English label (or a random one), this sets
    the label picked by pick_wikidata_label instead. For persons, the first and
    last name (taken from the items of P735 and P734) are set the same way."""
    attributes = wd_entity.entity.attributes
    wd_entity.label = pick_wikidata_label(attributes.get("labels", {})) or (
        wd_entity.label
    )
    if not isinstance(wd_entity, WikiDataPerson):
        return wd_entity
    claims = attributes.get("claims", {})
    first_name_id, name_id = (
        (pick_wikidata_statement_value(claims.get(prop, [])) or {}).get("id")
        for prop in ("P735", "P734")
    )
    try:
        labels = fetch_wikidata_labels([first_name_id, name_id])
    except Exception as e:
        # keep the names acdh_wikidata_pyutils found
        ic(e)
        return wd_entity
    first_name = labels.get(first_name_id) or None
    name = labels.get(name_id) or wd_entity.label
    if first_name and name.startswith(f"{first_name} "):
        name = name[len(first_name) + 1 :]
    wd_entity.first_name = first_name
    wd_entity.name = name
    return wd_entity


def get_uri_domain(uri):
    for x in DOMAIN_MAPPING:
        if x[0] in uri:
            return x[1]


def add_uri_to_entity(entity, uri, domain):
    """Adds a (normalized) URI to an existing entity, unless it is already stored.

    Used when an entity is matched via one normdata URI (e.g. geonames or gnd)
    while being imported via another (e.g. wikidata), so that the URI used for
    the import does not get lost.
    """
    if not uri:
        return
    normalized = get_normalized_uri(uri)
    if Uri.objects.filter(uri=normalized).exists():
        return
    try:
        Uri.objects.create(uri=normalized, domain=domain, entity=entity)
    except IntegrityError:
        pass


def fetch_image_safely(entity):
    """Fetches the wikidata image of a newly imported entity. A failing request
    must not break the import, the daily fetch_images command tries again."""
    try:
        entity.fetch_image()
    except Exception as e:
        ic(e)


def get_gender_from_pylobid(fetched_item):
    ent_dict = fetched_item.get_entity_json()
    try:
        gender = ent_dict["gender"][0]["id"]
    except (
        KeyError,
        IndexError,
    ):
        return None
    if "female" in gender:
        return "female"
    else:
        return "male"


def get_or_create_place_from_gnd(uri):
    uri = get_normalized_uri(uri)
    try:
        entity = Uri.objects.get(uri=uri).entity
        entity = Place.objects.get(id=entity.id)
        return entity
    except ObjectDoesNotExist:
        fetched_item = PyLobidPlace(uri)
        apis_entity = {"name": fetched_item.pref_name}
        try:
            lng, lat = fetched_item.coords
        except ValueError:
            lng = False
        if lng:
            apis_entity["lat"] = lat
            apis_entity["lng"] = lng
        entity = Place.objects.create(**apis_entity)
        Uri.objects.create(
            uri=uri,
            domain="gnd",
            entity=entity,
        )
        return entity


def get_or_create_place_from_geonames(uri):
    uri = get_normalized_uri(uri)
    try:
        entity = Uri.objects.get(uri=uri).entity
        entity = Place.objects.get(id=entity.id)
        return entity
    except ObjectDoesNotExist:
        fetched_item = gn_as_object(uri)
        apis_entity = {
            "name": fetched_item["name"],
            "lat": fetched_item["latitude"],
            "lng": fetched_item["longitude"],
        }
        entity = Place.objects.create(**apis_entity)
        Uri.objects.create(
            uri=uri,
            domain="geonames",
            entity=entity,
        )
        entity.kind = get_place_type_for_geonames_code(fetched_item["feature code"])
        entity.save()
        return entity


def geonames_feature_code(uri):
    """the GeoNames feature code ("S.THTR") of a GeoNames URI"""
    response = requests.get(sanitize_rdf_url(uri), timeout=GEONAMES_TIMEOUT)
    response.raise_for_status()
    doc = etree.fromstring(response.content)
    return doc.xpath(".//gn:featureCode/@rdf:resource", namespaces=NS_MAP)[0].split(
        "#"
    )[1]


def wikidata_instance_of_ids(claims):
    """The ids of the "instance of" (P31) values of a Wikidata item:
    statements with rank "preferred" first, "deprecated" ones left out."""
    ranked = []
    for statement in claims.get("P31", []):
        if statement.get("rank") == "deprecated":
            continue
        try:
            value = statement["mainsnak"]["datavalue"]["value"]["id"]
        except KeyError, TypeError:
            continue
        ranked.append((statement.get("rank") != "preferred", value))
    return [value for _, value in sorted(ranked, key=lambda x: x[0])]


def wikidata_geonames_uri(claims):
    """The GeoNames URI (P1566) of a Wikidata item, None if it has none."""
    for statement in claims.get("P1566", []):
        if statement.get("rank") == "deprecated":
            continue
        try:
            gn_id = statement["mainsnak"]["datavalue"]["value"]
        except KeyError, TypeError:
            continue
        return f"https://www.geonames.org/{gn_id}"
    return None


def fetch_wikidata_claims(wikidata_ids):
    """{wikidata id: claims} for the given ids, WIKIDATA_IDS_PER_REQUEST
    items per request. Ids Wikidata doesn't know are left out."""
    wikidata_ids = [
        x for x in dict.fromkeys(wikidata_ids) if x and WIKIDATA_ID_RE.match(x)
    ]
    claims = {}
    for i in range(0, len(wikidata_ids), WIKIDATA_IDS_PER_REQUEST):
        batch = wikidata_ids[i : i + WIKIDATA_IDS_PER_REQUEST]
        while batch:
            data = get_json_with_retry(WIKIDATA_CLAIMS_EP.format("|".join(batch)))
            # one unknown id ("no-such-entity") fails the whole request
            bad_id = data.get("error", {}).get("id")
            if bad_id not in batch:
                break
            batch.remove(bad_id)
        for key, value in data.get("entities", {}).items():
            if "claims" in value:
                key = value.get("redirects", {}).get("from", key)
                claims[key] = value["claims"]
    return claims


def place_type_from_claims(claims, geonames_uri=None):
    """The place type for a place (#607): the one of its GeoNames feature
    code if there is a GeoNames URI – the given one or the item's (P1566);
    GeoNames gives exactly one, precise for settlements –, otherwise the one
    matching its "instance of" (P31) values – buildings and institutions
    (theatres, coffee houses, hotels) seldom have a GeoNames link. None if
    neither."""
    geonames_uri = geonames_uri or wikidata_geonames_uri(claims)
    if geonames_uri:
        try:
            code = geonames_feature_code(geonames_uri)
            place_type = get_place_type_for_geonames_code(code)
            if place_type:
                return place_type
        except Exception as e:
            ic(e)
    return get_place_type_for_wikidata_ids(wikidata_instance_of_ids(claims))


def place_type_from_wikidata(wd_entity):
    """The place type for a Wikidata place, see place_type_from_claims."""
    return place_type_from_claims(
        wd_entity.entity.attributes.get("claims", {}), wd_entity.geonames_uri
    )


def set_missing_place_type(entity, wd_entity, place_type=None):
    """Gives a place without type the given one or the one from Wikidata.
    A type already set (maybe by hand) is never replaced."""
    if entity.kind_id:
        return entity
    place_type = place_type or place_type_from_wikidata(wd_entity)
    if place_type:
        entity.kind = place_type
        entity.save()
    return entity


def get_or_create_place_from_wikidata(uri, place_type=None):
    """``place_type``: known from elsewhere (e.g. the GeoNames URI the import
    started with); otherwise it is taken from Wikidata."""
    try:
        entity = Uri.objects.get(uri=uri).entity
        entity = Place.objects.get(id=entity.id)
        return entity
    except ObjectDoesNotExist:
        wd_entity = WikiDataPlace(uri)
        apply_preferred_labels(wd_entity)
        try:
            entity = Uri.objects.get(uri=wd_entity.geonames_uri).entity
            entity = Place.objects.get(id=entity.id)
            add_uri_to_entity(entity, uri, "wikidata")
            return set_missing_place_type(entity, wd_entity, place_type)
        except ObjectDoesNotExist:
            try:
                entity = Uri.objects.get(uri=wd_entity.gnd_uri).entity
                entity = Place.objects.get(id=entity.id)
                add_uri_to_entity(entity, uri, "wikidata")
                return set_missing_place_type(entity, wd_entity, place_type)
            except ObjectDoesNotExist:
                apis_entity = wd_entity.get_apis_entity()
                entity = Place.objects.create(**apis_entity)
                set_missing_place_type(entity, wd_entity, place_type)
                Uri.objects.create(
                    uri=get_normalized_uri(uri),
                    domain="wikidata",
                    entity=entity,
                )
                try:
                    if wd_entity.gnd_uri:
                        Uri.objects.create(
                            uri=get_normalized_uri(wd_entity.gnd_uri),
                            domain="gnd",
                            entity=entity,
                        )
                except IntegrityError:
                    pass
                if wd_entity.wien_geschichte_wiki:
                    try:
                        Uri.objects.create(
                            uri=get_normalized_uri(wd_entity.wien_geschichte_wiki),
                            domain="wiengeschichtewiki",
                            entity=entity,
                        )
                    except IntegrityError:
                        pass
                try:
                    if wd_entity.geonames_uri:
                        Uri.objects.create(
                            uri=get_normalized_uri(wd_entity.geonames_uri),
                            domain="geonames",
                            entity=entity,
                        )
                except IntegrityError:
                    pass
        fetch_image_safely(entity)
        return entity


def get_or_create_person_from_gnd(uri):
    uri = get_normalized_uri(uri)
    try:
        entity = Uri.objects.get(uri=uri).entity
        entity = Person.objects.get(id=entity.id)
        return entity
    except ObjectDoesNotExist:
        fetched_item = PyLobidPerson(uri)
        pref_name = fetched_item.pref_name
        if ", " in pref_name:
            name, first_name = pref_name.split(", ")
        else:
            name, first_name = pref_name, None
        apis_entity = {
            "name": name,
            "first_name": first_name,
            "gender": get_gender_from_pylobid(fetched_item),
        }
        life_dates = fetched_item.get_life_dates()
        apis_entity["start_date_written"] = life_dates.get("birth_date_str", None)
        apis_entity["end_date_written"] = life_dates.get("death_date_str", None)
        entity = Person.objects.create(**apis_entity)
        Uri.objects.create(
            uri=uri,
            domain="gnd",
            entity=entity,
        )
        return entity


def get_or_create_org_from_gnd(uri):
    uri = get_normalized_uri(uri.strip())
    try:
        entity = Uri.objects.get(uri=uri).entity
        entity = Institution.objects.get(id=entity.id)
        return entity
    except ObjectDoesNotExist:
        fetched_item = PyLobidOrg(uri)
        pref_name = fetched_item.pref_name
        apis_entity = {
            "name": pref_name,
        }
        entity = Institution.objects.create(**apis_entity)
        Uri.objects.create(
            uri=uri,
            domain="gnd",
            entity=entity,
        )
        return entity


def get_or_create_person_from_wikidata(uri):
    uri = get_normalized_uri(uri)
    try:
        entity = Uri.objects.get(uri=uri).entity
        entity = Person.objects.get(id=entity.id)
        return entity
    except ObjectDoesNotExist:
        wd_entity = WikiDataPerson(uri)
        apply_preferred_labels(wd_entity)
        try:
            entity = Uri.objects.get(uri=wd_entity.gnd_uri).entity
            entity = Person.objects.get(id=entity.id)
            add_uri_to_entity(entity, uri, "wikidata")
            return entity
        except ObjectDoesNotExist:
            apis_entity = wd_entity.get_apis_entity()
            entity = Person.objects.create(**apis_entity)
            Uri.objects.create(
                uri=get_normalized_uri(uri),
                domain="wikidata",
                entity=entity,
            )
            if wd_entity.gnd_uri:
                try:
                    Uri.objects.create(
                        uri=get_normalized_uri(wd_entity.gnd_uri),
                        domain="gnd",
                        entity=entity,
                    )
                except IntegrityError:
                    pass
            if wd_entity.wien_geschichte_wiki:
                try:
                    Uri.objects.create(
                        uri=get_normalized_uri(wd_entity.wien_geschichte_wiki),
                        domain="wiengeschichtewiki",
                        entity=entity,
                    )
                except IntegrityError:
                    pass
            if wd_entity.place_of_birth:
                try:
                    relation_type = PersonPlaceRelation.objects.get(id=BIRTH_REL[0])
                except ObjectDoesNotExist:
                    relation_type, _ = PersonPlaceRelation.objects.get_or_create(
                        name="geboren in"
                    )
                place = get_or_create_place_from_wikidata(wd_entity.place_of_birth)
                PersonPlace.objects.get_or_create(
                    related_person=entity,
                    related_place=place,
                    relation_type=relation_type,
                    start_date_written=apis_entity["start_date_written"],
                )
            if wd_entity.place_of_death:
                try:
                    relation_type = PersonPlaceRelation.objects.get(id=DEATH_REL[0])
                except ObjectDoesNotExist:
                    relation_type, _ = PersonPlaceRelation.objects.get_or_create(
                        name="gestorben in"
                    )
                place = get_or_create_place_from_wikidata(wd_entity.place_of_death)
                PersonPlace.objects.get_or_create(
                    related_person=entity,
                    related_place=place,
                    relation_type=relation_type,
                    start_date_written=apis_entity["end_date_written"],
                )
        fetch_image_safely(entity)
        return entity


def get_or_create_work_from_gnd(uri):
    try:
        entity = Uri.objects.get(uri=uri).entity
        entity = Work.objects.get(id=entity.id)
        return entity
    except ObjectDoesNotExist:
        fetched_item = PyLobidWork(uri)
        try:
            start_date_written, end_date_written = fetched_item.date_of_creation.split(
                "-"
            )
        except ValueError:
            start_date_written, end_date_written = fetched_item.date_of_creation, ""
        apis_entity = {
            "name": fetched_item.pref_name,
            "start_date_written": start_date_written,
            "end_date_written": end_date_written,
        }
        entity = Work.objects.create(**apis_entity)
        Uri.objects.create(
            uri=uri,
            domain="gnd",
            entity=entity,
        )
        try:
            start_date_written, end_date_written = (
                fetched_item.date_of_production.split("-")
            )
        except ValueError:
            pass
        for x in fetched_item.creators:
            if x["role"] in ["firstAuthor", "author", "firstComposer"]:
                # gnd_to_wikidata returns {} without a match; fall back to GND
                # then, and also when Wikidata is unreachable or rate-limited
                try:
                    wikidata_url = gnd_to_wikidata(x["id"]).get("wikidata")
                except requests.RequestException:
                    wikidata_url = None
                if wikidata_url:
                    creator = get_or_create_person_from_wikidata(wikidata_url)
                else:
                    creator = get_or_create_person_from_gnd(x["id"])
                try:
                    relation_type = PersonWorkRelation.objects.get(id=CREATED_REL[0])
                except ObjectDoesNotExist:
                    relation_type, _ = PersonWorkRelation.objects.get_or_create(
                        name="hat geschaffen"
                    )
                PersonWork.objects.get_or_create(
                    related_person=creator,
                    related_work=entity,
                    relation_type=relation_type,
                    start_date_written=start_date_written,
                    end_date_written=end_date_written,
                )
        return entity


def get_or_create_work_from_wikidata(uri):
    try:
        entity = Uri.objects.get(uri=uri).entity
        entity = Work.objects.get(id=entity.id)
        return entity
    except ObjectDoesNotExist:
        wd_entity = WikiDataEntity(uri)
        apply_preferred_labels(wd_entity)
        if wd_entity.gnd_uri:
            try:
                entity = Uri.objects.get(uri=wd_entity.gnd_uri).entity
                entity = Work.objects.get(id=entity.id)
                add_uri_to_entity(entity, uri, "wikidata")
                return entity
            except ObjectDoesNotExist:
                entity = get_or_create_work_from_gnd(wd_entity.gnd_uri)
                Uri.objects.create(
                    uri=get_normalized_uri(uri),
                    domain="wikidata",
                    entity=entity,
                )
                fetch_image_safely(entity)
                return entity
        else:
            apis_entity = wd_entity.get_apis_entity()
            entity = Work.objects.create(**apis_entity)
            Uri.objects.create(
                uri=get_normalized_uri(uri),
                domain="wikidata",
                entity=entity,
            )
            fetch_image_safely(entity)
            return entity


def get_or_create_org_from_wikidata(uri):
    try:
        entity = Uri.objects.get(uri=uri).entity
        entity = Institution.objects.get(id=entity.id)
        return entity
    except ObjectDoesNotExist:
        wd_entity = WikiDataOrg(uri)
        apply_preferred_labels(wd_entity)
        try:
            entity = Uri.objects.get(uri=wd_entity.gnd_uri).entity
            entity = Institution.objects.get(id=entity.id)
            add_uri_to_entity(entity, uri, "wikidata")
            return entity
        except ObjectDoesNotExist:
            apis_entity = wd_entity.get_apis_entity()
            entity = Institution.objects.create(**apis_entity)
            Uri.objects.create(
                uri=get_normalized_uri(uri),
                domain="wikidata",
                entity=entity,
            )
            if wd_entity.gnd_uri:
                try:
                    Uri.objects.create(
                        uri=get_normalized_uri(wd_entity.gnd_uri),
                        domain="gnd",
                        entity=entity,
                    )
                except IntegrityError:
                    pass
            if wd_entity.wien_geschichte_wiki:
                try:
                    Uri.objects.create(
                        uri=get_normalized_uri(wd_entity.wien_geschichte_wiki),
                        domain="wiengeschichtewiki",
                        entity=entity,
                    )
                except IntegrityError:
                    pass
            if wd_entity.location:
                try:
                    relation_type = InstitutionPlaceRelation.objects.get(
                        id=LOCATED_REL[0]
                    )
                except ObjectDoesNotExist:
                    relation_type, _ = InstitutionPlaceRelation.objects.get_or_create(
                        name="angesiedelt in"
                    )
                place = get_or_create_place_from_wikidata(wd_entity.location)
                InstitutionPlace.objects.get_or_create(
                    related_institution=entity,
                    related_place=place,
                    relation_type=relation_type,
                    start_date_written=apis_entity["start_date_written"],
                )
        fetch_image_safely(entity)
        return entity


def import_from_normdata(raw_url, entity_type):
    place_type = False
    normalized_url = get_normalized_uri(raw_url.strip())
    try:
        entity = Uri.objects.get(uri=normalized_url).entity
        return entity
    except ObjectDoesNotExist:
        pass
    domain = get_uri_domain(normalized_url)
    if domain == "gnd":
        try:
            wikidata_url = gnd_to_wikidata(normalized_url)["wikidata"]
        except:  # noqa
            if entity_type == "work":
                try:
                    entity = get_or_create_work_from_gnd(normalized_url)
                    return entity
                except Exception as e:
                    ic(e)
                    wikidata_url = False
            if entity_type == "place":
                try:
                    entity = get_or_create_place_from_gnd(normalized_url)
                    return entity
                except Exception as e:
                    ic(e)
                    wikidata_url = False
            elif entity_type == "person":
                try:
                    entity = get_or_create_person_from_gnd(normalized_url)
                    return entity
                except Exception as e:
                    ic(e)
                    wikidata_url = False
            elif entity_type == "institution":
                try:
                    entity = get_or_create_org_from_gnd(normalized_url)
                    return entity
                except Exception as e:
                    ic(e)
                    wikidata_url = False
            wikidata_url = False
    elif domain == "geonames":
        try:
            fetched_item = gn_as_object(normalized_url)
            place_type = get_place_type_for_geonames_code(fetched_item["feature code"])
        except:  # noqa
            pass
        try:
            wikidata_url = geonames_to_wikidata(normalized_url)["wikidata"]
        except:  # noqa
            try:
                entity = get_or_create_place_from_geonames(normalized_url)
                return entity
            except Exception as e:
                ic(e)
                wikidata_url = False
    elif domain == "wikidata":
        wikidata_url = normalized_url
    else:
        wikidata_url = False
    if wikidata_url:
        try:
            entity = Uri.objects.get(uri=normalized_url).entity
            return entity
        except ObjectDoesNotExist:
            if entity_type == "place":
                entity = get_or_create_place_from_wikidata(
                    wikidata_url, place_type=place_type or None
                )
            elif entity_type == "person":
                entity = get_or_create_person_from_wikidata(wikidata_url)
            elif entity_type == "work":
                entity = get_or_create_work_from_wikidata(wikidata_url)
            else:
                entity = get_or_create_org_from_wikidata(wikidata_url)
    else:
        entity = None
    return entity
