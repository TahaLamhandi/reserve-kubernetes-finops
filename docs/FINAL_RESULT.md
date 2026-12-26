# Final verified local result ? 2026-12-12

The complete local optimization pipeline has passed: fresh measurements,
recommendation, paired load validation, review, source-SHA image, Argo CD Git
sync, Git-revision rollback, recovery, and final optimized redeployment.

| Measure | Baseline | Approved candidate |
| --- | ---: | ---: |
| CPU requested | 250m | 191m |
| Memory requested | 256Mi | 250Mi |
| Two-minute requests | 1,201 | 1,201 |
| p95 latency | 33.78 ms | 18.31 ms |
| HTTP failures | 0 | 0 |
| Dropped iterations | 0 | 0 |

Estimated request cost falls **21.09%**, about **$1.38/month** for this replica
at the example prices and 730 hours/month. This is reserved-capacity savings,
not measured cloud billing savings. CPU and memory limits remain unchanged.

The optimized configuration is now deployed. Argo CD reports **Synced / Healthy**.
The 30-second final deployment check served 301 requests with zero failures,
zero drops and 30.91 ms p95 latency. Git rollback recovered the baseline and
passed 301 requests with zero failures/drops and 31.77 ms p95. The candidate
was then redeployed and checked again. A separate unavailable-image rollout
and Helm recovery drill also passed.

## Immutable references

- Source/image revision: `bf08dcac5fc0199657428aa6c8a7e5506d0a92e4`
- Baseline Git revision: `b5bb1bc9ce5e0cf5189f6951a84e16c907d77414`
- Optimized Git revision: `fa0aa72db775c045d8190c8f4351eba435d00ed0`
- Image: `witness-app:bf08dcac5fc0199657428aa6c8a7e5506d0a92e4`
- Local repository: `git://172.18.0.3/finops.git`
- Recommendation: `7d7c9ead-725e-4e96-a690-4d06268d1220`
- Persisted run: `b08b549e-33dc-4336-8bfb-f5e58a4cce00`

The snapshot is isolated under `.local/gitops/`; the original repository history
and user Git identity were not changed. The local Git server publishes no host
port and serves a read-only repository to kind. The snapshot was checked to
exclude credentials, kubeconfigs, local tools and runtime data.

## Open the result

- [Reserve control room](http://localhost:8000): mint/lavender/peach UI, live
  Prometheus charts, measured comparison, review history and verified pipeline.
- [Grafana before optimization](http://localhost:3000/d/witness-app-finops?orgId=1&from=1797095629056&to=1797095752172)
- [Grafana after optimization](http://localhost:3000/d/witness-app-finops?orgId=1&from=1797095776995&to=1797095898967)
- [Grafana live](http://localhost:3000/d/witness-app-finops)

Use the viewer token from `.local/access.json` to connect the control room.
Grafana uses its existing admin credentials stored in the Kubernetes Secret.
The screenshots are `.local/final-dashboard.png`,
`.local/final-dashboard-mobile.png`, `.local/grafana-before.png` and
`.local/grafana-after.png`. Keep the localhost forwards running to use the URLs.
Historical Grafana links depend on the local Prometheus 24-hour retention.
Grafana p95 values come from server-side histogram estimates; k6 values are
client-side request-duration summaries, so their displayed numbers can differ.
Raw k6 summaries, usage snapshots, Git revisions and Argo status receipts are
in `.local/final-validation/` and `.local/final-delivery/`.

## Verification

All 35 backend tests pass on the host and in the Python 3.12 source-SHA image.
Browser QA verifies populated results, seven completed local pipeline stages,
live charts, interactive chart tooltip, mobile layout without document overflow,
and viewer restrictions. Helm templates and the 12-panel Grafana JSON render.

## Hosted delivery boundary

**GitHub Actions and GHCR have not run.** The GitHub integration is not connected
and no hosted repository URL was supplied. Hosted workflows are prepared; a
connected repository is still needed to verify hosted CI, image publication,
branch protection and remote deployment credentials. The UI explicitly marks
these gates pending rather than treating local Git delivery as hosted CI.

For reproduction, follow [the local GitOps guide](LOCAL_GITOPS.md) and
[the operator runbook](RUNBOOK.md). Production identity, calibrated billing and
longer traffic coverage remain separate from this local demonstrator.
