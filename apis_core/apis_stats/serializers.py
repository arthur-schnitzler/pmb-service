"""Query parameters and responses of the stats endpoints.

The help texts end up in the OpenAPI schema and are what an MCP client knows
about the parameters.
"""

from rest_framework import serializers

from apis_core.apis_entities.models import Person
from apis_core.apis_stats.queries import DATE_PARTS, ENTITIES, UNKNOWN, VOCABULARIES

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


class SubtypeParams(LimitParams):
    include_subtypes = serializers.BooleanField(
        default=True,
        help_text="Whether types given as filter include all of their subtypes.",
    )


class CountsParams(SubtypeParams):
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


class EntityRelationsParams(SubtypeParams):
    group_by = serializers.ChoiceField(
        choices=["relation_type", "related_type", "related_kind"],
        default="relation_type",
        help_text=(
            "`related_kind` groups by the kind of the related place, event, ..., e.g. "
            "'Filmvorführung'. Subtypes are separate groups, see `parent`."
        ),
    )
    related_type = serializers.ChoiceField(
        required=False,
        choices=list(ENTITIES),
        help_text="Only relations to entities of this type.",
    )
    relation_type = type_field("Type of the relation.")
    related_kind = type_field("Kind of the related entities.")
    year_from = year("First year (inclusive) of the start date of the relation.")
    year_to = year("Last year (inclusive) of the start date of the relation.")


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


# --- responses ---------------------------------------------------------------


class ParentSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()


class EntityReferenceSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    type = serializers.CharField()
    label = serializers.CharField()
    url = serializers.URLField()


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
    group_by = serializers.CharField()
    results = RelationGroupSerializer(many=True)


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
