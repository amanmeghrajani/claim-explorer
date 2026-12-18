import uuid

from django.db import models
from django.db.models import F, Q

SERVICES = ("Office", "Imaging", "Laboratory", "Therapy", "Pharmacy")


class ImportBatch(models.Model):
    # A new UUID also distinguishes two fresh demo databases with the same row count.
    revision = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    rows = models.PositiveIntegerField()
    imported_at = models.DateTimeField(auto_now_add=True)
    # Receipts predating impact measurement have no historical counts to report.
    impact = models.JSONField(null=True, editable=False)


class Claim(models.Model):
    claim_id = models.CharField(max_length=9, primary_key=True)
    member = models.CharField(max_length=8)
    provider = models.CharField(max_length=6)
    service = models.CharField(max_length=12)
    day = models.DateField()
    billed = models.IntegerField()
    allowed = models.IntegerField()
    median = models.IntegerField(default=0)
    high = models.BooleanField(default=False)
    repeat_of = models.CharField(max_length=9, null=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(allowed__gte=0) & Q(allowed__lte=F("billed")), name="allowed_bounds"
            ),
            models.CheckConstraint(condition=Q(service__in=SERVICES), name="service_catalog"),
        ]
        indexes = [models.Index(fields=["provider", "-day", "claim_id"], name="provider_by_day")]
