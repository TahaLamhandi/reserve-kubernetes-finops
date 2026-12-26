# Intelligent FinOps Platform

## Present the Fansy storefront

Start with the [Fansy store](http://localhost:8000/), connect it in the
[Reserve workspace](http://localhost:8010/experience/), and run
**scripts/run-fansy-traffic.py** from the terminal with the project virtual
environment. The [Lab](http://localhost:8010/lab#evidence) shows the Grafana
comparison and the live Kubernetes configuration before and after approval.
See the [Fansy presentation walkthrough](docs/FANSY_DEMO.md) for the full sequence.

## Connect your cluster with REX

Reserve's React experience runs at [localhost:8010](http://localhost:8010). Build
the frontend and launch the local terminal from PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
npm.cmd ci --prefix frontend
npm.cmd run build --prefix frontend
.\.venv\Scripts\python.exe scripts/start-studio.py --terminal-only
```

Open **Advanced REX workspace**, run `.\scripts\rex.cmd token` and paste it in the connection form. Use your
existing kubectl context, choose a namespace, and select a Deployment and
container. Forward that cluster's Prometheus service to localhost before
analyzing it. See the [REX workflow](docs/REX.md) for metrics, GitHub pull
requests, and Argo CD deployment.

## Run the live studio

With the local witness cluster and GitOps setup running, launch the operator studio from the project folder:

```powershell
.\.venv\Scripts\python.exe scripts/start-studio.py
```

The launcher opens Reserve and connects the [store](http://localhost:8000), [Grafana](http://localhost:3000), and [Prometheus](http://localhost:9090). Use `--no-browser` to start the endpoints alone. Run `scripts/copy-grafana-login.ps1` to copy the admin password for Grafana.

1. Connect Fansy in the [Reserve workspace](http://localhost:8010/experience/).
2. Run the traffic script from the [Fansy walkthrough](docs/FANSY_DEMO.md). Reserve observes the live store and tests the same image on a separate candidate. Both measured k6 runs must sustain comparable traffic rates.
3. Open the [Lab](http://localhost:8010/lab#evidence) for the metrics, exact Grafana windows, and the current Kubernetes configuration.
4. Choose **Apply changes** once you accept the evidence. Reserve syncs the approved local Git revision through Argo CD and runs another load check. **Restore baseline** reapplies the pre-experiment configuration.

The demo measures resource reservations and application performance. Monthly savings use illustrative CPU and memory prices. Live Grafana history is retained for 24 hours. Each run's raw observations, validation and delivery evidence are kept under `.local/studio-runs/`.

**Reference run on witness-app.** The local pipeline completes through real Argo CD Git
sync, Git rollback, recovery, and optimized redeployment. Requests fell from
250m/256Mi to **191m/250Mi**, with zero HTTP failures under paired tests.
Open the [final result and presentation links](docs/FINAL_RESULT.md) for the
measured comparison, screenshots, Git revisions and hosted integration boundary.
The control room now includes live Prometheus charts and a verified delivery
timeline in a mint, lavender and peach interface.

This repository starts with a small demo application. It lets us see what Kubernetes reserves for a pod before we add measurements, recommendations, and the FinOps decision engine.

The demo API includes its control room at `/control-room`, persistent recommendation and
review history, viewer/reviewer access, timestamp and spike guardrails, and a
shared local/CI validation runner with a rollback drill. Follow the
[operator runbook](docs/RUNBOOK.md) for the complete workflow and external
GitHub/Argo CD setup. The [presentation guide](docs/DEMO.md) describes a live demo.

## Understand the project

The goal is to reduce Kubernetes resource reservations while protecting API
performance. CPU and memory **requests** reserve scheduling capacity; **limits**
cap consumption. Reducing requests can improve cluster packing. It does not
automatically reduce a cloud bill unless the cluster can also use fewer or
smaller billable nodes.

The feedback loop is:

```text
FastAPI workload -> Prometheus measurements + VPA minimums
                -> advisory sizing and estimated savings
                -> baseline/candidate k6 comparison in a pull request
                -> review -> Argo CD manual sync -> verify or revert
```

The decision engine is a deterministic sizing heuristic, rather than a trained
machine learning model. OpenCost provides allocation visibility separately;
the recommendation collector uses the supplied CPU/RAM unit prices, not an
OpenCost billing response. Local prices are examples.

| Location | Responsibility |
| --- | --- |
| `apps/demo-api/app/main.py` | `/healthz`, bounded `/work`, Prometheus `/metrics`, and `POST /recommend` |
| `apps/demo-api/app/decision.py` | Sample confidence, SLO checks, headroom, VPA floors, and savings gate |
| `charts/demo-app/` | Deployment, Service, optional ServiceMonitor, dashboard, and advisory VPA |
| `monitoring/` | Prometheus/Grafana, Metrics Server, and example OpenCost pricing values |
| `scripts/run-milestone*.ps1` | Local installation and deployment steps |
| `scripts/collect-observations.py` | Prometheus/VPA snapshot for the decision API |
| `load/work.js`, `scripts/compare-load.py` | Fixed-rate load and comparison gates |
| `.github/workflows/` | Unit tests, load validation, and registry image publication |
| `gitops/application.yaml` | Argo CD Application template with manual sync |
| `tests/` | Decision, quantity conversion, sampling, and load gate regression tests |

There are deployment scripts for milestones 1, 2, 3, and 6. Milestone 4 is
the decision API and collector; milestone 5 is the k6 workflow.

For local Python development and checks (Docker is unnecessary for unit tests):

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir apps/demo-api --port 8000
```

Open `http://localhost:8000/docs` for the input schema and interactive API
examples. Stop the local server before using port 8000 for Kubernetes forwarding.

## Completion gates

Existing source files do not prove the complete delivery pipeline has run.
`EXECUTION_PLAN.md` records historical checks and outstanding work. Complete
the project by collecting the following evidence:

1. Healthy API, monitoring, Metrics Server, advisory VPA, and OpenCost.
2. At least 20 paired usage samples under representative traffic, with passing
   workload SLOs. The collector sizes per pod using the busiest replica at each
   timestamp. CPU quantities support cores, `m`, `u`, and `n`; memory supports
   bytes, `Ki`/`Mi`/`Gi`/`Ti`, and decimal `k`/`M`/`G`/`T`. Unsupported units fail.
3. A recommendation that preserves the 30% CPU and 25% memory headroom and VPA
   minimums, with at least 5% estimated request cost reduction. If a required
   minimum exceeds the current request, capacity needs review first. Sample
   age is checked automatically; traffic representativeness needs explicit
   operator confirmation. At least five minutes, 100 requests, unique timestamps,
   and a sample within the last three minutes are required. Peak guards and a
   maximum 50% reduction protect against aggressive downsizing.
4. A candidate values change with passing unit tests and k6 evidence: p95 below
   500 ms, failures below 1%, no dropped iterations, at least 99% of baseline
   traffic, at most 10% latency regression, no request increase, and at least
   one smaller request, and at least 5% estimated reservation cost reduction.
   The API and validation runner apply that same minimum savings policy.
5. An accessible Git remote, successful GitHub Actions run, and published SHA
   image that Argo CD can pull.
6. A reviewed Argo CD sync plus a rollback drill, retaining the Git revisions,
   image tag, load summaries, readiness, and SLO recovery evidence.

`values-candidate.yaml` deliberately starts with the same requests as baseline.
The comparison must fail until evidence supports a real reduction. Do not lower
values solely to turn CI green. The milestone scripts preserve existing Helm
settings when rebuilding, including monitoring and VPA enablement.

## Milestone 1 — demo application in kind

A request travels from `browser or curl → Kubernetes Service → pod → FastAPI`. The Deployment defines the image, replica count, and resources. Helm creates these Kubernetes objects from `charts/demo-app/values.yaml`.

### Prerequisites

- Docker Desktop running
- `kubectl`, `kind`, and `helm` on the PATH

The API runs inside Docker, so host Python is optional. If kind and Helm are missing, run `powershell -ExecutionPolicy Bypass -File .\scripts\install-local-tools.ps1`. The script installs both in the project's `.tools` directory. In each new PowerShell terminal, run `$env:PATH = "$PWD\.tools;$env:PATH"` before the commands below. Check the tools with `docker version`, `kubectl version --client`, `kind version`, and `helm version`. Docker must report a server version.

### Run the milestone

The execution script validates the chart, builds a fresh image, creates or reuses the `finops` cluster, deploys the image, and tests both routes through the Kubernetes Service. It checks that invalid work parameters return HTTP 422 and prints the configured CPU and memory requests and the pod description. It stops at the first failed command.

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\run-milestone1.ps1
```

For the `witness` execution plan, add `-Witness` to that command. This selects cluster `witness`, release `witness-app`, namespace `demo`, and kubeconfig `.local/witness.kubeconfig`. The build tags the image as `witness-app:dev` and also assigns a unique tag for each deployment. The Service listens on port 80 and forwards to port 8000 in the pod. The endpoint checks use Python, which is already in the application image.

The script uses `.local/kubeconfig` and explicitly targets `kind-finops`. This local credentials file is excluded from Git. Each run uses a fresh image tag so the Deployment rolls out the image just built. To access this deployment from your browser, run `kubectl --kubeconfig .local/kubeconfig --context kind-finops -n demo port-forward service/demo-app 8000:80`.

The individual commands below explain the same deployment steps for manual learning.

From the repository root in PowerShell:

```powershell
kind create cluster --name finops --config kind/cluster.yaml
docker build -t finops-demo:dev ./apps/demo-api
kind load docker-image finops-demo:dev --name finops
helm upgrade --install demo-app ./charts/demo-app --namespace demo --create-namespace
kubectl -n demo rollout status deployment/demo-app --timeout=120s
kubectl -n demo port-forward service/demo-app 8000:80
```

Keep the final command running. In another terminal:

```powershell
curl.exe http://localhost:8000/healthz
curl.exe "http://localhost:8000/work?iterations=20000"
kubectl -n demo get pods -o wide
kubectl -n demo describe deployment demo-app
helm -n demo get values demo-app
```

`/healthz` checks that the server responds. `/work` performs repeatable computation whose duration grows with `iterations`. The parameter is bounded so one request cannot occupy a pod indefinitely. The chart initially sets requests of `250m` CPU and `256Mi` memory per pod. Kubernetes uses requests when scheduling pods. We will see actual consumption after the monitoring milestone.

### Change resource requests and roll back

Edit `resources.requests` in `charts/demo-app/values.yaml`, then run `helm upgrade demo-app ./charts/demo-app --namespace demo`. Check the new values with `kubectl -n demo describe deployment demo-app`. Restore the original values and run `helm upgrade` again to return to the starting configuration.

### Next milestones

Milestone 2 adds a `/metrics` endpoint with request counts and latency
histograms. It installs Prometheus and Grafana and connects the API through a
ServiceMonitor. It needs internet access to pull the monitoring chart and
container images. Run from the repository root:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\run-milestone2.ps1
```

Add `-Witness` to use the witness cluster. The script first rebuilds and
deploys Milestone 1 with the instrumented API, then installs monitoring. To
open the dashboards, run `kubectl --kubeconfig .local/kubeconfig --context
kind-finops -n monitoring port-forward service/monitoring-grafana 3000:80` and
visit `http://localhost:3000`. Get the local Grafana password with
`kubectl --kubeconfig .local/kubeconfig --context kind-finops -n monitoring get
secret monitoring-grafana -o jsonpath='{.data.admin-password}'` and decode the
base64 output. Use the corresponding witness kubeconfig and context with
`-Witness`.

In Prometheus, verify the `demo/witness-app` or `demo/demo-app` target is up.
Query `rate(demo_http_requests_total{route="/work"}[5m])` for traffic and
`histogram_quantile(0.95, sum by (le) (rate(demo_http_request_duration_seconds_bucket{route="/work"}[5m])))`
for p95 latency. The stack's Kubernetes dashboards cover pod CPU and memory.
Metrics are kept for 24 hours in this local setup.

Later milestones add Metrics Server, VPA recommendations, OpenCost, the
decision engine, k6 validation in CI, and Argo CD deployment with rollback.

## Sizing, recommendations, and deployment

After Milestone 2 is healthy, install Metrics Server, VPA, and OpenCost with
`powershell -ExecutionPolicy Bypass -File .\scripts\run-milestone3.ps1`.
Add `-Witness` to target the witness cluster. VPA uses `Off` update mode, so
it only recommends values. The OpenCost prices in
`monitoring/opencost-values.yaml` are illustrative local prices, not a cloud
bill. Adjust them before interpreting savings.

The API accepts timestamped workload measurements at `POST /recommend` and
returns a candidate only when there are at least 20 samples and the current
latency and error SLOs pass. It leaves 30% CPU and 25% memory headroom and
uses VPA suggestions as minimums. The result is advisory. It only proposes
load testing when estimated request cost falls by at least 5%. To create a
snapshot, port-forward the monitoring Prometheus service to localhost:9090,
then run
`python scripts/collect-observations.py --kubeconfig .local/kubeconfig
--context kind-finops`. The resulting `.local/observation.json` contains the
input to send to `/recommend`. The script refuses missing usage or SLO data.

Use `--representative` only after confirming the traffic is representative.
The schema also requires time-zone-aware sample timestamps and records
`observed_requests`. See the runbook for the coverage, freshness, and spike
checks. Once credentials are configured, include the bearer token when
submitting API requests; the dashboard supplies it after you connect.

For witness, supply `--workload witness-app`, `--kubeconfig
.local/witness.kubeconfig`, and `--context kind-witness`. To submit the
snapshot while the application Service is forwarded to port 8000:

```powershell
$snapshot = Get-Content .local/observation.json -Raw | ConvertFrom-Json
$body = $snapshot.recommendation_input | ConvertTo-Json -Depth 10
Invoke-RestMethod -Method Post -Uri http://localhost:8000/recommend -ContentType application/json -Body $body
```

Send the nested `recommendation_input` object, rather than the snapshot wrapper.

Copy an approved recommendation's resource requests into
`charts/demo-app/values-candidate.yaml`. A pull request runs the k6 baseline
and candidate comparison in `.github/workflows/validate-candidate.yml`.
The check requires a smaller request, p95 latency below 500 ms, errors below
1%, and no more than 10% latency regression. Store the CI artifacts with the
review. Run `scripts/run-milestone6.ps1` to install Argo CD. Once a Git remote
and immutable registry image exist, supply `-RepositoryUrl`,
`-ImageRepository`, and `-ImageTag` to create the Argo CD Application.
The application has no automatic
sync; an operator reviews and syncs a chosen Git revision. To roll back,
revert the candidate values in Git and sync that revision, then verify the
Deployment rollout and SLOs.

The `publish-image.yml` workflow publishes an image to GitHub Container
Registry on a push to `main`, tagged with the commit SHA. Give Argo CD read
access to the image package if the repository or package is private. The
candidate validation workflow must pass before merging a resource change.

Each milestone starts from an observable result before adding the next technology.
