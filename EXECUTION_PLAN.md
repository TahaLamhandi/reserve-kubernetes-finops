# Intelligent FinOps Platform: execution plan

## Current baseline

**Latest acceptance:** see `docs/FINAL_RESULT.md`. A fresh 25-sample observation
produced an eligible 191m/250Mi candidate, which passed paired 1,201-request
tests with zero failures/drops. Argo CD synced a source-SHA image, deployed the
approved candidate, rolled back through Git, verified recovery, then redeployed
the candidate and verified it. Argo is Synced/Healthy at
`fa0aa72db775c045d8190c8f4351eba435d00ed0`; live requests are 191m/250Mi.
All 35 tests pass on host and container. The redesigned dashboard and 12-panel
Grafana views show real results. Hosted GitHub Actions/GHCR remain unverified
pending a connected repository. Earlier snapshots below are historical.

The current implementation includes the FastAPI workload, monitoring and cost
stack, an authenticated review dashboard, persistent SQLite recommendation and
audit history, versioned observations with freshness and spike guardrails,
shared validation gates, a local/CI comparison runner with CPU/memory evidence,
and a verified local failed-rollout/recovery drill. The application is deployed
on witness as `witness-app:professional-20261212` (Helm revision 12).

See `docs/ACCEPTANCE.md` for the latest measured results and remaining external
gates, and `docs/RUNBOOK.md` for the complete operator workflow. A Git remote,
hosted GitHub Actions execution, GHCR publication, Argo CD sync, and Git-based
rollback remain unverified because no repository URL has been supplied.

The paragraphs and snapshots below preserve the earlier milestone history.

The repository implements the Milestone 1 FastAPI workload and deployment path.
Milestone 2 includes application request metrics, a ServiceMonitor, and a
Prometheus/Grafana installation script. Milestone 3 has installation values
for Metrics Server, VPA, and OpenCost. Milestone 4 has an advisory decision
API and a Prometheus observation collector. Milestone 5 has a k6 CI comparison.
Milestone 6 has an Argo CD installation script and Application template.
The witness cluster has passed Milestones 1–3: the demo API is ready,
Prometheus scrapes it, Metrics Server reports usage, VPA provides advisory
values, and OpenCost serves allocation data. Argo CD is installed. The GitHub
CI run and Argo CD Application sync require a Git remote and published image.

The deployment path is `Docker build → kind image load → Helm Deployment and
Service → FastAPI`. The Service exposes port 80 inside the cluster and forwards
to container port 8000. The `/healthz` and `/work` routes are the current
functional checks. The chart starts with one replica, requests 250m CPU and
256Mi memory, and limits usage to 500m CPU and 512Mi memory.

## Dependencies and prerequisites

| Layer | Dependency | Current project use | Check |
| --- | --- | --- | --- |
| Host | Docker Desktop with Linux engine | Builds the image and runs kind nodes | `docker info` |
| Host | PowerShell, kubectl, kind, Helm | Runs the deployment script and manages Kubernetes | `kubectl version --client`, `.\.tools\kind.exe version`, `.\.tools\helm.exe version --short` |
| Build | `python:3.12-slim` | Base image in `apps/demo-api/Dockerfile`; must be pulled if absent | `docker image inspect python:3.12-slim` |
| Python | `fastapi==0.115.12`, `uvicorn==0.34.2` | Installed during image build from `requirements.txt` | Successful `docker build` |
| Cluster | kind node image | Kubernetes control plane and worker from `kind/cluster.yaml` | `kind get clusters`, `kubectl get nodes` |
| Deployment | Helm chart in `charts/demo-app` | Creates Deployment and Service | `helm lint charts/demo-app` |

`scripts/install-local-tools.ps1` downloads kind v0.30.0 and Helm v3.17.3 to
`.tools` when missing. It does not install kubectl or Docker Desktop. The
Dockerfile now pins its base image digest and installs the exact Linux runtime
versions from `apps/demo-api/requirements.lock`, followed by `pip check`.
`requirements.txt` records direct application dependencies.

