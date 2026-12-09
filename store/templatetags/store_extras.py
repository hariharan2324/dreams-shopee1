from django import template

register = template.Library()


@register.filter
def inr(value):
    """Format a number as Indian Rupees, e.g. 5999 -> ₹5,999."""
    try:
        number = int(round(float(value)))
    except (TypeError, ValueError):
        return value

    digits = str(abs(number))
    if len(digits) > 3:
        last_three = digits[-3:]
        rest = digits[:-3]
        groups = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        formatted = ",".join(groups) + "," + last_three
    else:
        formatted = digits
    return f"₹{'-' if number < 0 else ''}{formatted}"


@register.filter
def get_item(mapping, key):
    """Look up a key in a dict from a template."""
    if hasattr(mapping, "get"):
        return mapping.get(key)
    return None
