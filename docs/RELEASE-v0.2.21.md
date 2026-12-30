# v0.2.21 release candidate

An update keeps what you wrote, health shows what is true now, and the repository has the documents that a new reader looks for. Basic Memory stays pinned to **0.23.2** and no dependency changes. See the [v0.2.20 changes](RELEASE-v0.2.20.md).

## An update keeps your own text

The update to v0.2.20 replaced the whole `second-brain` skill of an assistant with the text of the release. On one computer that skill had a description, two sections and a note that belonged to that assistant only, and they were gone. A backup had them.

Setup and updates now treat a skill like the rules files:

- Only the text between the two `SECOND-BRAIN` markers is written. Your own description, sections and notes around it stay.
- That text is written only while it is one that a release installed. `setup_runtime.py` knows the SHA256 of each of them, from v0.1.0 on. A block that somebody edited is kept, setup prints `Left alone: ... The instruction block was edited here`, and the check gives a WARN.
- An old skill without markers is replaced only when it is, word for word, one that a release installed. Setup adds the block below any other text, and an update leaves such a file alone.
- When one of the two Claude Code hooks was removed, setup leaves it out. Before, the next setup put it back.

The check after a setup says which case it is: an old block that needs a refresh is a FAIL, an edited block a WARN, and one hook without the other a PASS that names the missing one.

## The reminder at the end of a turn comes when there is something to save

The `Stop` hook asked for a milestone after every turn in which Claude Code had used any tool, also when it had only read files. It now asks only after work that left something behind: a file edited with the editing tools, an updated summary page, or a commit, merge, push, pull request, issue or release from the command line. It uses `additionalContext`, so Claude Code no longer shows it as an error of a hook.

Checked with Claude Code 2.1.353: after a written file the turn went on once and then ended; after a turn that only listed a folder nothing was asked.

## Health shows the last index check

`brain_health` said `not checked` about the search index and, beside it, how the very first index run ended, even weeks later. The background check writes its result every quarter of an hour; health now shows it under `current_index_coverage`, with the time and the reason. When that check says `verified`, the outcome of an older first run is no longer shown.

## The index check finishes on a slow or busy computer

The service compares the index with the notes every quarter of an hour and repairs what differs. On a Windows PC with 12,760 notes that check ended at its time limit of 120 seconds in each of the four passes that were watched, so nothing was repaired, and nobody saw it because health did not show it. The same check started by hand took 12 seconds.

The check opened every note twice, and up to six times when it had something to repair. Each time it waited about 9 milliseconds for one file to open. The disk answered in less than one, while the antivirus of Windows used one to three processor cores the whole time and looks at every file that a program opens; the check runs at a low priority besides.

The check now remembers the size, the times and the SHA256 of every note and opens only those that changed. So that an edit which kept the size and the time is found too, it reads every note again in turns, about one in 23 every hour. When the time runs out, the next pass goes on where this one stopped. On that PC, with the priority of the service: 55 seconds for the first pass, then 14 and 18.

`brain_cli.py index status` still reads every note.

## A status file that another program reads

The maintenance pass writes its status file up to four times when Windows refuses the write because another program reads the file at that moment. Before, the pass ended with an error.

## Documents

The README is short and leads to the guides. New are a [changelog](../CHANGELOG.md), a [reference](REFERENCE.md) with all commands and private files, a [contributing guide](../CONTRIBUTING.md) and a private way to [report a vulnerability](../SECURITY.md#report-a-vulnerability). A test checks that every link between the documents leads somewhere.

## Upgrade

Place the verified, locally tagged checkout at `<runtime>/releases/v0.2.21` and run the same procedure as for v0.2.20. [Setup guide](SETUP-GUIDE.md#5-updating-a-device-that-already-runs-second-brain)

If an earlier update replaced a skill that you had changed, put your text back before this update, outside the two markers.

## Limits

- A skill that carries the block of a release keeps its description and the lines around the block for ever, also when a later release changes them.
- The hook reads the names of the tools and the command text. A file that a script or a shell command changes, without one of the Git or GitHub commands above, brings no reminder.
- The Pillow exception still ends on 23 January 2027.
