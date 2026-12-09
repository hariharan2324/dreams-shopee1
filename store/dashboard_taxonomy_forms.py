from django import forms
from django.core.exceptions import ValidationError
from django.utils.text import slugify

from .catalogue_edits import IMAGE_ACCEPT, validate_image_upload
from .dashboard_product_forms import ColourChoiceForm, SizeChoiceForm
from .models import Category, Subcategory


class UniqueName:
    def name_scope(self):
        return self._meta.model.objects.all()

    def clean_name(self):
        name = self.cleaned_data["name"]
        if self.name_scope().filter(name__iexact=name).exclude(pk=self.instance.pk).exists():
            raise ValidationError("This name is already in use.")
        return name


def available_slug(scope, name, default):
    base = slugify(name)[:125] or default
    slug = base
    suffix = 2
    while scope.filter(slug=slug).exists():
        slug = f"{base}-{suffix}"
        suffix += 1
    return slug


class CategoryPhotoInput(forms.ClearableFileInput):
    template_name = "dashboard/taxonomy/photo_input.html"


class CategoryForm(UniqueName, forms.ModelForm):
    class Meta:
        model = Category
        fields = ("name", "description", "image")
        labels = {"image": "Homepage photo"}
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
            "image": CategoryPhotoInput(attrs={"accept": IMAGE_ACCEPT, "data-taxonomy-image": ""}),
        }

    def clean_image(self):
        return validate_image_upload(self.cleaned_data["image"])

    def clean(self):
        cleaned = super().clean()
        if not self.instance.pk and cleaned.get("name"):
            self.instance.slug = available_slug(self.name_scope(), cleaned["name"], "category")
        return cleaned


class SubcategoryForm(UniqueName, forms.ModelForm):
    class Meta:
        model = Subcategory
        fields = ("category", "name", "description")
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}

    def name_scope(self):
        return Subcategory.objects.filter(category=self.cleaned_data.get("category"))

    def clean(self):
        cleaned = super().clean()
        category = cleaned.get("category")
        if category is None:
            return cleaned
        if not self.instance.pk and cleaned.get("name"):
            self.instance.slug = available_slug(self.name_scope(), cleaned["name"], "subcategory")
        elif self.instance.pk and category.pk != self.instance.category_id:
            if self.instance.products.exists():
                self.add_error("category", "This subcategory belongs to existing products and cannot be moved.")
            elif self.name_scope().filter(slug=self.instance.slug).exists():
                self.add_error("category", "A subcategory in this category already uses that link.")
        return cleaned


class SizeForm(UniqueName, SizeChoiceForm):
    class Meta(SizeChoiceForm.Meta):
        fields = ("name", "sort_order")
        labels = {"sort_order": "Display order"}
        help_texts = {"sort_order": "Lower numbers appear first in the storefront."}


class ColourForm(UniqueName, ColourChoiceForm):
    class Meta(ColourChoiceForm.Meta):
        labels = {"hex_code": "Swatch code"}
        help_texts = {"hex_code": "Optional. Use the picker or enter a code such as #66224d."}
        widgets = {"hex_code": forms.TextInput(attrs={"data-swatch-code": ""})}


class TaxonomySearch(forms.Form):
    q = forms.CharField(required=False, max_length=120, label="Search by name")
