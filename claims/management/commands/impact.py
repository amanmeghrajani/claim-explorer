"""Compare row versions and every rule result with the full-update plan."""

from io import StringIO

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from claims.importer import import_batch
from claims.synthetic import ADDITIONS, EARLIER, FIELDS


def versions(cursor):
    cursor.execute("SELECT claim_id, xmin::text FROM claims_claim")
    return dict(cursor.fetchall())


def compare(cursor, sample):
    before = versions(cursor)
    receipt = import_batch(StringIO(",".join(FIELDS) + "\n" + sample))
    after = versions(cursor)
    rewritten = sum(after[key] != xid for key, xid in before.items())
    # Recreate the full update on the same inputs, without copying any results.
    cursor.execute("""
        CREATE TEMP TABLE baseline ON COMMIT DROP AS
        SELECT claim_id, member, provider, day, service, allowed,
               NULL::integer AS median, NULL::boolean AS high, NULL::varchar AS repeat_of
        FROM claims_claim
    """)
    cursor.execute("""
        WITH cohorts AS (
            SELECT service, percentile_disc(0.5) WITHIN GROUP (ORDER BY allowed) AS mid
            FROM baseline GROUP BY service
        ), ranked AS (
            SELECT claim_id, first_value(claim_id) OVER (
                PARTITION BY member, provider, service, day, allowed ORDER BY claim_id
            ) AS original
            FROM baseline
        )
        UPDATE baseline AS c
        SET median = cohorts.mid,
            high = c.allowed > 3 * cohorts.mid,
            repeat_of = NULLIF(ranked.original, c.claim_id)
        FROM cohorts, ranked
        WHERE c.service = cohorts.service AND c.claim_id = ranked.claim_id
    """)
    full = cursor.rowcount
    cursor.execute("""
        SELECT count(*) FROM baseline b JOIN claims_claim c USING (claim_id)
        WHERE (c.median, c.high, c.repeat_of) IS NOT DISTINCT FROM (b.median, b.high, b.repeat_of)
    """)
    matching = cursor.fetchone()[0]
    cursor.execute("DROP TABLE baseline")
    if not (matching == full == len(after) == len(before) + receipt.rows):
        raise CommandError("The two plans produced different results")
    if rewritten != receipt.impact["updated"]:
        raise CommandError("The import receipt disagrees with PostgreSQL row versions")
    return full - receipt.rows, rewritten, matching


class Command(BaseCommand):
    help = "Count earlier rows rewritten by each plan on the synthetic cohort"

    @transaction.atomic
    def handle(self, *args, **options):
        with connection.cursor() as cursor:
            for name, sample, expected in [("Valid", ADDITIONS, 0), ("Earlier", EARLIER, 2)]:
                full, rewritten, matching = compare(cursor, sample)
                self.stdout.write(
                    f"{name} sample · earlier rows rewritten · full {full:,} · "
                    f"scoped {rewritten:,} · identical results for {matching:,} claims"
                )
                if rewritten != expected:
                    raise CommandError(f"Expected {expected} earlier row changes")
        transaction.set_rollback(True)
