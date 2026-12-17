import csv
import re
from datetime import date

from django.db import connection, transaction

from .models import SERVICES, ImportBatch
from .synthetic import FIELDS

RULES = {"claim_id": r"CL-[0-9]{6}", "member": r"MB-[0-9]{5}", "provider": r"PR-[0-9]{3}"}


class Rejected(ValueError):
    def __init__(self, errors):
        self.errors = errors
        super().__init__(str(errors))


def validate(file):
    rows, seen, errors = [], set(), []
    reader = csv.DictReader(file, strict=True)
    if tuple(reader.fieldnames or ()) != FIELDS:
        raise Rejected([{"line": 1, "reason": "Unexpected columns or column order"}])
    for line, row in enumerate(reader, start=2):
        try:
            if len(rows) >= 50000:
                raise ValueError("Batch limit is 50,000 records")
            if None in row or None in row.values():
                raise ValueError("Missing or extra field")
            for field, pattern in RULES.items():
                if not re.fullmatch(pattern, row[field]):
                    raise ValueError(f"Invalid synthetic {field} code")
            if row["claim_id"] in seen:
                raise ValueError("Repeated claim ID in this file")
            if row["service"] not in SERVICES:
                raise ValueError("Unknown service")
            try:
                day = date.fromisoformat(row["day"])
                if day.isoformat() != row["day"] or day.year != 2025:
                    raise ValueError
            except ValueError:
                raise ValueError("Expected a valid 2025 date") from None
            for field in ("billed", "allowed"):
                if not re.fullmatch(r"[0-9]{1,8}", row[field]):
                    raise ValueError(f"Expected non-negative {field} cents")
                row[field] = int(row[field])
            if row["allowed"] > row["billed"]:
                raise ValueError("Allowed amount exceeds billed amount")
            seen.add(row["claim_id"])
            rows.append({**row, "day": day})
        except ValueError as error:
            errors.append({"line": line, "reason": str(error)})
            if len(errors) == 20:
                break
    if errors or not rows:
        raise Rejected(errors or [{"line": 1, "reason": "Empty batch"}])
    return rows


def import_csv(file):
    try:
        rows = validate(file)
    except csv.Error as error:
        raise Rejected([{"line": 0, "reason": "Malformed CSV"}]) from error
    with transaction.atomic(), connection.cursor() as cursor:
        # Serialize batches because every new cohort can change previous medians.
        cursor.execute("LOCK TABLE claims_claim IN SHARE ROW EXCLUSIVE MODE")
        cursor.execute(
            "SELECT 1 FROM claims_claim WHERE claim_id = ANY(%s) LIMIT 1",
            [[r["claim_id"] for r in rows]],
        )
        if cursor.fetchone():
            raise Rejected([{"line": 0, "reason": "Claim ID already imported"}])
        with cursor.copy(
            "COPY claims_claim (claim_id,member,provider,service,day,billed,allowed,median,high) FROM STDIN"
        ) as stream:
            for row in rows:
                stream.write_row([*(row[field] for field in FIELDS), 0, False])
        cursor.execute("""
            WITH cohorts AS (
                SELECT service, percentile_disc(0.5) WITHIN GROUP (ORDER BY allowed) AS mid
                FROM claims_claim GROUP BY service
            ), ranked AS (
                SELECT claim_id, first_value(claim_id) OVER (
                    PARTITION BY member,provider,service,day,allowed ORDER BY claim_id
                ) AS original
                FROM claims_claim
            )
            UPDATE claims_claim AS c
            SET median = cohorts.mid,
                high = c.allowed > 3 * cohorts.mid,
                repeat_of = NULLIF(ranked.original, c.claim_id)
            FROM cohorts, ranked
            WHERE c.service = cohorts.service AND c.claim_id = ranked.claim_id
        """)
        # The receipt and the recalculated flags become visible at the same commit.
        ImportBatch.objects.create(rows=len(rows))
    return len(rows)
