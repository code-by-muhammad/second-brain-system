# v0.2.19 release candidate

The two relation writers no longer leave a compiled statement behind for every batch size. Basic Memory 0.23.2 builds one INSERT for each number of relations it publishes and one UPDATE for each number of targets it resolves, 1 to 250, and SQLAlchemy keeps every statement shape it has compiled. A daily note that grows through the day passes through many sizes, so the server kept growing by about 12 MiB for each index pass of that note. On this PC one server process went from 197 MiB to 2,034 MiB in about 12 hours, almost all of it in minutes when an index pass started. Only the cache's entry limit bounds it, at an estimated 1.9 GiB.

v0.2.19 sends the statements of `RelationRepository.upsert_relation_generation` and `RelationRepository.apply_resolved_targets` without the compiled-statement cache. The SQL, its parameters and the transactions are unchanged. In a replay of 23 archived revisions of a real daily note, memory growth after warm-up went from 19.1 MiB to 2.0 MiB per pass with the same final rows. Compiling each time costs a few milliseconds per batch: 249 ms against 215 ms median for repeated 247-relation writes in a microbenchmark.

The change is installed with the v0.2.18 loader patch, in the index worker, the reconcile repair and the server. It is bound to the pinned package version and the reviewed source of both writers; either both are replaced or neither is. If the source differs, the index worker refuses with `relation_writes_not_reviewed`, and the server still starts and writes `MEMORY GUARD OFF: search refresh patch refused: relation_writes_not_reviewed` to stderr.

Basic Memory stays pinned to **0.23.2** and no dependency changes. See the [v0.2.18 changes](RELEASE-v0.2.18.md).

## A question about the present reaches the newest note

`brain_search` ranked by wording only. A subject with hundreds of notes answered from the best worded one, often weeks old, and results carried no written date. The file scan that was meant to catch new notes read the vault in folder order and stopped at 10 seconds or 10,000 files, so it also cost most of the time of a search.

- The scan reads up to 3,000 files: the index hits, for their dates, then the most recently changed files, newest first. The limits stay 10 seconds and 64 MiB, checked before each file. The index still covers every note, and the scan no longer changes which index hits fill `limit` or their order.
- Up to six notes are added on top of `limit`: up to five of the newest on the subject, and the best worded note the scan found that the index did not return, because it may not have it yet. Daily notes, the pages under `Maps/` and wiki pages are never among them.
- Each result has a `date`: what the note's `captured_at`, `updated_at` or `date` says. It is read from a plain line such as `date: 2026-12-24` or `date: 2026-12-24T14:30:00+05:00`. It is `null` when the front matter has no such line with a past date, when the note is not read because a limit is reached, it is larger than 2 MB or it is kept only in the cloud, and for wiki pages, which only say when they were compiled. A file time is never shown as a date.

On a copy of a real index with 11,672 notes, 12 questions about current state found the newest note 11 times instead of 4. Ten further questions found it 10 times; they were used once to choose between two matching rules, so they are not an independent test. Four of five questions about an old fact still found it in `results`, against five before. A search usually took 6 to 11 seconds instead of 12 to 16.

## A capture waits for the maintenance pass

`brain_capture` and `brain_update_current` wait up to 100 seconds for the writer lock instead of 20. A maintenance pass held it for 56 to 89 seconds, and a capture that gave up was lost.

## A runaway server is stopped

On Windows each service process may commit at most 4 GiB; past that, an allocation fails in that process instead of the PC running out of memory. On every platform a server that keeps ending early is started again after a growing wait, up to 15 minutes. `brain_health` shows the limit, and whether the index patch is active, under `memory_guard`.

## Pillow advisory

GHSA-rr9w-vmjp-9cg9, published on 22 December 2026, affects Pillow up to 13.0.0, the newest release. It concerns only `PIL.ImageMath`, which nothing here uses, so the profiles carry one exception until 23 January 2027. See the [security profile](../SECURITY.md#one-advisory-exception-until-23-january-2027).

## Upgrade

Place the verified, locally tagged checkout at `<runtime>/releases/v0.2.19` and run the same procedure as for v0.2.18. [Setup guide](SETUP-GUIDE.md#5-updating-a-device-that-already-runs-second-brain)

An installed v0.2.16, v0.2.17 or v0.2.18 app qualifies through its own retained, verified checkout. The sealed predecessor catalog still lists v0.2.14 and v0.2.15 builds only, so keep that release folder in place until the upgrade has finished.

## Limits

- Listing the files may take half of the 10 seconds. On a disk that needs longer, the scan reads only the files listed so far and can miss the newest; 11,678 notes took 0.2 seconds on this PC.
- The newest notes come from the most recently changed files. On a device that has just cloned the notes, all files are equally new and the scan may miss them; the index does not.
- An older note that only the previous file scan ranked can now sit in `fresh_file_matches` and not in `results`.
- "On the subject" is judged by shared words. It can miss a newest note that names the subject differently, or add up to five newer notes that share only its commoner words, such as other invoices or other pull requests. They never replace an index hit. Short words in English letters and numbers are matched strictly, so that `cat` does not bring up `education`: a word of up to four letters, or five that end in a single `s`, as a whole word, with or without that `s`, with some common endings or in a name such as `AcmeHQ`, and a number below 100 or a recent year usually only after the word before it in the question. The scan can therefore miss a note that writes it another way, such as `webapp` for `app`, `shipment` for `ship`, `QAed` for `QA` or `1080p` for `1080`. It uses the first 40 words of a question that can name a subject. Read the note before you rely on it. A query in another language or script still needs `english_query`.
- Daily notes, the pages under `Maps/` and wiki pages are never added on top of `limit`. Search still finds them.
- The dates come from a line reader, not a full YAML reader. A line that starts with `date:` inside a bracketed or quoted value over several lines is read as the note's date.
- As before, the scan skips names that start with a dot and linked folders, but not folders with the Windows hidden attribute.
- The v0.2.18 limits still apply: relations repeat once per pending refresh marker, observations come back in id order, and running `bm` or `basic-memory` directly uses the unpatched library.
- The memory limit applies on Windows only.
- Other memory in the server, such as the Python allocator and the embedding model, is not changed. Its long-run ceiling has not been measured.

## Not verified

- No hosted lane upgrades a v0.2.16, v0.2.17 or v0.2.18 device to this candidate. The hosted upgrade lanes still start from the older predecessors.
- Server memory with this release on owner devices. The regression suite checks on the pinned library and a real SQLite file that the writers add no statement per batch size and write the same rows; device acceptance is separate.
