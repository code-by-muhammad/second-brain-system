# v0.2.17 release candidate

filelock moves from 4.2.4 to **4.3.0**. On 14 December 2026 the raw dependency audit of the v0.2.16 lock reported 30 advisories, all against filelock 4.2.4. An audit of 4.2.12 on the same day also reported 30 advisories; 4.3.0 is the first release the audit reports clean. The audit of this lock reported no finding on the same day. That is a dated observation, not a standing clean-audit claim.

Nothing else changes. Basic Memory stays pinned to **0.23.2**, and the application, service and updater code is v0.2.16's. See the [v0.2.16 changes](RELEASE-v0.2.16.md) for the index worker, the held deployment and recovery.

## Upgrade

Place the verified, locally tagged checkout at `<runtime>/releases/v0.2.17` and run the same procedure as for v0.2.16. [Setup guide](SETUP-GUIDE.md#5-updating-a-device-that-already-runs-second-brain)

An installed v0.2.16 app qualifies through its own retained, verified checkout. The sealed predecessor catalog still lists v0.2.14 and v0.2.15 builds only, so keep the v0.2.16 release folder in place until the upgrade has finished.

## Not verified

- No hosted lane upgrades a v0.2.16 device to this candidate. The hosted upgrade lanes still start from the older predecessors.
- filelock 4.3.0 on owner devices. The regression suite runs on it; device acceptance is separate.
