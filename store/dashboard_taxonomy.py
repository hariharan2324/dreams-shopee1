"""Management of reusable catalogue records through the staff dashboard."""

import logging
from dataclasses import dataclass

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe

from .catalogue_edits import lock_catalogue, remove_unused_images
from .dashboard_auth import dashboard_required
from .dashboard_taxonomy_forms import CategoryForm, ColourForm, SizeForm, SubcategoryForm, TaxonomySearch
from .dashboard_views import dashboard_context
from .models import Category, Color, Size, Subcategory


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Taxonomy:
    key: str
    label: str
    singular: str
    form: type

    @property
    def model(self):
        return self.form._meta.model

    @property
    def list_route(self):
        return f"dashboard:{self.key}"

    @property
    def add_route(self):
        return f"{self.list_route}_add"

    @property
    def edit_route(self):
        return f"{self.list_route}_edit"

    @property
    def delete_route(self):
        return f"{self.list_route}_delete"

    def has_permission(self, user, operation):
        return user.has_perm(f"store.{operation}_{self.model._meta.model_name}")


TAXONOMIES = {
    taxonomy.key: taxonomy
    for taxonomy in (
        Taxonomy("categories", "Categories", "category", CategoryForm),
        Taxonomy("subcategories", "Subcategories", "subcategory", SubcategoryForm),
        Taxonomy("sizes", "Sizes", "size", SizeForm),
        Taxonomy("colours", "Colours", "colour", ColourForm),
    )
}


def _taxonomy(request, kind, operation):
    taxonomy = TAXONOMIES[kind]
    if not taxonomy.has_permission(request.user, operation):
        raise PermissionDenied
    return taxonomy


def _context(request, taxonomy):
    return {
        **dashboard_context("categories"),
        "taxonomy": taxonomy,
        "tabs": [tab for tab in TAXONOMIES.values() if tab.has_permission(request.user, "view")],
        "can_view": taxonomy.has_permission(request.user, "view"),
        "can_add": taxonomy.has_permission(request.user, "add"),
        "can_edit": taxonomy.has_permission(request.user, "change"),
        "can_delete": taxonomy.has_permission(request.user, "delete"),
    }


def _return_to_section(request, taxonomy):
    return redirect(taxonomy.list_route if taxonomy.has_permission(request.user, "view") else "dashboard:home")


def _annotated_records(taxonomy):
    queryset = taxonomy.model.objects.annotate(product_count=Count("products", distinct=True))
    if taxonomy.model is Category:
        return queryset.annotate(subcategory_count=Count("subcategories", distinct=True))
    if taxonomy.model is Subcategory:
        return queryset.select_related("category")
    return queryset.annotate(variant_count=Count("variants", distinct=True))


def _deletion_reason(record):
    if record.products.exists():
        return "This record is used by existing products and cannot be deleted."
    if isinstance(record, Category) and record.subcategories.exists():
        return "This category still has subcategories. Move or delete them first."
    if isinstance(record, (Size, Color)) and record.variants.exists():
        return "This option is used by product variants and cannot be deleted."
    return ""


@never_cache
@require_safe
@dashboard_required
def taxonomy_list(request, kind):
    taxonomy = _taxonomy(request, kind, "view")
    search = TaxonomySearch(request.GET)
    records = _annotated_records(taxonomy)
    if search.is_valid() and (query := search.cleaned_data["q"]):
        condition = Q(name__icontains=query)
        if taxonomy.model is Subcategory:
            condition |= Q(category__name__icontains=query)
        if taxonomy.model is Color:
            condition |= Q(hex_code__icontains=query)
        records = records.filter(condition)
    page = Paginator(records.order_by(*taxonomy.model._meta.ordering, "pk"), 20).get_page(request.GET.get("page"))
    return render(request, "dashboard/taxonomy/list.html", {
        **_context(request, taxonomy), "search": search, "record_page": page,
    })


def _save_taxonomy_form(form, record, previous_image, uploaded_images):
    image = record.image if isinstance(record, Category) else None
    is_upload = bool(image and not image._committed)
    try:
        form.save()
    finally:
        if is_upload and record.image._committed:
            uploaded_images.add(record.image.name)
    if previous_image and previous_image != record.image.name:
        transaction.on_commit(lambda: remove_unused_images(Category, [previous_image]), robust=True)


@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
@dashboard_required
def taxonomy_editor(request, kind, pk=None):
    taxonomy = _taxonomy(request, kind, "change" if pk is not None else "add")
    if request.method == "POST":
        uploaded_images = set()
        try:
            with transaction.atomic():
                lock_catalogue()
                record = get_object_or_404(taxonomy.model.objects.select_for_update(), pk=pk) if pk is not None else taxonomy.model()
                previous_image = record.image.name if taxonomy.model is Category else ""
                form = taxonomy.form(request.POST, request.FILES, instance=record)
                saved = form.is_valid()
                if saved:
                    _save_taxonomy_form(form, record, previous_image, uploaded_images)
            if saved:
                action = "updated" if pk is not None else "added"
                messages.success(request, f"{taxonomy.singular.capitalize()} {action}.")
                return _return_to_section(request, taxonomy)
        except (IntegrityError, OSError) as exc:
            remove_unused_images(Category, uploaded_images)
            logger.warning("Catalogue record save did not complete", exc_info=True)
            error = (
                "The photo could not be saved. Choose the file and try again."
                if isinstance(exc, OSError) else "This record conflicts with a recent change. Reload and try again."
            )
            form.add_error(None, error)
        except Exception:
            remove_unused_images(Category, uploaded_images)
            raise
    else:
        record = get_object_or_404(taxonomy.model, pk=pk) if pk is not None else taxonomy.model()
        previous_image = record.image.name if taxonomy.model is Category else ""
        form = taxonomy.form(instance=record)
    photo_url = Category._meta.get_field("image").storage.url(previous_image) if previous_image else ""
    return render(request, "dashboard/taxonomy/editor.html", {
        **_context(request, taxonomy), "form": form, "record": record, "editing": pk is not None,
        "photo_url": photo_url,
    }, status=400 if request.method == "POST" else 200)


@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
@dashboard_required
def taxonomy_delete(request, kind, pk):
    taxonomy = _taxonomy(request, kind, "delete")
    if request.method == "POST":
        try:
            with transaction.atomic():
                lock_catalogue()
                record = get_object_or_404(taxonomy.model.objects.select_for_update(), pk=pk)
                reason = _deletion_reason(record)
                if not reason:
                    previous_image = record.image.name if taxonomy.model is Category else ""
                    record.delete()
                    if previous_image:
                        transaction.on_commit(lambda: remove_unused_images(Category, [previous_image]), robust=True)
            if not reason:
                messages.success(request, f"{taxonomy.singular.capitalize()} deleted.")
                return _return_to_section(request, taxonomy)
        except IntegrityError:
            record = get_object_or_404(taxonomy.model, pk=pk)
            reason = _deletion_reason(record) or "This record is in use and cannot be deleted."
    else:
        record = get_object_or_404(taxonomy.model, pk=pk)
        reason = _deletion_reason(record)
    return render(request, "dashboard/taxonomy/delete.html", {
        **_context(request, taxonomy), "record": record, "reason": reason,
    }, status=409 if reason else 200)
