from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from statistics import median_low

from django.db import IntegrityError, connection, transaction
from django.test import Client, TransactionTestCase

from .importer import Rejected, import_csv
from .models import Claim
from .synthetic import FIELDS, generate


def csv(*rows):
    return StringIO(",".join(FIELDS) + "\n" + "\n".join(rows))


class ImportTests(TransactionTestCase):
    def test_generator_is_reproducible(self):
        self.assertEqual(generate(80).getvalue(), generate(80).getvalue())
        self.assertEqual(import_csv(generate(80)), 80)
        self.assertEqual(Claim.objects.get(pk="CL-000079").repeat_of, "CL-000078")

    def test_invalid_batch_is_atomic(self):
        response = self.client.post("/api/example/invalid")
        self.assertEqual(response.status_code, 422)
        self.assertEqual([e["line"] for e in response.json()["errors"]], [3, 4, 5])
        self.assertEqual(Claim.objects.count(), 0)

    def test_strict_synthetic_schema(self):
        for batch in [
            StringIO("name,day"),
            csv(),
            csv("CL-123456,MB-00001,PR-123,Office,2025-04-03,10,-1"),
            csv("CL-123456,invalid,PR-123,Office,2025-04-03,10,3"),
            csv("bad,missing"),
        ]:
            with self.assertRaises(Rejected):
                import_csv(batch)

    def test_median_boundary_and_overlapping_rules(self):
        rows = [
            f"CL-{i:06},MB-{i:05},PR-038,Office,2025-01-01,1000,{amount}"
            for i, amount in enumerate([100, 100, 100, 100, 300, 301])
        ]
        rows.append(rows[-1].replace("CL-000005", "CL-000006"))
        import_csv(csv(*rows))
        self.assertFalse(Claim.objects.get(pk="CL-000004").high)
        response = self.client.get("/api/overview").json()
        self.assertEqual(response["totals"]["high"], 2)
        self.assertEqual(response["totals"]["repeat"], 1)
        self.assertEqual(response["matches"], 2)
        self.assertEqual(self.client.get("/api/overview?rule=both").json()["matches"], 1)
        self.assertEqual(response["results"][1]["repeat_of"], "CL-000005")

    def test_new_batch_recalculates_previous_cohort(self):
        import_csv(csv("CL-100000,MB-00001,PR-009,Office,2025-01-01,99000,90000"))
        self.assertFalse(Claim.objects.get().high)
        import_csv(
            csv(*[f"CL-20000{i},MB-0000{i},PR-009,Office,2025-01-01,10000,7500" for i in range(3)])
        )
        self.assertTrue(Claim.objects.get(pk="CL-100000").high)

    def test_a_stable_median_does_not_rewrite_previous_claims(self):
        def versions():
            with connection.cursor() as cur:
                cur.execute("SELECT claim_id, xmin::text FROM claims_claim")
                return dict(cur.fetchall())

        import_csv(
            csv(
                "CL-700001,MB-00001,PR-001,Office,2025-04-03,1000,500",
                "CL-700002,MB-00002,PR-002,Therapy,2025-04-03,2000,700",
            )
        )
        before = versions()
        import_csv(csv("CL-700003,MB-00003,PR-002,Office,2025-04-04,800,500"))
        after = versions()
        self.assertEqual({k: after[k] for k in before}, before)
        impact = self.client.get("/api/overview").json()["batch"]["impact"]
        self.assertEqual(impact["checked"], 2)
        self.assertEqual(impact["updated"], 0)

    def test_earlier_original_relinks_an_existing_pair_and_receipt_survives_rejection(self):
        source = "MB-04787,PR-029,Office,2025-03-30,24331,17135"
        import_csv(csv("CL-025753," + source, "CL-025754," + source))
        response = self.client.post("/api/example/earlier")
        self.assertEqual(response.status_code, 200)
        impact = response.json()["impact"]
        self.assertEqual(
            impact,
            {
                "services": ["Office"],
                "checked": 3,
                "updated": 2,
                "entered": 1,
                "cleared": 0,
                "new_flags": 0,
            },
        )
        self.assertEqual(Claim.objects.filter(repeat_of="CL-000000").count(), 2)
        self.assertEqual(self.client.post("/api/example/earlier").status_code, 422)
        self.assertEqual(self.client.get("/api/overview").json()["batch"]["impact"], impact)

    def test_median_shift_counts_claims_leaving_review_once(self):
        def row(n, cents):
            return f"CL-{n:06},MB-{n:05},PR-001,Office,2025-01-01,1000,{cents}"

        import_csv(csv(row(1, 100), row(2, 400)))
        self.assertTrue(Claim.objects.get(pk="CL-000002").high)
        import_csv(csv(row(3, 500)))
        impact = self.client.get("/api/overview").json()["batch"]["impact"]
        self.assertEqual((impact["updated"], impact["entered"], impact["cleared"]), (2, 0, 1))
        self.assertFalse(Claim.objects.filter(high=True).exists())

    def test_incremental_results_match_an_independent_full_recalculation(self):
        import_csv(generate(900))
        self.assertEqual(self.client.post("/api/example/valid").status_code, 200)
        self.assertEqual(self.client.post("/api/example/earlier").status_code, 200)
        rows = list(Claim.objects.order_by("claim_id"))
        self.assertEqual(len(rows), 904)
        groups, originals = defaultdict(list), {}
        for row in rows:
            groups[row.service].append(row.allowed)
        medians = {k: median_low(v) for k, v in groups.items()}
        for row in rows:
            identity = (row.member, row.provider, row.service, row.day, row.allowed)
            self.assertEqual(row.median, medians[row.service])
            self.assertEqual(row.high, row.allowed > medians[row.service] * 3)
            self.assertEqual(row.repeat_of, originals.get(identity))
            originals.setdefault(identity, row.claim_id)

    def test_reimport_cannot_overwrite(self):
        self.assertEqual(self.client.post("/api/example/valid").json()["inserted"], 3)
        self.assertEqual(self.client.post("/api/example/valid").status_code, 422)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Claim.objects.update(allowed=99999999)
        self.assertEqual(Claim.objects.count(), 3)

    def test_page_revision_changes_only_on_committed_import(self):
        import_csv(generate(80))
        query = {"rule": "all", "service": "Office"}
        first = self.client.get("/api/overview", query).json()
        self.assertEqual(first["batch"]["rows"], 80)
        next_page = {**query, "page": 2, "revision": first["batch"]["revision"]}
        self.assertEqual(self.client.post("/api/example/invalid").status_code, 422)
        unchanged = self.client.get("/api/overview", next_page).json()
        self.assertEqual(unchanged["batch"], first["batch"])
        self.assertIsNone(unchanged["reset"])
        self.assertEqual(unchanged["page"], 2)
        self.assertEqual(self.client.post("/api/example/valid").status_code, 200)
        refreshed = self.client.get("/api/overview", next_page).json()
        self.assertEqual(refreshed["reset"], "import")
        self.assertEqual(refreshed["page"], 1)
        self.assertEqual(refreshed["batch"]["rows"], 3)
        self.assertNotEqual(refreshed["batch"]["revision"], next_page["revision"])
        self.assertEqual(refreshed["matches"], first["matches"] + 2)
        self.assertTrue(all(row["service"] == "Office" for row in refreshed["results"]))
        self.assertEqual(
            refreshed["results"], self.client.get("/api/overview", query).json()["results"]
        )

    def test_missing_page_returns_first_page_including_empty_results(self):
        import_csv(generate(5))
        for rule in ("all", "repeat"):
            data = self.client.get("/api/overview", {"rule": rule, "page": 99}).json()
            self.assertEqual(data["reset"], "range")
            self.assertEqual(data["page"], 1)
            self.assertEqual(len(data["results"]), data["matches"])

    def test_csrf_and_filter_boundaries(self):
        browser = Client(enforce_csrf_checks=True)
        self.assertEqual(browser.post("/api/example/valid").status_code, 403)
        csrf = browser.get("/api/overview").json()["csrf"]
        self.assertEqual(browser.post("/api/example/valid", HTTP_X_CSRFTOKEN=csrf).status_code, 200)
        for query in ("month=13", "rule=unknown", "page=-1", "provider=invalid", "service=other"):
            self.assertEqual(browser.get("/api/overview?" + query).status_code, 400)
        data = browser.get("/api/overview?provider=PR-038&month=5&rule=repeat").json()
        self.assertEqual(data["totals"]["count"], 2)
        self.assertEqual(data["matches"], 1)
        self.assertEqual(data["results"][0]["claim_id"], "CL-800002")

    def test_pagination_and_drilldown_sum_to_annual_total(self):
        import_csv(generate(400))
        first = self.client.get("/api/overview?rule=all").json()
        second = self.client.get("/api/overview?rule=all&page=2").json()
        self.assertFalse(
            {r["claim_id"] for r in first["results"]} & {r["claim_id"] for r in second["results"]}
        )
        self.assertEqual(sum(m["count"] for m in first["trend"]), 400)
        self.assertEqual(sum(m["flagged"] for m in first["breakdown"]), first["totals"]["flagged"])
        scoped = self.client.get("/api/overview?service=Office&month=1&rule=all").json()
        self.assertTrue(
            all(
                row["day"].startswith("2025-01") and row["service"] == "Office"
                for row in scoped["results"]
            )
        )

    def test_reader_sees_one_snapshot_when_an_import_commits_after_the_trend_query(self):
        import_csv(generate(30))

        def write():
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SET lock_timeout = '3s'")
                return import_csv(csv("CL-900001,MB-00001,PR-001,Office,2025-12-31,50000,40000"))
            finally:
                connection.close()

        inserted = False

        def after_trend(execute, sql, params, many, context):
            nonlocal inserted
            result = execute(sql, params, many, context)
            if not inserted and "EXTRACT(MONTH" in sql.upper():
                inserted = True
                with ThreadPoolExecutor(max_workers=1) as pool:
                    self.assertEqual(pool.submit(write).result(timeout=10), 1)
            return result

        with connection.execute_wrapper(after_trend):
            first = self.client.get("/api/overview?rule=all").json()
        self.assertTrue(inserted)
        self.assertEqual(sum(m["count"] for m in first["trend"]), 30)
        self.assertEqual(first["totals"]["count"], 30)
        self.assertEqual(sum(m["count"] for m in first["breakdown"]), 30)
        self.assertEqual(first["matches"], 30)
        self.assertNotIn("CL-900001", [row["claim_id"] for row in first["results"]])
        self.assertEqual(self.client.get("/api/overview?rule=all").json()["matches"], 31)
