import re
from io import StringIO

from django.db import connection, transaction
from django.db.models import Count, Q, Sum
from django.db.models.functions import ExtractMonth
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.views.decorators.http import require_GET, require_POST

from .importer import Rejected, import_csv
from .models import SERVICES, Claim, ImportBatch
from .synthetic import FIELDS

FLAG = Q(high=True) | Q(repeat_of__isnull=False)
FILTERS = {
    "review": FLAG,
    "high": Q(high=True),
    "repeat": Q(repeat_of__isnull=False),
    "both": Q(high=True, repeat_of__isnull=False),
    "all": Q(),
}
ADDITIONS = """CL-800001,MB-09001,PR-038,Office,2025-05-09,82500,72000
CL-800002,MB-09001,PR-038,Office,2025-05-09,82500,72000
CL-800003,MB-09002,PR-021,Imaging,2025-06-23,52000,49000
"""
ERRORS = """CL-800004,MB-09001,PR-038,Office,2025-04-09,10000,9000
CL-800005,MB-09002,PR-038,Office,2025-02-31,83000,72000
CL-800006,MB-09003,PR-038,Office,2025-06-08,18000,22000
CL-800007,MB-09004,PR-038,Other,2025-06-08,28000,22000
"""


@require_GET
@transaction.atomic
def overview(request):
    params = request.GET
    service, provider = params.get("service", ""), params.get("provider", "")
    rule = params.get("rule", "review")
    if (service and service not in SERVICES) or rule not in FILTERS:
        return JsonResponse({"error": "Invalid filter"}, status=400)
    if provider and not re.fullmatch(r"PR-[0-9]{3}", provider):
        return JsonResponse({"error": "Invalid provider"}, status=400)
    try:
        month, page = int(params.get("month", 0)), int(params.get("page", 1))
        if not (0 <= month <= 12 and 1 <= page <= 100000):
            raise ValueError
    except ValueError:
        return JsonResponse({"error": "Invalid month or page"}, status=400)
    # READ COMMITTED can show the old chart and new totals in one response.
    # Hold a single MVCC snapshot only for this request, never across page clicks.
    with connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
    batch = ImportBatch.objects.order_by("-pk").values("revision", "rows", "imported_at").first()
    revision = str(batch["revision"]) if batch else "empty"
    previous = params.get("revision")
    base = Claim.objects.all()
    if provider:
        base = base.filter(provider=provider)
    cohort = base.filter(service=service) if service else base

    def summarize(items, column):
        return list(
            items.values(column)
            .annotate(count=Count("pk"), flagged=Count("pk", filter=FLAG), allowed=Sum("allowed"))
            .order_by(column)
        )

    trend = summarize(cohort.annotate(month=ExtractMonth("day")), "month")
    if month:
        base = base.filter(day__month=month)
        cohort = cohort.filter(day__month=month)
    breakdown = summarize(base, "service")
    totals = cohort.aggregate(
        count=Count("pk"),
        flagged=Count("pk", filter=FLAG),
        high=Count("pk", filter=FILTERS["high"]),
        repeat=Count("pk", filter=FILTERS["repeat"]),
        allowed=Sum("allowed", default=0),
    )
    selection = cohort.filter(FILTERS[rule]).order_by("-day", "claim_id")
    matches = selection.count()
    reset = None
    if previous and previous != revision:
        reset = "import"
    elif page > 1 and (page - 1) * 8 >= matches:
        reset = "range"
    if reset:
        page = 1
    offset = (page - 1) * 8
    return JsonResponse(
        dict(
            trend=trend,
            breakdown=breakdown,
            totals=totals,
            results=list(selection.values()[offset : offset + 8]),
            matches=matches,
            page=page,
            reset=reset,
            batch=batch,
            csrf=get_token(request),
            services=SERVICES,
        )
    )


@require_POST
def example(request, kind):
    # Only packaged, synthetic examples are accepted over HTTP.
    if kind not in ("valid", "invalid"):
        return JsonResponse({"error": "Unknown sample"}, status=404)
    csv = ",".join(FIELDS) + "\n" + (ADDITIONS if kind == "valid" else ERRORS)
    try:
        return JsonResponse({"inserted": import_csv(StringIO(csv)), "errors": []})
    except Rejected as error:
        return JsonResponse({"inserted": 0, "errors": error.errors}, status=422)
