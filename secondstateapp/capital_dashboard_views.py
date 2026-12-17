import hashlib

from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import RequestDataTooBig
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST, require_safe

from .capital_dashboard import save_uploaded_workbook, saved_workbook_info
from .capital_dashboard_supreme import build_dashboard
from . import capital_snapshot


@never_cache
@staff_member_required
def capital_dashboard(request):
    if capital_snapshot.location().is_file():
        return _books(request)
    return _legacy(request)


@require_safe
def _books(request):
    data = capital_snapshot.read()
    response = render(request, "capital/books.html", {"books": data})
    response["Referrer-Policy"] = "no-referrer"
    response["X-Robots-Tag"] = "noindex, nofollow"
    response["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
    )
    return response


@never_cache
@csrf_exempt  # No cookie-based authority. Each body requires an independent signature.
@require_POST
def capital_sync(request):
    if request.content_type != "application/json":
        return HttpResponse(status=415)
    signature = request.headers.get("X-Capital-Signature", "")
    if len(signature) != 128:
        return HttpResponse(status=403)
    try:
        body = request.body
        capital_snapshot.accept(body, signature)
    except (RequestDataTooBig, OverflowError):
        return HttpResponse(status=413)
    except PermissionError:
        return HttpResponse(status=403)
    except FileExistsError:
        return HttpResponse(status=409)
    except (ValueError, KeyError, TypeError):
        return HttpResponse(status=400)
    return JsonResponse({"sha256": hashlib.sha256(body).hexdigest()})


def _legacy(request):
    # Keep the saved workbook accessible during rollout and on unsynced installations.
    dashboard = None
    error = None
    saved_message = None

    if request.method == "POST" and request.FILES.get("workbook"):
        try:
            saved_path = save_uploaded_workbook(request.FILES["workbook"])
            saved_message = "Saved SUPREME workbook to private storage and refreshed the dashboard."
            dashboard = build_dashboard(workbook_path=saved_path)
        except Exception as exc:
            error = str(exc)
    else:
        try:
            dashboard = build_dashboard()
        except Exception as exc:
            error = str(exc)

    return render(
        request,
        "capital/dashboard_supreme.html",
        {
            "dashboard": dashboard,
            "error": error,
            "saved_message": saved_message,
            "saved_workbook": saved_workbook_info(),
        },
    )
