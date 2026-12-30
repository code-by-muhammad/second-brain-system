# v0.2.21 release candidate

An update keeps what you wrote, health shows what is true now, and the repository has the documents that a new reader looks for. Basic Memory stays pinned to **0.23.2** and no dependency changes. See the [v0.2.20 changes](RELEASE-v0.2.20.md).

## An update keeps your own text

The update to v0.2.20 replaced the whole `second-brain` skill of an assistant with the text of the release. On one computer that skill had a description, two sections and a note that belonged to that assistant only, and they were gone. A backup had them.

Setup and updates now treat a skill like the rules files:

- Only the text between the two `SECOND-BRAIN` markers is written. Your own description, sections and notes around it stay.
- That text is written only while it is one that a release installed, or while it is empty. `setup_runtime.py` knows the SHA256 of each of them, from v0.1.0 on. A block that somebody edited is kept, setup prints `Left alone: ... The instruction block was edited here`, and the check gives a WARN.
- An old skill without markers is replaced only when it is, word for word, one that a release installed. Any other skill without markers is kept as it is, and setup says how to move your lines. In a rules file, setup adds the block below your text.
- A byte order mark and Windows line ends in these files stay.
- When one of the two Claude Code hooks was removed, setup leaves it out. Before, the next setup put it back.

The check after a setup says which case it is: an old block that needs a refresh is a FAIL, in the rules and in the skill, and an edited block a WARN. Without both hooks the line is a FAIL, unless you ran the check with `--no-hooks`. When only the hook that tells a new session about the notes is missing, or when `disableAllHooks` is set, it is a WARN; the reminder at the end of a turn is a choice, so without it the line is a PASS. An empty or doubled block is a FAIL, and so is a skill without a name and a description: Codex requires both.

## The reminder at the end of a turn comes when there is something to save

The `Stop` hook asked for a milestone after every turn in which Claude Code had used any tool, also when it had only read files. It now asks only after work that left something behind: a file edited with the editing tools, an updated summary page, or a commit, merge, push, pull request, issue or release from the command line. It uses `additionalContext`, so Claude Code no longer shows it as an error of a hook.

Checked with Claude Code 2.1.353: after a written file the turn went on once and then ended; after a turn that only listed a folder nothing was asked.

## Health shows the last index check

`brain_health` said `not checked` about the search index and, beside it, how the very first index run ended, even weeks later. The background check writes its result every quarter of an hour; health now shows it under `current_index_coverage`, with the time and the reason. A result that is older than three hours, or whose index is gone, is shown only as `last_check`. When that check says `verified`, the outcome of an older first run is no longer shown.

## The index check finishes on a slow or busy computer

The service compares the index with the notes every quarter of an hour and repairs what differs. On a Windows PC with 12,760 notes that check ended at its time limit of 120 seconds in each of the four passes that were watched, so nothing was repaired, and nobody saw it because health did not show it. The same check started by hand took 12 seconds.

The check opened every note twice, and up to six times when it had something to repair. Each time it waited about 9 milliseconds for one file to open. The disk answered in less than one, while the antivirus of Windows used one to three processor cores the whole time and looks at every file that a program opens; the check runs at a low priority besides.

The check now remembers the size, the times and the SHA256 of every note and opens only those that changed. An edit that kept the size and put the old time back is found as well: NTFS, APFS and the Linux file systems also keep the time of the last change, and copy and sync programs normally do not set that one back. Some volumes do not keep that time, and on Windows a program that writes through mapped memory does not move it. So each pass also reads again the 48th part of the notes that was not read for longest, so every note within about half a day in which the computer runs; after 30 seconds it starts no further one. When the time runs out, the next pass goes on where this one stopped. The memory carries its own SHA256 and the version of the software; a damaged one, or one of another release, is not used. On that PC, with the priority of the service, the first pass was tried three times: it took 55 and 100 seconds, and once it ran out of time and the next one ended after 31. Every later pass took 8 seconds.

`brain_cli.py index status` still reads every note.

## A status file that another program reads

Windows refuses to replace a file while another program reads it. The maintenance pass and the index check now try up to four times to write their status file. Before, a pass that met a health call at that moment ended with an error.

## Documents

The README is short and leads to the guides. New are a [changelog](../CHANGELOG.md), a [reference](REFERENCE.md) with all commands and private files, a [contributing guide](../CONTRIBUTING.md) and a private way to [report a vulnerability](../SECURITY.md#report-a-vulnerability). A test checks that every link between the documents leads somewhere.

## Upgrade

Place the verified, locally tagged checkout at `<runtime>/releases/v0.2.21` and run the same procedure as for v0.2.20. [Setup guide](SETUP-GUIDE.md#5-updating-a-device-that-already-runs-second-brain)

If an earlier update replaced a skill that you had changed, put your text back before this update, outside the two markers.

## Limits

- A skill that carries the block of a release keeps its description and the lines around the block for ever, also when a later release changes them.
- The hook reads the names of the tools and the command text. A file that a script, a shell command or a subagent changes, without one of the Git or GitHub commands above, brings no reminder. A command that only quotes `git push` brings one.
- The Pillow exception still ends on 23 January 2027.
