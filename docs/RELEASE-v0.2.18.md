# v0.2.18 release candidate

The search-refresh loader no longer joins a note's observations to its relations. Basic Memory 0.23.2 loads both in one joined query, so it returns one row per observation and relation pair: a note with 735 observations and 1,463 relations came back as 1,075,305 rows, and the server grew by gigabytes. v0.2.18 loads the observations in a second select-in query, so the two counts add instead of multiplying. Both statements run inside one savepoint and read the same snapshot.

The patch is installed in every process that runs the loader: the index worker, the reconcile repair and the server. It is bound to the pinned package version and the reviewed loader source. If either differs, the patch is refused, the server still starts, and it writes `MEMORY GUARD OFF: search refresh patch refused: <reason>` to stderr.

Basic Memory stays pinned to **0.23.2** and no dependency changes; filelock stays at v0.2.17's 4.3.0. See the [v0.2.17 changes](RELEASE-v0.2.17.md).

## Upgrade

Place the verified, locally tagged checkout at `<runtime>/releases/v0.2.18` and run the same procedure as for v0.2.17. [Setup guide](SETUP-GUIDE.md#5-updating-a-device-that-already-runs-second-brain)

An installed v0.2.16 or v0.2.17 app qualifies through its own retained, verified checkout. The sealed predecessor catalog still lists v0.2.14 and v0.2.15 builds only, so keep that release folder in place until the upgrade has finished.

## Limits

- Relations still repeat once per pending refresh marker. Upstream's first statement joins the note's pending markers to its relations; this release only removes observations from that product.
- Observations come back in id order. Upstream returns the same order with the shipped schema's index but does not guarantee it.
- Running `bm` or `basic-memory` directly, outside the managed service, uses the unpatched loader.
- This release has no per-process memory limit, no restart back-off and no `memory_guard` health field.
- A slower, separate growth from the SQL statement cache is not addressed.

## Not verified

- No hosted lane upgrades a v0.2.16 or v0.2.17 device to this candidate. The hosted upgrade lanes still start from the older predecessors.
- Server memory with this release on owner devices. The regression suite runs both loaders on the pinned library against a real SQLite file and checks the row counts; device acceptance is separate.
