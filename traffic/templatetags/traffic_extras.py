from django import template

register = template.Library()


@register.simple_tag(takes_context=True)
def url_replace(context, **kwargs):
    """Current query string with some parameters replaced (used by pagination links)."""
    q = context["request"].GET.copy()
    for k, v in kwargs.items():
        q[k] = v
    return q.urlencode()


@register.filter
def get_item(d, key):
    try:
        return d.get(key, 0)
    except AttributeError:
        return 0


@register.filter
def pct(value):
    try:
        return f"{float(value) * 100:.0f}%"
    except (TypeError, ValueError):
        return "-"


@register.filter
def badge(status):
    return {"online": "success", "completed": "success", "confirmed": "danger", "verified": "success", "running": "info",
            "processing": "info", "queued": "secondary", "connecting": "warning", "reconnecting": "warning",
            "review": "warning", "unverified": "secondary", "corrected": "info", "dismissed": "secondary",
            "rejected": "secondary", "failed": "danger", "error": "danger", "offline": "secondary",
            "cancelled": "warning", "uploaded": "secondary"}.get(status, "secondary")
