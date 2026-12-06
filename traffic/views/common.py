from datetime import date, datetime

from django.core.paginator import Paginator


def paginate(request, qs, per_page=25):
    page = Paginator(qs, per_page).get_page(request.GET.get("page"))
    return page


def parse_date(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date() if value else None
    except ValueError:
        return None


def date_range(request):
    return parse_date(request.GET.get("from")), parse_date(request.GET.get("to"))


def to_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def safe_redirect(request, default_name, **kwargs):
    """Redirect to POSTed 'next' only if it points at this site (prevents open redirects)."""
    from django.shortcuts import redirect
    from django.utils.http import url_has_allowed_host_and_scheme
    nxt = request.POST.get("next")
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}):
        return redirect(nxt)
    return redirect(default_name, **kwargs)
