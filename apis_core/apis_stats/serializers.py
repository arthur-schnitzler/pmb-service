"""Query parameters and responses of the stats endpoints.

The help texts end up in the OpenAPI schema and are what an MCP client knows
about the parameters.
"""

from rest_framework import serializers

from apis_core.apis_entities.models import Person
from apis_core.apis_stats.queries import (
    DATE_PARTS,
    ENTITIES,
    MAX_INCLUDED,
    UNKNOWN,
    VOCABULARIES,
)

DEFAULT_LIMIT = 20
MAX_LIMIT = 100
MAX_ID = 2**31 - 1

TYPE_HELP = "Id or exact name (case-insensitive), see the vocabulary endpoint."
DATE_GROUPS = [f"{x}_{part}" for x in ("start", "end") for part in DATE_PARTS]


def year(help_text):
    return serializers.IntegerField(
        required=False, min_value=1, max_value=9999, help_text=help_text
    )


def type_field(help_text):
    return serializers.CharField(
        required=False, max_length=500, help_text=f"{help_text} {TYPE_HELP}"
    )


class LimitParams(serializers.Serializer):
    limit = serializers.IntegerField(
        default=DEFAULT_LIMIT,
        min_value=1,
        max_value=MAX_LIMIT,
        help_text="Maximum number of results; `truncated` tells if there are more.",
    )

    def validate(self, attrs):
        for name in attrs:
            if name.endswith("year_from"):
                year_to = attrs.get(name.removesuffix("from") + "to")
                if year_to and attrs[name] > year_to:
                    raise serializers.ValidationError(
                        {name: "Must not be later than the end of the range."}
                    )
        return attrs


class PageParams(serializers.Serializer):
    offset = serializers.IntegerField(
        default=0,
        min_value=0,
        max_value=MAX_ID,
        help_text="Number of results to skip, to get the next page.",
    )


class IncludeParams(PageParams):
    include = serializers.ChoiceField(
        required=False,
        choices=list(ENTITIES),
        help_text=(
            "Also return the entities of this type that are related to each listed "
            f"entity, usually at most {MAX_INCLUDED}, see `included`. E.g. `work` "
            "for the films shown at listed events."
        ),
    )


class SubtypeParams(LimitParams):
    include_subtypes = serializers.BooleanField(
        default=True,
        help_text="Whether types given as filter include all of their subtypes.",
    )


class EntityFilterParams(SubtypeParams):
    kind = type_field("Kind of the place, institution, event or work.")
    profession = type_field("Profession, only for persons.")
    gender = serializers.ChoiceField(
        required=False,
        choices=[x[0] for x in Person.GENDER_CHOICES] + [UNKNOWN],
        help_text="Only for persons.",
    )
    start_year_from = year(
        "First year (inclusive) of the start date: birth of a person, foundation of "
        "an institution, creation of a work, beginning of an event."
    )
    start_year_to = year("Last year (inclusive) of the start date.")
    end_year_from = year(
        "First year (inclusive) of the end date, for persons the date of death."
    )
    end_year_to = year("Last year (inclusive) of the end date.")
    related_to = serializers.IntegerField(
        required=False,
        min_value=1,
        max_value=MAX_ID,
        help_text="PMB id of an entity the counted entities have to be related to.",
    )
    relation_type = type_field(
        "Type of the relation to `related_to`, e.g. 88 for 'geboren in'."
    )
    related_to_role = serializers.ChoiceField(
        required=False,
        choices=["source", "target"],
        help_text=(
            "Side of `related_to` in relations within one entity type. E.g. with "
            "'ist Elternteil von', `source` counts the children of `related_to`, "
            "`target` its parents. Default: both."
        ),
    )
    include_subplaces = serializers.BooleanField(
        default=False,
        help_text=(
            "If `related_to` is a place: also count relations to places which belong "
            "to it ('gehört zu'), e.g. districts of a city."
        ),
    )


class ListParams(EntityFilterParams, IncludeParams):
    pass


