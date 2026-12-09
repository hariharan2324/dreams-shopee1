"""Delivery address rules, shared by the account page and checkout.

Saved addresses belong to an account. A guest's checkout address is never written
to the database: it stays in the session for that visit, as a plain dict built
from the same validated form.
"""

from .models import Address, User

# Session key holding the address chosen for the current checkout.
SESSION_KEY = "checkout_address"


def lock_account(user):
    """Serialize address writes for one account inside a transaction."""
    User.objects.select_for_update().get(pk=user.pk)


# ---------------------------------------------------------------------------
# Account addresses
# ---------------------------------------------------------------------------

def saved_addresses(user):
    """Every address on this account, default first, or none for a guest."""
    if not user.is_authenticated:
        return Address.objects.none()
    return user.addresses.all()


def get_address(user, pk):
    """One of this account's addresses, or ``None`` — never another's."""
    if not user.is_authenticated:
        return None
    try:
        pk = int(pk)
    except (TypeError, ValueError):
        return None
    if 0 < pk < 2**63:
        return user.addresses.filter(pk=pk).first()
    return None


def save_address(user, form):
    """Store a validated address, making the first one the default."""
    address = form.save(commit=False)
    address.user = user
    if address.pk is None and not user.addresses.exists():
        address.is_default = True
    address.save()
    return address


def set_default(address):
    """Make ``address`` the only default on the account."""
    if not address.is_default:
        address.is_default = True
        address.save(update_fields=["is_default", "updated_at"])


def delete_address(user, address):
    """Remove an address, promoting the oldest remaining one if it was default."""
    was_default = address.is_default
    address.delete()
    if was_default:
        replacement = user.addresses.order_by("created_at", "id").first()
        if replacement is not None:
            set_default(replacement)


# ---------------------------------------------------------------------------
# Checkout choice (saved address or a temporary one)
# ---------------------------------------------------------------------------

def remember_choice(request, address=None, fields=None):
    """Remember the address chosen for this checkout."""
    if address is not None:
        request.session[SESSION_KEY] = {"type": "saved", "id": address.pk}
    else:
        request.session[SESSION_KEY] = {"type": "temporary", "fields": fields or {}}


def temporary_fields(request):
    """The temporary delivery address for this session, if any."""
    choice = request.session.get(SESSION_KEY) or {}
    if choice.get("type") == "temporary":
        return choice.get("fields") or {}
    return {}


def checkout_context(request):
    """Saved addresses and the currently chosen one, ready for the template."""
    saved = list(saved_addresses(request.user))
    choice = request.session.get(SESSION_KEY) or {}
    selected = None

    if saved and choice.get("type") != "temporary":
        selected = next(
            (address for address in saved if address.pk == choice.get("id")),
            saved[0],
        )

    return {
        "saved_addresses": saved,
        "address_values": temporary_fields(request),
        "address_choice": str(selected.pk) if selected is not None else "new",
    }
