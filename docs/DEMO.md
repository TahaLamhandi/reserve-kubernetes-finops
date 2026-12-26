# Five-minute presentation

## 1. Explain the problem (30 seconds)

Applications often reserve more Kubernetes capacity than they consume.
This project measures usage and proposes smaller requests while protecting
latency, errors, and resource headroom. Fewer reservations improve packing;
real financial savings also require fewer or smaller billable nodes.

## 2. Show the architecture (30 seconds)

```mermaid
flowchart LR
  API[FastAPI on kind] --> Metrics[Prometheus and Grafana]
  VPA[Advisory VPA] --> Decision[FinOps decision engine]
  Metrics --> Decision
  Decision --> History[Dashboard and SQLite history]
  Decision --> Load[k6 baseline and candidate]
  Load --> Review[Reviewer approval and Git review]
  Review --> Argo[Argo CD manual sync]
  Argo --> API
  Argo --> Recovery[Git revert and recovery checks]
```

OpenCost provides allocation visibility. Recommendation savings use explicit
CPU/RAM unit prices. VPA stays in `Off` mode; it does not resize pods.

## 3. Show measurements and a decision (one minute)

Open Grafana for live CPU, memory, request rate, latency, and errors. Compare
usage with 250m CPU and 256Mi baseline requests. Open the application dashboard
at `http://localhost:8000`, connect with a viewer credential, and inspect an
observation. Explain its sample window, current/proposed requests, safety
headroom, VPA floors, and illustrative savings.

A blocked decision is worth showing: stale data, startup spikes, an SLO
violation, or insufficient savings must stop optimization. Do not label an
experimental candidate as approved when newer measurements block it.

## 4. Show validation and recovery (one minute)

Open the saved `validation.json`, baseline/candidate summaries, usage snapshots,
and recovery summary from the local runner. Compare the same arrival rate and
duration, p95 latency, errors, dropped iterations, and reservation cost.
Show whether each gate passed. Describe the deliberately unavailable image,
failed rollout detection, restoration, and recovery load.

The local Helm drill is evidence of local recovery. An Argo CD Git-revert drill
must be demonstrated separately after a real repository and image are connected.

## 5. Show review controls (one minute)

A viewer can inspect and analyze but cannot approve. A reviewer imports matching
load evidence, then approves or rejects. The API recomputes load gates and stores
the transition with its timestamp and authenticated role. Refresh the dashboard
after pod replacement to show persistent history. Approval is distinct from
deployment; a reviewed Git change and manual Argo CD sync are still required.

## 6. State the result and scope (one minute)

Use the current acceptance record in `EXECUTION_PLAN.md` for measured results.
Distinguish implemented and locally verified features from external GitHub or
Argo steps that have not run. Explain that this is a controlled demo with shared
role credentials, a single SQLite instance, and example prices. Do not claim
production billing savings from a kind cluster.

Your closing message: **Measure the waste, test the reduction, review the change,
and prove recovery.**