class CountsParams(EntityFilterParams):
    group_by = serializers.ChoiceField(
        required=False,
        choices=["kind", "profession", "gender", *DATE_GROUPS],
        help_text=(
            "Largest groups first, date groups chronologically. A person with several "
            "professions is counted in each of them. For date groups the default of "
            f"`limit` is {MAX_LIMIT}."
        ),
    )

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if attrs.get("group_by") in DATE_GROUPS and "limit" not in self.initial_data:
            attrs["limit"] = MAX_LIMIT
        return attrs


class RankingsParams(SubtypeParams):
    rank = serializers.ChoiceField(
        choices=["source", "target"],
        default="source",
        help_text=(
            "Which side of the relation is ranked. E.g. with 'ist Elternteil von', "
            "`source` ranks parents by children, `target` children by parents."
        ),
    )
    relation_type = type_field("Type of the relation.")
    partner_kind = type_field("Kind of the entities on the other side.")
    year_from = year("First year (inclusive) of the start date of the relation.")
    year_to = year("Last year (inclusive) of the start date of the relation.")


class RelationFilterParams(SubtypeParams):
    related_type = serializers.ChoiceField(
        required=False,
        choices=list(ENTITIES),
        help_text="Only relations to entities of this type.",
    )
    relation_type = type_field("Type of the relation.")
    related_kind = type_field("Kind of the related entities.")
    year_from = year("First year (inclusive) of the start date of the relation.")
    year_to = year("Last year (inclusive) of the start date of the relation.")


class EntityRelationsParams(RelationFilterParams):
    group_by = serializers.ChoiceField(
        choices=["relation_type", "related_type", "related_kind"],
        default="relation_type",
        help_text=(
            "`related_kind` groups by the kind of the related place, event, ..., e.g. "
            "'Filmvorführung'. Subtypes are separate groups, see `parent`."
        ),
    )


class EntityRelationsListParams(RelationFilterParams, IncludeParams):
    pass


class SearchParams(LimitParams, PageParams):
    q = serializers.CharField(
        max_length=100,
        help_text=(
            "Words that have to occur in the name, first name or alternative names, "
            "in any order, e.g. `Arthur Schnitzler`."
        ),
    )
    type = serializers.ChoiceField(
        required=False,
        choices=list(ENTITIES),
        help_text="Only entities of this type.",
    )


class NoParams(serializers.Serializer):
    pass


class VocabularyParams(LimitParams):
    type = serializers.ChoiceField(
        choices=list(VOCABULARIES),
        help_text=(
            "Relation types: `personplace`, `personperson`, ...; kinds of entities: "
            "`place`, `institution`, `event`, `work`; professions: `profession`."
        ),
    )
    q = serializers.CharField(
        required=False, max_length=100, help_text="Part of the name."
    )


UNDATED_RELATIONS = (
    "Relations without a date that are left out because of the filter by year; null "
    "without such a filter."
)

# --- responses ---------------------------------------------------------------


class ParentSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()


class DatesSerializer(serializers.Serializer):
    start_date = serializers.DateField(
        allow_null=True,
        help_text=(
            "For sorting. If only the year is known this is an arbitrary day of it, "
            "see `start_date_written` for what is known."
        ),
    )
    start_date_written = serializers.CharField(allow_null=True)
    end_date = serializers.DateField(allow_null=True)
    end_date_written = serializers.CharField(allow_null=True)


class EntityReferenceSerializer(DatesSerializer):
    id = serializers.IntegerField()
    type = serializers.CharField()
    label = serializers.CharField()
    url = serializers.URLField()
    kind = serializers.CharField(
        allow_null=True, help_text="Always null for persons, they have no kind."
    )


class GroupSerializer(serializers.Serializer):
    value = serializers.JSONField(
        allow_null=True,
        help_text="Id of the type, gender or first year (century: its number).",
    )
    label = serializers.CharField()
    parent = ParentSerializer(allow_null=True)


class CountGroupSerializer(GroupSerializer):
    count = serializers.IntegerField()


class RelationGroupSerializer(GroupSerializer):
    related_type = serializers.CharField()
    relations = serializers.IntegerField()
    entities = serializers.IntegerField(help_text="Distinct related entities.")


class ResultSerializer(serializers.Serializer):
    filters = serializers.DictField(help_text="The filters as they were understood.")
    truncated = serializers.BooleanField()


