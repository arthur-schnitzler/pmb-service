import importlib

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.contenttypes.models import ContentType
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.template.loader import select_template
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.views import View
from django.views.generic import DeleteView
from django_tables2 import RequestConfig

from apis_core.apis_entities.detail_views import RELATIONS_PREVIEW_LIMIT
from apis_core.apis_entities.models import AbstractEntity, TempEntityClass
from apis_core.apis_labels.models import Label
from apis_core.apis_metainfo.birth_death import ASK_HUMAN, resolve_person
from apis_core.apis_metainfo.errors import MergeUndoError
from apis_core.apis_metainfo.models import MergeLog, get_merge_undo_days
from apis_core.apis_relations.models import AbstractRelation
from apis_core.apis_relations.tables import LabelTableEdit, get_generic_relations_table

from .forms import MergeForm, get_entities_form


@method_decorator(login_required, name="dispatch")
class GenericEntitiesEditView(View):
    def get(self, request, *args, **kwargs):
        entity = kwargs["entity"]
        pk = kwargs["pk"]
        entity_model = AbstractEntity.get_entity_class_of_name(entity)
        instance = get_object_or_404(entity_model, pk=pk)
        relations = AbstractRelation.get_relation_classes_of_entity_name(
            entity_name=entity
        )
        side_bar = []
        for rel in relations:
            match = [
                rel.get_related_entity_classa().__name__.lower(),
                rel.get_related_entity_classb().__name__.lower(),
            ]
            prefix = f"{match[0].title()[:2]}{match[1].title()[:2]}-"
            title_card = ""
            rel_type = match[1] if match[0] == entity.lower() else match[0]
            if match[0] == match[1]:
                title_card = entity.title()
                dict_1 = {"related_" + entity.lower() + "a": instance}
                dict_2 = {"related_" + entity.lower() + "b": instance}
                objects = rel.objects.filter(Q(**dict_1) | Q(**dict_2))
                link_to_relations = f"{rel.get_listview_url()}?source_target={pk}"
            else:
                link_to_relations = f"{rel.get_listview_url()}?source_target={pk}"
                if match[0].lower() == entity.lower():
                    title_card = match[1].title()
                else:
                    title_card = match[0].title()
                dict_1 = {"related_" + entity.lower(): instance}
                objects = rel.objects.filter(**dict_1)
            object_count = objects.count()
            objects = objects.order_by("-created", "-id")[:RELATIONS_PREVIEW_LIMIT]
            show_more = object_count > RELATIONS_PREVIEW_LIMIT
            table = get_generic_relations_table(
                relation_class=rel,
                entity_instance=instance,
                detail=False,
                disable_sort=True,
            )
            tb_object = table(data=objects, prefix=prefix)
            tb_object_open = request.GET.get(prefix + "page", None)
            RequestConfig(
                request, paginate={"per_page": RELATIONS_PREVIEW_LIMIT}
            ).configure(tb_object)
            side_bar.append(
                (
                    title_card,
                    tb_object,
                    "".join([x.title() for x in match]),
                    tb_object_open,
                    link_to_relations,
                    rel_type,
                    show_more,
                    object_count,
                )
            )
        form = get_entities_form(entity.title())
        form = form(instance=instance)
        form_merge_with = MergeForm(entity, ent_merge_pk=pk)
        object_labels = Label.objects.filter(temp_entity=instance)
        tb_label = LabelTableEdit(data=object_labels, prefix=entity.title()[:2] + "L-")
        tb_label_open = request.GET.get("PL-page", None)
        side_bar.append(("Label", tb_label, "PersonLabel", tb_label_open))
        RequestConfig(request, paginate={"per_page": 10}).configure(tb_label)
        template = select_template(
            [
                "apis_entities/edit_view.html",
            ]
        )
        context = {
            "entity_type": entity,
            "form": form,
            "form_merge_with": form_merge_with,
            "merge_undo_days": get_merge_undo_days(),
            "undoable_merges": [
                x
                for x in MergeLog.objects.filter(
                    target_pk=instance.pk, undone_at__isnull=True
                ).select_related("user")
                if x.can_undo
            ],
            "instance": instance,
            "right_card": side_bar,
            "relations_preview_limit": RELATIONS_PREVIEW_LIMIT,
        }
        return HttpResponse(template.render(request=request, context=context))

    def post(self, request, *args, **kwargs):
        entity = kwargs["entity"]
        pk = kwargs["pk"]
        entity_model = AbstractEntity.get_entity_class_of_name(entity)
        instance = get_object_or_404(entity_model, pk=pk)
        form = get_entities_form(entity.title())
        form = form(request.POST, instance=instance)
        if form.is_valid():
            form.save()
            return redirect(
                reverse(
                    "apis:apis_entities:generic_entities_edit_view",
                    kwargs={"pk": pk, "entity": entity},
                )
            )
        else:
            template = select_template(
                [
                    f"apis_entities/{entity}_create_generic.html",
                    "apis_entities/create_view.html",
                ]
            )
            context = {
                "form": form,
                "entity_type": entity,
                "instance": instance,
            }
            if entity.lower() != "place":
                return TemplateResponse(request, template, context=context)
            return HttpResponse(template.render(request=request, context=context))


