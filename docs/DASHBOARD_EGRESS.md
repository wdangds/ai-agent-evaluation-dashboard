# Dashboard egress investigation and recovery

On 2026-12-05 the user reported **7.35 GB / 5 GB database egress** in Supabase.
Read-only PostgreSQL size/count queries identified a large avoidable read path.
The exact share of the billing-period total cannot be attributed without Supabase's
time-series usage breakdown. Query statistics include pipeline and administrative
reads as well as website reads; they are supporting evidence, not billing meters.

## Findings

The website previously refreshed three snapshots every minute **per browser tab**,
without a shared data cache. Each catalog refresh called the full preview-store
reader, even though the website displayed at most 50 file outcomes per dataset.

| Existing read | Measured JSON text size |
| --- | ---: |
| Latest complete content-profile report | 15,524,942 bytes |
| Preferred exact-version entries | 12,370,601 bytes |
| All historical discovery entries | 3,738,411 bytes |
| Latest complete discovery report | 583,835 bytes |

The latest content report's entries were fetched again to verify the same report.
The total content-profile read therefore exceeded **40 MB per refresh**, before
catalog/model reads. Large fields included file outcomes (7.15 MB), duplicate file
manifests (6.34 MB), and unsupported-file inventories (0.92 MB). These are legitimate
sealed pipeline evidence but unsuitable for repeated website-wide reads.

Five tabs left open during earlier agent verification were closed to stop their
polling. The live `/healthz` endpoint also returned HTTP 502 during the investigation;
because it performs no SQL and PostgreSQL remained readable, that observation alone
does **not** establish that a Supabase quota restriction caused the web-process failure.
Repeated large responses can create web-process memory pressure, but that remains an
inference without Render's process logs.

## Implemented fix

- `src/dashboard/repository.py` contains **display-only** SQL reads. It selects one
  historical catalog record per immutable artifact using window functions, and reads
  preview metadata/metrics plus the first 50 file outcomes inside PostgreSQL.
- Whole-dataset row/file denominators remain unchanged. Scanned/excluded/unsupported
  file counts are calculated in SQL across the complete stored record. The profile
  explicitly labels a shortened file list; metrics still describe their recorded scope.
- Successful older exact-version evidence remains preferred over later failures.
  Both evidence timestamps and latest-attempt status remain visible.
- `SnapshotCache` shares one snapshot across visitors and both Gunicorn threads.
  A lock prevents concurrent misses. Ordinary refresh clicks respect the cache.
- At most hourly per worker, a small query checks publication IDs. Unchanged IDs
  avoid reading snapshots entirely. With no visitors there are no background queries.
  Failures back off for five minutes, retain last successful real evidence, and show
  an explicit saved-evidence warning. A degraded profile/evaluation read cannot erase
  an intact catalog cache.
- Browser polling is every 15 minutes. A content revision prevents unchanged stores
  being retransmitted and re-rendered. Filters and charts operate on cached browser data.
- An atomic disk cache survives worker restarts when the filesystem is retained.
  Render's ephemeral disk can disappear on restart/redeploy, so a compressed, real
  public display snapshot also ships with the code as an outage seed. Private URIs,
  credentials, raw examples, prompts, gold answers and generated model outputs are absent.

The exported complete display snapshot is **3,332,921 bytes uncompressed / 515,461
bytes compressed**: 859 catalog versions, 311 content-profile entries and 3 real scored
measurements. These are display JSON sizes, not a measurement of PostgreSQL wire bytes.
Unchanged warm requests execute **zero SQL**; unchanged hourly checks retrieve only
scalar publication IDs and schema names. Publication IDs assume the existing append-only,
transactional pipeline contract; do not mutate old reports in place.

## Operation and verification

No database migration, indexes, writer changes, GitHub dataset-workflow changes or
provider migration are required. Keep Render at **one Gunicorn worker** as configured;
multiple workers/instances each have a separate memory cache and can each refresh.
Optional `DASHBOARD_CACHE_SECONDS` defaults to 3600 (minimum 60), and
`DASHBOARD_CACHE_PATH` defaults to `.cache/dashboard/snapshot.json`.

To deliberately update the reviewed release seed from real public database evidence:

```bash
.venv/bin/python scripts/export_dashboard_snapshot.py
```

This command is read-only against PostgreSQL. It requires every display section to be
available, verifies publication IDs did not change during export, and rejects private
paths/database URIs. Review and publish the resulting gzip as part of a code release.
The seed is not used by dataset pipelines, verification, or scoring.

`tests/test_dashboard_egress.py` covers concurrent visitors, unchanged publications,
disk recovery, failure backoff, partial outages, SQL-side file limits, retained history,
accurate full-file denominators, and real Dash refresh responses without repeat SQL or
unchanged browser-store transfers. The PostgreSQL JSON-path projection was also run
against the hosted database; local SQLite checks alone cannot validate that dialect.

The code cannot subtract previously recorded egress or remove a provider-imposed
restriction. Check the Supabase Usage page after deployment: the cumulative counter
will remain high, while its **new usage rate** should fall. If the provider is restricting
reads, the site can show the shipped snapshot, with its retrieval time, until access
returns. Do not enable a paid upgrade automatically.

Supabase counts query results leaving its database/pooler as egress:
[official egress documentation](https://supabase.com/docs/guides/platform/manage-your-usage/egress).
Prisma **Postgres hosting** advertises unlimited database transfer, but still limits
free operations and storage; Prisma ORM by itself does not change Supabase billing:
[official pricing](https://www.prisma.io/pricing). The provided private Prisma URI is
retained unused; switching providers before fixing repeated reads would preserve the
inefficient access pattern.
