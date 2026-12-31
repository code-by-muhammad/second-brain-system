# v0.2.22 release candidate

A save gets its turn while the background work reads, and on Windows that work no longer waits at the back of the queue for the disk. Basic Memory stays pinned to **0.23.2** and no dependency changes. See the [v0.2.21 changes](RELEASE-v0.2.21.md).

## A save no longer waits while the maintenance pass reads

Every quarter of an hour the maintenance pass links new milestones to the daily notes, looks for summary pages whose sources changed, and synchronizes with Git. It held the lock that a save needs for the whole of the first two steps. On a PC with 12,830 notes these two steps open about 25,000 files. When the disk was busy a pass took up to 20 minutes, and `brain_capture` gives up after 100 seconds.

The pass now reads without the lock, and it reads each daily note once instead of once for every milestone in it. It takes the lock only for milestones that have no entry in their daily note. Then it asks again who may write, and reads the milestone and the daily note again before it adds the entry. So an entry that arrived in the meantime is not added twice, and a title that you corrected in the meantime is the one that is used. The entries and the list of pages to review are the same as before.

Measured on that PC with the same notes and nothing new to link: the old pass held the lock for 47 seconds, the new one for 0.4 seconds, or 5 when the disk had to be read, to look for finished private files of the wiki compiler that it may remove. Both gave the same list of 2,531 reviews. To link 200 new milestones took 4 seconds in a test folder.

## Normal disk priority for the background work on Windows

Windows Task Scheduler starts a task at a low priority for the processor, the disk and memory, and every program it starts inherits that. v0.2.20 took the server out of it. The maintenance pass, the index check and the wiki compiler stayed, and on a busy disk Windows let them wait for everything else: to open one note took 15 to 700 milliseconds, against 3 to 7 at the normal disk priority.

The supervisor now gives itself normal disk and memory priority when it starts, and what it starts inherits that. The processor priority of the background work stays low, so there it still gives way to the programs you use. For the disk and for memory it is now on a par with them.

The index check gained the most. It also reads the index file in one go at its start now, as a search does since v0.2.20, because the file is 2.1 GB and other programs push it out of the file cache. The check was run on the real notes without repairing anything, a few minutes apart:

| Priority of disk and memory | Read-ahead | Time |
|---|---|---|
| low, as in v0.2.21 | no | 132 and 160 seconds, both ended at the time limit |
| normal | no | 20 and 29 seconds |
| normal | yes | 13 and 14 seconds |

## A note that another program has open

Windows refuses to replace a file while another program reads it. A save now tries again for about two seconds, and so do the status files of the maintenance pass and the index check, which tried for 0.15 seconds. Before each further try the save looks at the note again, so an edit or a new spelling of its name that somebody saved in that moment stays, and the save is refused as before.

## Upgrade

Place the verified, locally tagged checkout at `<runtime>/releases/v0.2.22` and run the same procedure as for v0.2.21. [Setup guide](SETUP-GUIDE.md#5-updating-a-device-that-already-runs-second-brain)

## Limits

- The pass holds the lock while it links all new milestones and while it looks through the finished batches of the wiki compiler, Git synchronization while it commits and merges, and the wiki compiler while it publishes a batch. On that PC a whole synchronization took 12 seconds.
- When other programs have pushed the index out of the file cache, each index check reads all of it again, 2.1 GB on that PC. It does not when less memory than that is available. Windows counts the file cache of other programs as available, so they may have to read their files from the disk again.
- A save is still refused when another program keeps the note open for longer than two seconds (Windows). The log of the wiki compiler is not tried again at once; the compiler takes that batch up again later.
- The pass judges notes that others may change at the same time. A note that changes in that moment can be listed for review once although nothing is wrong with it. The next pass looks again.
- A milestone dated 1 January of the year 1 or 31 December 9999 is listed for review while that day has no daily note: a new one names the days before and after it. Until v0.2.21 such a milestone ended every pass.
- The Pillow exception still ends on 23 January 2027.