@method_decorator(login_required, name="dispatch")
class GenericEntitiesCreateView(View):
    def get(self, request, *args, **kwargs):
        entity = kwargs["entity"]
        form = get_entities_form(entity.title())
        form = form()
        template = select_template(
            [
                f"apis_entities/{entity}_create_generic.html",
                "apis_entities/create_view.html",
            ]
        )
        return HttpResponse(
            template.render(
                request=request,
                context={
                    "entity_type": entity,
                    "form": form,
                },
            )
        )

    def post(self, request, *args, **kwargs):
        entity = kwargs["entity"]
        form = get_entities_form(entity.title())
        form = form(request.POST)
        if form.is_valid():
            entity_2 = form.save()
            return redirect(
                reverse(
                    "apis:apis_entities:generic_entities_detail_view",
                    kwargs={"pk": entity_2.pk, "entity": entity},
                )
            )
        else:
            permissions = {
                "create": request.user.has_perm(f"apis_entities.add_{entity}")
            }
            template = select_template(
                [
                    f"apis_entities/{entity}_create_generic.html",
                    "apis_entities/create_view.html",
                ]
            )
            return HttpResponse(
                template.render(
                    request=request,
                    context={
                        "permissions": permissions,
                        "form": form,
                    },
                )
            )


@method_decorator(login_required, name="dispatch")
class GenericEntitiesDeleteView(DeleteView):
    model = importlib.import_module("apis_core.apis_metainfo.models").TempEntityClass
    template_name = "apis_entities/confirm_delete.html"

    def dispatch(self, request, *args, **kwargs):
        entity = kwargs["entity"]
        self.success_url = reverse(f"apis_core:apis_entities:{entity}_list_view")
        return super().dispatch(request, *args, **kwargs)


@method_decorator(login_required, name="dispatch")
class MergeEntitiesView(View):
    def post(self, request, *args, **kwargs):
        entity = kwargs["entity"]
        ent_merge_pk = kwargs.get("ent_merge_pk", False)
        form = MergeForm(entity, request.POST, ent_merge_pk=ent_merge_pk)
        if form.is_valid():
            target_id = form.data["entity"]
            if ent_merge_pk and int(target_id) < int(ent_merge_pk):
                target = TempEntityClass.objects.get(id=target_id)
                entity_model_class = ContentType.objects.get(
                    app_label="apis_entities", model__iexact=entity
                ).model_class()
                target_obj = entity_model_class.objects.get(id=target.id)
                target_obj.merge_with(int(ent_merge_pk), user=request.user)
                if entity.lower() == "person":
                    for row in resolve_person(target_obj, apply=False):
                        if row["action"] == ASK_HUMAN:
                            messages.warning(
                                request,
                                f"Mehrere Orte für „{row['kind']}“ "
                                f"({row['reason']}), bitte von Hand bereinigen: "
                                f"{row['relations']}",
                            )
                return redirect(
                    reverse(
                        "apis:apis_entities:generic_entities_edit_view",
                        kwargs={"pk": target.pk, "entity": entity},
                    )
                )
            else:
                return redirect(
                    reverse(
                        "apis:apis_entities:generic_entities_edit_view",
                        kwargs={"pk": ent_merge_pk, "entity": entity},
                    )
                )
        else:
            return redirect(
                reverse(
                    "apis:apis_entities:generic_entities_edit_view",
                    kwargs={"pk": ent_merge_pk, "entity": entity},
                )
            )


@method_decorator(login_required, name="dispatch")
class UndoMergeView(View):
    """Undo a merge recorded in a ``MergeLog`` (POST only)."""

    def post(self, request, *args, **kwargs):
        log = get_object_or_404(MergeLog, pk=kwargs["pk"])
        try:
            warnings = log.undo(user=request.user)
        except MergeUndoError as e:
            messages.error(request, str(e))
            return redirect(
                reverse(
                    "apis:apis_entities:generic_entities_edit_view",
                    kwargs={"pk": log.target_pk, "entity": log.source_model},
                )
            )
        messages.success(
            request,
            f"Die Zusammenführung wurde rückgängig gemacht: {log.source_name} "
            f"hat wieder die ID {log.source_pk}.",
        )
        for warning in warnings:
            messages.warning(request, warning)
        return redirect(
            reverse(
                "apis:apis_entities:generic_entities_edit_view",
                kwargs={"pk": log.source_pk, "entity": log.source_model},
            )
        )
