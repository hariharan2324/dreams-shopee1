"""Rules that gate customer actions.

Registered customers verify their email before entering checkout.
"""


def can_place_order(user):
    """A customer may order only once their email address is verified."""
    return bool(user.is_authenticated and user.email_verified)
