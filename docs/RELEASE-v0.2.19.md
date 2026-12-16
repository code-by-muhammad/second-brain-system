# v0.2.19 release candidate

The two relation writers no longer leave a compiled statement behind for every batch size. Basic Memory 0.23.2 builds one INSERT for each number of relations it publishes and one UPDATE for each number of targets it resolves, 1 to 250, and SQLAlchemy keeps every statement shape it has compiled. A daily note that grows through the day passes through many sizes, so the server kept growing by about 12 MiB for each index pass of that note. On this PC one server process went from 197 MiB to 2,034 MiB in about 12 hours, almost all of it in minutes when an index pass started. Only the cache's entry limit bounds it, at an estimated 1.9 GiB.

v0.2.19 sends the statements of `RelationRepository.upsert_relation_generation` and `RelationRepository.apply_resolved_targets` without the compiled-statement cache. The SQL, its parameters and the transactions are unchanged. In a replay of 23 archived revisions of a real daily note, memory growth after warm-up went from 19.1 MiB to 2.0 MiB per pass with the same final rows. Compiling each time costs a few milliseconds per batch: 249 ms against 215 ms median for repeated 247-relation writes in a microbenchmark.

The change is installed with the v0.2.18 loader patch, in the index worker, the reconcile repair and the server. It is bound to the pinned package version and the reviewed source of both writers; either both are replaced or neither is. If the source differs, the index worker refuses with `relation_writes_not_reviewed`, and the server still starts and writes `MEMORY GUARD OFF: search refresh patch refused: relation_writes_not_reviewed` to stderr.

Basic Memory stays pinned to **0.23.2** and no dependency changes. See the [v0.2.18 changes](RELEASE-v0.2.18.md).

## Upgrade

Place the verified, locally tagged checkout at `<runtime>/releases/v0.2.19` and run the same procedure as for v0.2.18. [Setup guide](SETUP-GUIDE.md#5-updating-a-device-that-already-runs-second-brain)

An installed v0.2.16, v0.2.17 or v0.2.18 app qualifies through its own retained, verified checkout. The sealed predecessor catalog still lists v0.2.14 and v0.2.15 builds only, so keep that release folder in place until the upgrade has finished.

## Limits

- The v0.2.18 limits still apply: relations repeat once per pending refresh marker, observations come back in id order, and running `bm` or `basic-memory` directly uses the unpatched library.
- This release has no per-process memory limit, no restart back-off and no `memory_guard` health field.
- Other memory in the server, such as the Python allocator and the embedding model, is not changed. Its long-run ceiling has not been measured.

## Not verified

- No hosted lane upgrades a v0.2.16, v0.2.17 or v0.2.18 device to this candidate. The hosted upgrade lanes still start from the older predecessors.
- Server memory with this release on owner devices. The regression suite checks on the pinned library and a real SQLite file that the writers add no statement per batch size and write the same rows; device acceptance is separate.
