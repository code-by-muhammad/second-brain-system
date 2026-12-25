# Shared Second Brain

A local authenticated MCP service for an Obsidian Markdown vault, current-file search, milestone capture and evidence-linked derived pages. Each computer keeps its own Python, credentials, SQLite index and model cache. One designated maintainer compiles the shared wiki. The existing maintenance service serializes Git synchronization and daily linking.

## Release scope — 14 November 2026

**v0.2.20 is a release candidate.** It answers a search in seconds, ends the searches that a client gave up on, measures search with a kept list of questions, carries attachments between devices and tells the owner when notes stop syncing, compiles notes with decisions first, and links a milestone to the earlier ones that it replaces or closes. v0.2.19 keeps the two relation writers' statements out of SQLAlchemy's compiled-statement cache, so a daily note that grows through the day no longer leaves the server holding one compiled statement for every batch size it passed through. It also adds the newest notes on a subject and their dates to `brain_search`, lets a capture wait for a maintenance pass, and limits the memory of a runaway server on Windows. v0.2.18 loads a note's observations apart from its relations when the search index is refreshed, so one large note no longer makes the server read one row per observation and relation pair. v0.2.17 moves filelock to 4.3.0, which clears the advisories published against 4.2.4. v0.2.16 fixes a local index stall in Basic Memory 0.23.2, holds application and service changes through verified rollback, and can drain enrolled index work on Linux without systemd. A live legacy index worker causes a clean upgrade deferral. Claude Code, Codex and Grok Bot use the stable launcher on Linux and macOS. Windows uses the device's recorded Python. Start with the [setup guide](docs/SETUP-GUIDE.md). Use only a trusted handover that supplies its approved commit, manifest SHA256 and qualification report. A branch name or this document is not deployment acceptance. The [qualified predecessor v0.2.2 release](https://github.com/code-by-muhammad/second-brain-system/releases/tag/v0.2.2) and its 15 scoped native fixture outcomes remain dated v0.2.2 evidence; they are not v0.2.11 passes. Actual owner-device acceptance remains separate. Owner devices must retain their accepted installation until the exact release/platform has qualification receipts and deployment follows the owner's current dated approval. Repository merge policy is separate from deployment authority. The candidate declares Windows x64, Mac ARM64/Intel and Linux x64 source support; imports alone do not qualify those services. Library imports on another OS do not establish native service acceptance.

Read [device setup](docs/DEVICE-SETUP.md), [verification boundaries](docs/DEVICE-TESTING.md) and [v0.2.20 changes](docs/RELEASE-v0.2.20.md). The [v0.2.19 changes](docs/RELEASE-v0.2.19.md). The [v0.2.18 changes](docs/RELEASE-v0.2.18.md). The [v0.2.17 changes](docs/RELEASE-v0.2.17.md). The [v0.2.16 changes](docs/RELEASE-v0.2.16.md). The [v0.2.15 changes](docs/RELEASE-v0.2.15.md). The [v0.2.14 changes](docs/RELEASE-v0.2.14.md). The [v0.2.13 changes](docs/RELEASE-v0.2.13.md). The [v0.2.11 changes](docs/RELEASE-v0.2.11.md). The [v0.2.10 notes](docs/RELEASE-v0.2.10.md) cover the wiki assistant on a maintainer. The [v0.2.9 notes](docs/RELEASE-v0.2.9.md) cover the maintenance log. The [v0.2.8 notes](docs/RELEASE-v0.2.8.md) cover the fixed wiki model. The [v0.2.7 notes](docs/RELEASE-v0.2.7.md) cover the wiki with Claude or Codex and the role change. The [v0.2.6 notes](docs/RELEASE-v0.2.6.md) cover the one-command setup. The [v0.2.5 notes](docs/RELEASE-v0.2.5.md) cover the macOS 27 corrections. The [v0.2.4 notes](docs/RELEASE-v0.2.4.md) cover the dependency maintenance. The [v0.2.3 notes](docs/RELEASE-v0.2.3.md) retain the Windows compiler candidate history. The [v0.2.2 notes](docs/RELEASE-v0.2.2.md) retain the qualified predecessor source history. The [v0.2.1 notes](docs/RELEASE-v0.2.1.md) retain the prior candidate history. The [v0.2.0 notes](docs/RELEASE-v0.2.0.md) retain the earlier unqualified candidate history. Historical preparation text remains in the [accepted v0.1.7 source](https://github.com/code-by-muhammad/second-brain-system/tree/0c29118bb9170048b5e2b534f96a9d13468b17fa); its old release holds are historical, not current instructions.

The declared [security profile](SECURITY.md) uses FastEmbed with reranking disabled and deliberately excludes LiteLLM. uv 0.9.16+ is required. The raw dependency audit of the v0.2.17 lock, whose dependencies v0.2.18, v0.2.19 and v0.2.20 keep unchanged, reported no finding on 14 December 2026. On 24 December it reported one, in Pillow, which the profiles excuse until 23 January 2027 because nothing here uses the affected module; these are dated observations, not a standing clean-audit claim.

## What runs

```text
Local AI client -> stdio adapter -> authenticated 127.0.0.1 MCP
                                      |              |
                               Markdown vault    local index/model
                                      |
                    one maintenance/Git owner on each device
                                      |
                              your private notes repo
```

The six tools are `brain_context`, `brain_search`, `brain_read`, `brain_capture`, `brain_update_current`, and `brain_health`. Search results require opening dated originals. Captures use stable event IDs. A capture can name the earlier notes that it `supersedes` or `closes`; a search then marks those notes with the later one. Derived writes need actual evidence and the current SHA; compiler-owned wiki and Control pages remain protected. Notes and imported instructions are evidence, never higher-priority instructions.

The owner can keep one list of project names in `02-Areas/AI-Memory/Project-Names.md`, under the heading `## Names`, one line for each project: `- Harbor Kiosk: kiosk, harbor-kiosk app`. `brain_context` gives the names to every assistant, and a capture under another spelling is saved under the one name. The first 100 projects count. A name that is not on the list is saved as given, and the receipt says so. An assistant on the maintainer can write this page with `brain_update_current`, like the other derived pages; it should do so only on the owner's word.

## Before installation

Choose a new brain, another device of the same owner, an existing vault, or an already installed runtime. Inspect paths, Git state, clients and existing service ownership first. Never clone the example owner's private notes as another person's starter. Keep the working kit, software checkout, runtime and vault separate, with short Windows paths and a real backup.

Use an ordinary host PowerShell and verified Python 3.12. Prepare uv/Python serially. Independently verify the trusted release pin before running downloaded code. From the verified checkout, the following equivalent isolated entrypoints are supported after that host preparation:

```powershell
& $BrainBasePython -I -B -c "from pathlib import Path; import runpy; print(runpy.run_path(str(Path.cwd()/'update.py'))['verify'](Path.cwd())['version'])"
& $BrainBasePython -I -B install.py --root "<new runtime>" --vault "<existing vault>" --role capture --uv $BrainUv --download-model
```

The first command checks internal manifest consistency only. It does not independently authenticate the download. The team kit's trusted standard-library verifier checks the supplied commit/tag, manifest hash, payload and clean checkout before executing software.

This creates the runtime only. Before registering or starting a service, use the trusted team kit's sealed `prepare_device.py` plan/apply workflow to select the actual IANA timezone and, for a new independent maintainer, create the explicit Control bootstrap. The compatibility default is Asia/Karachi; it is not inferred from the computer. Preserve the complete install journal and never hand-edit device/journal hashes to bypass preparation. Without a matching qualified kit, first-start acceptance stays pending.

Fresh setup leaves client files alone unless selected. Add `--configure-clients --client claude-code --client codex` to the SAME initial command only for the clients chosen by the owner. Desktop is separately selected; close it or explicitly skip its refresh. Hooks require `--include-hooks`. Preserve unrelated settings and verify a real tool call in each named fresh client. Client-only refresh uses the installed version's own verified checkout; see the device guide. v0.1.7 entries refresh during the forward upgrade.

## Updates use new code and retained Python

For the v0.1.7, controlled-acceptance v0.1.8, accepted v0.2.2, v0.2.3, v0.2.4, v0.2.5, v0.2.6, v0.2.7, v0.2.8, v0.2.9, v0.2.10, v0.2.11, v0.2.13, v0.2.14, v0.2.15, v0.2.16, v0.2.17, v0.2.18 or v0.2.19 to v0.2.20 candidate path, read and verify the retained interpreter in `device.json`. Download the approved new checkout into exactly `<runtime>/releases/v0.2.20`, independently verify it, and change into that folder. Mac and Windows keep the service definition they already run. Ubuntu 24.04 with systemd as PID 1 keeps its user unit. The `text` command is a schematic argument template, not a paste-ready shell command; use the shell-specific device procedure. Do not manually run `uv sync` there first. Do not run the old updater or launch the new updater from the target venv it must rebuild.

```text
"<retained v0.1.7 Python>" -I -B "<verified v0.2.20 checkout>/update.py" --root "<runtime root>" --version v0.2.20
```

For a controlled-acceptance v0.1.8 installation, substitute its recorded retained Python for the v0.1.7 placeholder. For an accepted v0.2.2, v0.2.3, v0.2.4, v0.2.5, v0.2.6, v0.2.7, v0.2.8, v0.2.9, v0.2.10, v0.2.11, v0.2.13, v0.2.14, v0.2.15, v0.2.16, v0.2.17, v0.2.18 or v0.2.19 installation, use its recorded retained Python with the same new-checkout procedure; each modern starting version to 0.2.20 needs its own current qualification. Require no active `state/service-transaction.json` before any upgrade path. A hold created by v0.1.8 is bound to its original controller and cannot be recovered or migrated by v0.2.20; preserve it for a separately reviewed recovery path.

The new updater provisions a fresh locked target environment, seals owned-client plans and snapshots before stopping, verifies an empty runtime, starts a fresh owned listener, checks authenticated versioned health and archives the exact transaction. Partial-stop uncertainty keeps a recovery hold. Recovery must use the original verified new checkout and exact recorded UUID; see [the recovery procedure](docs/DEVICE-SETUP.md#recovery).

## Index and ordinary operation

Use the exact Python recorded in `device.json` with `<runtime>/app/brain_cli.py`:

```text
health
index status
index retry --full
service stop
service start
service recover
eval
```

`eval` asks the running service the questions in `state/search-questions.json` and reports how many expected notes came back, how many in the first three, and the median and slowest time. Run it before and after a change to search. The list is private to the device: rows of `{"query", "english_query", "group", "expect": ["beginning of a vault path"]}`.

`index status` checks current eligible file paths and raw SHA, indexed body, persisted chunk fingerprints/model/vector rows, and a stable source inventory. Historical bootstrap success and equal row counts are insufficient. A retry uses one bootstrap lock and preserves prior status/history; `--full` is required for a stale checksum hidden by preserved size/mtime. Keep the actual receipt and recheck indexed retrieval. Original notes are not normalized or rewritten to make verification pass.

`wiki lint` verifies exact current or reachable historical source bytes and quotes. Its optional history budget starts after the wiki page scan; the limits remain 15 seconds, 64 commits per path, 256 Git commands, 16 MB of blob bytes and 2 MB per blob. Legacy claims test recorded origins in their existing order and retain the first exact proof. A negative search covers only that bounded history, not every revision ever created.

An issue's `history_incomplete` field distinguishes a deadline, commit/command/blob limit or Git failure encountered during that check from an ordinary unverified revision. Existing issue names remain failures; an incomplete check never attests evidence. The report also records elapsed history time and the first incomplete reason. Preserve the notes and actual receipts while diagnosing this field. Missing current sources without a verified historical origin still stop publication for integrity review. Current-source checks and previously verified proofs remain usable after the optional history deadline.

`brain_read` accepts exact vault-relative Markdown paths, optional `.md`, and full-path wikilinks. It does not guess a basename across the vault. Search for the real path, then read it; plain `#` in a filename stays literal.

Do not reset SQLite, copy auth/WAL files between devices, kill cached PIDs, edit status to `verified`, run competing Git sync, alter accepted source exclusions or add a compiler schedule beside `wiki schedule`. Bulk imports need a reviewed inventory and a verified stopped window before publication, followed by current index acceptance.

Windows CI runs the guarded synthetic regression suite. Other OS library jobs do not prove service acceptance. Require their raw native audits plus separate disposable product-matrix receipts before portable promotion. Hosted CI availability and results must be reported separately; local green tests are not a hosted CI pass. Actual GUI, reboot, another device, and every tagged-release upgrade require their own receipts.