## Execution order

### 1. Prove the local baseline

1. Start Docker Desktop's Linux engine and verify `docker info` reports a
   server version. Ensure `kubectl` is on PATH. Install the local tools if
   needed: `powershell -ExecutionPolicy Bypass -File .\scripts\install-local-tools.ps1`.
2. Run `powershell -ExecutionPolicy Bypass -File .\scripts\run-milestone1.ps1`.
   For the isolated witness deployment, append `-Witness`.
3. The script must lint the chart, build a uniquely tagged image, create or
   reuse kind, load the image, deploy with Helm, wait for rollout, and check
   `/healthz`, `/work?iterations=20000`, and invalid input (HTTP 422).
4. Record the deployed image tag, pod resource requests, pod readiness, and
   smoke test output. Success means the script ends with `Milestone 1 passed`.

Use the script as the canonical run path. The manual commands in `README.md`
are explanatory and omit the script's project-specific kubeconfig, context,
and unique image tag. For inspection after a normal run, use
`kubectl --kubeconfig .local/kubeconfig --context kind-finops -n demo get pods`.
For witness, use `.local/witness.kubeconfig`, `kind-witness`, and release
`witness-app`.

### 2. Add observable workload metrics

1. Instrument the API with Prometheus request count and duration metrics;
   include route, method, and status labels with bounded cardinality.
2. Install Prometheus and Grafana into the local cluster with versioned Helm
   values. Scrape the API and Kubernetes/container CPU and memory metrics.
3. Add a dashboard for CPU, memory, request rate, p95 latency, and error rate.
4. Verify a repeatable `/work` load changes the expected series and that
   dashboard panels have data. The chart now contains a Grafana dashboard
   ConfigMap and the witness Prometheus target has reported `up`.

### 3. Collect sizing and cost inputs

1. Install Metrics Server and confirm `kubectl top pod` works.
2. Install VPA in recommendation mode only; capture recommendations without
   automatically changing the demo Deployment.
3. Install OpenCost and configure a documented local price model. A kind
   cluster does not provide a meaningful cloud bill by itself.
4. Persist timestamped samples for actual usage, VPA recommendations,
   resource requests, and estimated cost. The collector writes a local JSON
   snapshot; real cost interpretation still requires calibrated prices.

### 4. Implement the decision engine

1. Define a versioned input schema for workload identity, observed usage,
   baseline requests, VPA suggestions, estimated cost, and SLO thresholds.
2. Compute candidate CPU/memory requests with explicit floors, ceilings,
   safety headroom, and confidence requirements. Return the rationale and
   expected savings in a FastAPI endpoint.
3. Add tests for sparse data, noisy workloads, invalid units, and candidates
   that violate latency or error thresholds. Keep all recommendations advisory
   at this stage.

### 5. Validate candidates in CI

1. Add a k6 scenario with fixed arrival rate, duration, and `/work` parameters.
2. Run baseline and candidate deployments under the same test conditions in
   GitHub Actions. Collect latency, errors, CPU, memory, and estimated cost.
3. Define pass/fail gates before automation: candidate savings must be positive
   and the workload must satisfy the chosen latency and error SLOs. Upload
   measurements and the decision rationale as CI artifacts.

### 6. Deploy approved changes and verify rollback

1. Store candidate Helm values in Git and require review of the CI evidence.
2. Configure Argo CD to sync the approved chart and values. Keep cluster
   credentials out of Git.
3. Verify that the live Deployment matches the approved Git revision.
4. Exercise a failed candidate and rollback to the previous approved revision;
   confirm pod readiness and SLO recovery. Document the operator procedure.

## Local verification snapshot

### Completed local workflow on 2026-12-12

The final application passes 33 tests on host Python 3.11 and inside the Python
3.12 image. Helm lint, workflow/GitOps YAML, rendered dashboard JSON, Python
compilation, and PowerShell parsing pass. Headless Edge checks cover dashboard
login, observation import, history inspection, viewer restrictions, desktop and
mobile rendering. Existing records survived application rollouts on the PVC.

