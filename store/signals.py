"""Shopping and catalogue integrity hooks."""

from django.contrib.auth.signals import user_logged_in
from django.db.models import ProtectedError
from django.db.models.signals import pre_delete
from django.dispatch import receiver

from . import shopping
from .models import Color, Size


@receiver(user_logged_in)
def merge_guest_shopping(sender, request, user, **kwargs):
    if request is not None:
        shopping.merge_guest_into_account(request, user)


@receiver(pre_delete, sender=Size)
@receiver(pre_delete, sender=Color)
def protect_product_options(sender, instance, using, **kwargs):
    # Django's implicit many-to-many links would otherwise be silently removed.
    products = instance.products.using(using)
    if products.exists():
        raise ProtectedError("This option is used by existing products.", products)
