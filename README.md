# Claim Explorer · Juniper

An interactive review of 36,000 **entirely synthetic** healthcare claims. Django imports and validates CSV rows in PostgreSQL. React and TypeScript connect the year view to individual rule matches.

[Watch the drill-down](docs/drilldown.mp4) · [Claim explanation](docs/review.png) · [Rejected batch](docs/validation.png) · [Mobile](docs/mobile.png)

![Juniper dashboard showing monthly review rates, service counts and individual claims](docs/overview.png)

## Run locally

Use macOS or Linux, Node 22.13+ with npm, Python 3.14 with venv, and PostgreSQL server tools. Run as a regular user with `pg_config` on PATH and `initdb` and `pg_ctl` in its reported bin directory.

```sh
npm run demo
```

Open [127.0.0.1:4313](http://127.0.0.1:4313). The launcher installs pinned packages, starts an isolated socket-only database, migrates it and imports a seeded 2025 cohort. Ctrl+C removes the database. To try a small CSV after setup, run `npm start -- --csv examples/cohort.csv`. Only use synthetic rows in the [example format](examples/cohort.csv), with integer cents and no free text.

## Two-minute walkthrough

- **0:00** Select **Both rules**. Of 1,115 high amounts and 455 possible repeats, 13 match both. The overview counts 1,557 distinct claims. Open a row to see the comparison and original claim ID.
- **0:30** Reset. Select **Mar**, then **Office** and **Possible repeat**. Inspect a claim and follow its provider to see the wider history. Use **Volume** to compare monthly denominators.
- **1:00** Reset and open **Import lab**. The invalid file includes one good row and three errors. None are committed. Import the valid file. Two of the three new claims need review.
- **1:30** Choose **Import earlier match**. Explain why [two earlier rows changed but only one entered review](docs/impact.png). Compare the SQL plans below.

## Data path

```mermaid
flowchart LR
  A[Seeded CSV or fixed examples] --> B[Django validation]
  B -->|reject entire batch| E[Row errors]
  B -->|COPY in transaction| C[(PostgreSQL)]
  C --> D[Rules for affected services]
  D -->|changed rows and batch receipt| C
  C --> F[Django aggregates and pages]
  F --> G[React charts and details]
```

[Rules](claims/importer.py) flag allowed cents **above three times** the full service cohort's discrete median and subsequent claim IDs with equal member, provider, date, service and allowed amount. Chart filters do not change those baselines. These are exploratory heuristics with false positives. Seeded spikes are intentional and have no clinical meaning.

### A reviewer and an importer

Start the demo in two tabs. In the first, select **Mar**, **Office** and **All claims**. Import the valid sample from the second tab. Click **Next page** in the first tab. It [returns to page one with the same filters](docs/cohort.png) and explains why. A rejected batch leaves pagination intact.

Each overview reads one PostgreSQL `REPEATABLE READ` snapshot. A [concurrency test](claims/tests.py) commits an import after the chart query and checks that the summary and detail rows still describe the same cohort. The transaction ends with the request. Pagination sends the last successful batch's revision so the API can detect a changed result set without keeping a transaction open between clicks. Any accepted import can change service medians, even for months outside the new data.

## Measure the effect of an import

Both rules group by service. The importer considers every month in the affected services and writes an earlier claim only when its median, high flag or repeat link changes. A changed link can leave a claim in review.

Run `npm run impact` after setup. [The comparison](claims/management/commands/impact.py) counts earlier PostgreSQL row versions using `xmin`, runs the full update on a temporary copy and checks every median, flag and link. It runs both samples in sequence, then rolls them back.

| Sample | Earlier rows rewritten by full update | By scoped update | Identical results |
| --- | ---: | ---: | ---: |
| Three new claims | 36,000 | 0 | 36,003 |
| Earlier match | 36,003 | 2 | 36,004 |

Open **Mar → Office → Possible repeat**. After the second import, `CL-025753` and `CL-025754` both point to `CL-000000`. Only the first of the two entered review. These counts measure row versions. Query timings are measured separately below.

## Reproduce the SQL lookup comparison

Run `npm run benchmark` after setup. [The command](claims/management/commands/benchmark.py) copies the cohort into one temporary table, analyzes it, warms each plan once, then records 11 `EXPLAIN (ANALYZE, BUFFERS)` runs per plan. The provider and quarter lookup must return the same 50 ordered rows.

| PostgreSQL 17.10, 36,000 rows | Median execution | Local block hits, final run |
| --- | ---: | ---: |
| Sequential scan and sort | 4.087 ms | 448 |
| Index on (provider, day DESC, claim_id) | 0.032 ms | 51 |

[Recorded query, plans and samples](docs/benchmark.json). Both final runs had zero local block reads. These figures exclude index creation, network and rendering. Planner choices and timings vary by machine. CI checks result equality without a timing threshold.

## Verification and limits

`npm test` checks imports, constraints, recalculation, CSRF and drill-downs on PostgreSQL. `npx playwright install chromium && npx playwright test` exercises the dashboard and axe checks. `npm run record` captures browser sessions.

Each batch serializes writers. A moving median can still require updating an entire service. Imports are capped at 50,000 rows per file and report up to 20 errors. The local server has no accounts or operational controls for real patient data.