An eight-minute steady load completed 4,800 requests with no HTTP failures or
dropped iterations. Its first observation window produced an advisory 174m CPU,
250Mi memory candidate. Newer observations captured startup spikes and blocked
further recommendation; that block is retained in the dashboard and was not
overridden to obtain approval.

The earlier candidate was tested experimentally against the baseline: both
phases served 1,201 requests with zero failures and drops, with p95 latency
24.63 ms baseline and 19.31 ms candidate. CPU/memory usage snapshots were saved.
The unavailable-image rollout failed as expected, the baseline was restored,
and recovery served 301 requests with zero failures/drops and 32.28 ms p95.
These results validate the local test/recovery implementation. They are not a
current optimization approval or evidence of realized cloud savings.

Current requests remain 250m CPU and 256Mi memory, VPA remains `Off`, and
`values-candidate.yaml` retains its baseline placeholder until a fresh eligible
recommendation and review justify a committed change. External CI/publication,
Argo sync and Git-revert recovery require the repository URL and access.

### Audit on 2026-12-12

The README, source, Helm templates, scripts, and workflows were reviewed.
Docker Desktop was initially stopped and was started for local verification.
An isolated `.venv` was created; 18 regression tests and Helm lint passed.
The existing witness cluster resumed, with monitoring and OpenCost recovering
after startup. There is still no Git remote configured.

The corrected image was deployed as witness-app Helm revision 6. Live Service
checks passed for health, work, metrics, a synthetic safe recommendation, and
rejection when a VPA floor exceeds current requests. The Prometheus target is
up and OpenCost's allocation endpoint returns success. Synthetic recommendation
checks establish API behavior only; they do not justify a production candidate.

The updated two-minute k6 baseline at 10 requests/second completed 1,201
requests with 33.75 ms p95 latency, zero HTTP failures, and zero dropped
iterations. Its raw summary is `load/audit-baseline.json` (ignored by Git).
The same 18 regression tests also passed inside the Python 3.12 application
image. Workflow YAML, embedded comparison Python, rendered dashboard JSON,
and PowerShell script syntax were checked locally. GitHub Actions itself
has not run. No candidate was deployed or approved by this audit; fresh
representative observations, candidate comparison, registry publication,
Argo CD Application sync, and the rollback drill remain outstanding.

Corrections preserve headroom and VPA minimums instead of silently clipping
them to current requests, reject non-finite decision inputs, scope observation
SLOs to the selected workload, convert VPA byte quantities, and use per-pod
usage rather than summed replicas. CI now names its kind cluster explicitly,
reconnects its port-forward after rollout, runs unit tests, and rejects dropped
load or reduced throughput. Earlier milestone reruns preserve Helm settings.

The observations below describe the earlier execution. They are historical
evidence and must not be treated as a fresh recommendation or CI approval.

### Earlier witness execution

On the witness cluster, Milestone 1 smoke tests passed. Prometheus reports
the app target as up. Metrics Server reports pod usage, VPA is in `Off` mode
and has produced values, and OpenCost returns namespace allocations. The
decision API passed four unit tests and a live Service request. A two-minute
k6 baseline sent 1,198 requests with zero HTTP failures and 163 ms p95
latency. Argo CD is installed and its pods are ready.

The collector saved 23 paired usage samples from the witness cluster. The
decision engine rejected the resulting candidate: VPA's CPU target exceeded
the current CPU request, and a 6 MiB memory reduction would save only about
$0.000025/hour under the example prices. The final decision image is deployed
as witness-app revision 5, and the live API rejects that tiny saving.

The candidate load comparison, GitHub Actions run, image publication, Argo CD
Application sync, and rollback drill are pending. The repository has no Git
remote, and the current observations do not justify a candidate. Those gates
need a reachable Git repository, a later safe candidate, and a published
image. Local kind cost values use example prices and are not a cloud bill.