class CountsSerializer(ResultSerializer):
    entity_type = serializers.CharField()
    total = serializers.IntegerField(help_text="Number of distinct entities.")
    undated = serializers.IntegerField(
        allow_null=True,
        help_text=(
            "Entities matching the other filters without the date that is filtered or "
            "grouped by; they are not part of the results."
        ),
    )
    group_by = serializers.CharField(allow_null=True)
    results = CountGroupSerializer(many=True)


class RankSerializer(serializers.Serializer):
    entity = EntityReferenceSerializer()
    partners = serializers.IntegerField(help_text="Distinct related entities.")
    relations = serializers.IntegerField()


class RankingsSerializer(ResultSerializer):
    relation = serializers.CharField()
    ranked_type = serializers.CharField()
    partner_type = serializers.CharField()
    total = serializers.IntegerField(help_text="Number of ranked entities.")
    results = RankSerializer(many=True)


class EntityRelationsSerializer(ResultSerializer):
    entity = EntityReferenceSerializer()
    total = serializers.IntegerField(help_text="Number of relations.")
    entities = serializers.IntegerField(help_text="Distinct related entities.")
    undated = serializers.IntegerField(allow_null=True, help_text=UNDATED_RELATIONS)
    group_by = serializers.CharField()
    results = RelationGroupSerializer(many=True)


class TypeSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()


class IncludedEntitySerializer(serializers.Serializer):
    relation_type = TypeSerializer()
    entity = EntityReferenceSerializer()


class IncludedSerializer(serializers.Serializer):
    total = serializers.IntegerField(help_text="Number of relations.")
    results = IncludedEntitySerializer(many=True)


class RelationSerializer(DatesSerializer):
    id = serializers.IntegerField()
    relation = serializers.CharField()
    relation_type = TypeSerializer(
        help_text="Named as seen from the entity whose relations are listed."
    )
    entity = EntityReferenceSerializer(help_text="The related entity.")
    included = IncludedSerializer(
        allow_null=True, help_text="Null without the parameter `include`."
    )


class EntityRelationsListSerializer(ResultSerializer):
    entity = EntityReferenceSerializer()
    total = serializers.IntegerField(help_text="Number of relations.")
    undated = serializers.IntegerField(allow_null=True, help_text=UNDATED_RELATIONS)
    offset = serializers.IntegerField()
    results = RelationSerializer(many=True)


class ListedEntitySerializer(EntityReferenceSerializer):
    included = IncludedSerializer(
        allow_null=True, help_text="Null without the parameter `include`."
    )


class ListSerializer(ResultSerializer):
    entity_type = serializers.CharField()
    total = serializers.IntegerField(help_text="Number of distinct entities.")
    undated = serializers.IntegerField(
        allow_null=True,
        help_text=(
            "Entities matching the other filters without the date that is filtered "
            "by; they are not part of the results."
        ),
    )
    offset = serializers.IntegerField()
    results = ListedEntitySerializer(many=True)


class FoundEntitySerializer(EntityReferenceSerializer):
    alternative_names = serializers.ListField(child=serializers.CharField())


class SearchSerializer(serializers.Serializer):
    total = serializers.IntegerField()
    offset = serializers.IntegerField()
    truncated = serializers.BooleanField()
    results = FoundEntitySerializer(many=True)


class AlternativeNameSerializer(serializers.Serializer):
    name = serializers.CharField()
    type = serializers.CharField(allow_null=True)


class EntityDetailsSerializer(EntityReferenceSerializer):
    gender = serializers.CharField(allow_null=True)
    professions = TypeSerializer(many=True)
    lat = serializers.FloatField(allow_null=True)
    lng = serializers.FloatField(allow_null=True)
    alternative_names = AlternativeNameSerializer(many=True)
    same_as = serializers.ListField(
        child=serializers.URLField(),
        help_text="Uris of the entity, e.g. GND, Wikidata.",
    )


class TermSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    name_reverse = serializers.CharField(allow_null=True)
    parent = ParentSerializer(allow_null=True)
    deprecated_use_inverse = serializers.IntegerField(
        allow_null=True,
        help_text="If set: use this type with source and target swapped instead.",
    )


class VocabularySerializer(serializers.Serializer):
    type = serializers.CharField()
    total = serializers.IntegerField()
    truncated = serializers.BooleanField()
    results = TermSerializer(many=True)
