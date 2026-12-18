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
    return import_batch(file).rows


def import_batch(file):
    try:
        rows = validate(file)
    except csv.Error as error:
        raise Rejected([{"line": 0, "reason": "Malformed CSV"}]) from error
    with transaction.atomic(), connection.cursor() as cursor:
        # Serialize batches because new claims can change previous medians and links.
        ids = [r["claim_id"] for r in rows]
        services = sorted({r["service"] for r in rows})
        cursor.execute("LOCK TABLE claims_claim IN SHARE ROW EXCLUSIVE MODE")
        cursor.execute(
            "SELECT 1 FROM claims_claim WHERE claim_id = ANY(%s) LIMIT 1",
            [ids],
        )
        if cursor.fetchone():
            raise Rejected([{"line": 0, "reason": "Claim ID already imported"}])
        with cursor.copy(
            "COPY claims_claim (claim_id,member,provider,service,day,billed,allowed,median,high) FROM STDIN"
        ) as stream:
            for row in rows:
                stream.write_row([*(row[field] for field in FIELDS), 0, False])
        impact = recalculate(cursor, services, ids)
        return ImportBatch.objects.create(rows=len(rows), impact=impact)


def recalculate(cursor, services, ids):
    # Both rule keys include service. Consider *all* claims in affected services,
    # including older months, but avoid creating new row versions when nothing changed.
    cursor.execute(
        """
        WITH scoped AS (
            SELECT claim_id, member, provider, service, day, allowed, high, repeat_of
            FROM claims_claim WHERE service = ANY(%s)
        ), medians AS (
            SELECT service, percentile_disc(0.5) WITHIN GROUP (ORDER BY allowed) AS mid
            FROM scoped GROUP BY service
        ), rules AS (
            SELECT claim_id, mid, allowed > 3 * mid AS is_high,
                   high OR repeat_of IS NOT NULL AS was_flagged,
                   NULLIF(min(claim_id) OVER (
                       PARTITION BY member, provider, service, day, allowed
                   ), claim_id) AS original
            FROM scoped JOIN medians USING (service)
        ), changed AS (
            UPDATE claims_claim AS c
            SET median = r.mid, high = r.is_high, repeat_of = r.original
            FROM rules AS r
            WHERE c.claim_id = r.claim_id
              AND (c.median, c.high, c.repeat_of)
                  IS DISTINCT FROM (r.mid, r.is_high, r.original)
            RETURNING c.claim_id, r.was_flagged, c.high OR c.repeat_of IS NOT NULL AS flagged
        )
        SELECT (SELECT count(*) FROM scoped),
               count(*) FILTER (WHERE incoming.id IS NULL),
               count(*) FILTER (WHERE incoming.id IS NULL AND NOT was_flagged AND flagged),
               count(*) FILTER (WHERE incoming.id IS NULL AND was_flagged AND NOT flagged),
               count(*) FILTER (WHERE incoming.id IS NOT NULL AND flagged)
        FROM changed LEFT JOIN unnest(%s::varchar[]) AS incoming(id) ON id = claim_id
        """,
        [services, ids],
    )
    checked, updated, entered, cleared, new_flags = cursor.fetchone()
    return {
        "services": services,
        "checked": checked,
        "updated": updated,
        "entered": entered,
        "cleared": cleared,
        "new_flags": new_flags,
    }
