"""Compare two plans over identical values. Do not touch application indexes."""

import json
import statistics
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import connection, transaction

QUERY = """SELECT claim_id, day, provider, service, allowed
FROM bench_claims
WHERE provider = 'PR-038' AND day >= DATE '2025-04-01' AND day < DATE '2025-07-01'
ORDER BY day DESC, claim_id LIMIT 50"""


def measure(cursor):
    cursor.execute(QUERY)
    rows = cursor.fetchall()
    times = []
    for _ in range(11):
        cursor.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + QUERY)
        data = cursor.fetchone()[0]
        result = (json.loads(data) if isinstance(data, str) else data)[0]
        times.append(result["Execution Time"])
    root = result["Plan"]

    def describe(node):
        return [node["Node Type"]] + [
            op for child in node.get("Plans", []) for op in describe(child)
        ]

    return rows, {
        "plan": describe(root),
        "execution_ms": times,
        "median_ms": statistics.median(times),
        "last_run_local_block_hits": root["Local Hit Blocks"],
        "last_run_local_block_reads": root["Local Read Blocks"],
    }


class Command(BaseCommand):
    help = "Measure warm lookup plans on one temporary table"

    def add_arguments(self, parser):
        parser.add_argument("--report", type=Path)

    @transaction.atomic
    def handle(self, *args, **options):
        with connection.cursor() as cursor:
            cursor.execute(
                "CREATE TEMP TABLE bench_claims ON COMMIT DROP AS SELECT * FROM claims_claim ORDER BY claim_id"
            )
            cursor.execute("ANALYZE bench_claims")
            cursor.execute("SELECT count(*),current_setting('server_version') FROM bench_claims")
            size, version = cursor.fetchone()
            baseline, before = measure(cursor)
            index = "CREATE INDEX bench_provider_day ON bench_claims (provider, day DESC, claim_id)"
            cursor.execute(index)
            answer, after = measure(cursor)
            if baseline != answer or len(answer) != 50:
                raise RuntimeError("Lookup results were different or undersized")
            report = dict(
                postgres=version.split()[0],
                rows=size,
                matches=len(answer),
                sql=QUERY,
                index=index,
                baseline=before,
                indexed=after,
            )
        output = json.dumps(report, indent=2)
        self.stdout.write(output)
        if options["report"]:
            options["report"].write_text(output + "\n", encoding="utf-8")
