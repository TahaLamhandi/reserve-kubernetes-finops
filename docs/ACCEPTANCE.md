# Local acceptance record — 2026-12-12

**Superseded by [the final verified result](FINAL_RESULT.md).** The later run
completed real local Git-driven Argo CD sync, Git rollback and recovery, then
left the approved 191m/250Mi candidate deployed. The interface now has live
charts and a measured comparison; 35 tests pass. The older record below
describes the earlier experimental run, not the current deployment.

## Implemented and verified

| Capability | Verification |
| --- | --- |
| Demo workload | Live health, deterministic work, bounded input validation, metrics |
| Observability | Prometheus/Grafana, Metrics Server, advisory VPA, OpenCost available on witness |
| Recommendation safety | Time-zone-aware timestamps, freshness, coverage, traffic confirmation, peak guards, VPA floors, 50% reduction cap, 5% savings minimum |
| Review dashboard | Headless Edge exercised login, upload, inspection, viewer restrictions, desktop/mobile rendering |
| Persistent history | SQLite on a bound 1Gi PVC; existing records survived rollouts and rollback |
| Access and audit | Viewer/reviewer bearer roles, validation before approval, timestamped role/state events; API tests cover blocked and conflicting actions |
| Build | Base image digest, pinned Linux runtime versions, successful image build and pip check |
| Tests | 33 tests passed on host Python 3.11 and in the Python 3.12 container |
| Configuration | Helm lint, rendered dashboard JSON, workflow/GitOps YAML, PowerShell parsing and Python compilation passed |

Final deployed image: `witness-app:professional-20261212`, Helm revision 12.
The app has one ready pod. Requests remain **250m CPU / 256Mi memory**.
VPA update mode remains **Off**. No automated resource changes run.

## Measured comparison and recovery

An eight-minute 10 requests/second observation run served 4,800 requests with
zero failures or dropped iterations. Its initial eligible window suggested
**174m CPU / 250Mi memory**. A later window captured startup CPU spikes and
blocked a fresh recommendation. The dashboard retains that safety outcome.

The initial candidate values were then tested experimentally. The runner did
not receive a fresh eligible observation for this experiment, so passing these
load gates does not establish current recommendation approval.

| Measurement | Baseline | Candidate | Recovery |
| --- | ---: | ---: | ---: |
| Duration | 2 minutes | 2 minutes | 30 seconds |
| Requests | 1,201 | 1,201 | 301 |
| p95 latency | 24.63 ms | 19.31 ms | 32.28 ms |
| HTTP failures | 0 | 0 | 0 |
| Dropped iterations | 0 | 0 | 0 |
| CPU request | 250m | 174m | 250m |
| Memory request | 256Mi | 250Mi | 256Mi |

The deliberately unavailable image produced the expected failed rollout. Helm
restored the original revision and the recovery load passed. CPU and memory
usage snapshots, raw k6 summaries, logs, and the validation report are in
`.local/end-to-end/`. They are ignored by Git; retain or attach that directory
to the review when sharing evidence. Browser screenshots are at
`.local/dashboard.png` and `.local/dashboard-mobile.png`.

Using example prices of $0.031611/core-hour and $0.004237/GiB-hour, these request
values imply approximately **27.08% lower reservation cost**, about $1.77/month
for one continuously running replica at 730 hours/month. This is an estimate,
not a measured cloud bill or an approved/current realized saving.

## External acceptance still required

No Git remote is configured and no repository URL has been supplied. Therefore
the following have been prepared but have not run:

1. Push to the intended repository and configure required GitHub review/checks.
2. Run hosted unit/comparison CI and retain its evidence.
3. Publish the commit-SHA image to GHCR and verify package pull access.
4. Create the scoped Argo CD project/application with the real repository/image.
5. Review and sync an approved Git revision; verify the deployed revision and SLOs.
6. Revert a Git candidate and demonstrate Argo CD recovery.

`values-candidate.yaml` intentionally keeps baseline requests. Its optimization
gate rejects unchanged values; no smaller values were committed solely to make
CI green. The full review transition is covered by API tests using explicitly
synthetic inputs. A future real approval requires fresh eligible observations
and matching passing load evidence.

Production use additionally requires calibrated prices, longer representative
traffic windows, individual identities, and organization-specific database,
backup, transport and deployment controls. This repository is a local demo with
shared-role access, not a claim of production certification.
