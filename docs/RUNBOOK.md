# Operator runbook

This project demonstrates a complete local FinOps review workflow on kind.
It estimates resource reservation costs; it does not claim realized cloud
savings. The application has one replica and SQLite history. Viewer and
reviewer credentials are shared roles, not individual user accounts.

## Start and inspect

Run commands from the repository root in PowerShell. Docker Desktop must be
running. Use the project kubeconfig explicitly to avoid modifying another
cluster.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
powershell -ExecutionPolicy Bypass -File scripts/run-milestone2.ps1 -Witness
powershell -ExecutionPolicy Bypass -File scripts/run-milestone3.ps1 -Witness
.\.venv\Scripts\python.exe scripts/configure-local-access.py --kubeconfig .local/witness.kubeconfig --context kind-witness
.\.tools\helm.exe --kubeconfig .local/witness.kubeconfig --kube-context kind-witness -n demo upgrade witness-app charts/demo-app --reset-then-reuse-values --set persistence.enabled=true --set-string auth.existingSecret=finops-access --wait
kubectl --kubeconfig .local/witness.kubeconfig --context kind-witness -n demo port-forward service/witness-app 8000:80
```

On an existing installation, milestone 1 rebuilds the application without
reinstalling monitoring. The scripts merge new chart defaults with saved Helm
settings. Persistence uses a PVC and Recreate deployment strategy: expect a
short interruption during rollout. Without persistence, history is temporary
and is lost on pod replacement. Back up history before deleting the cluster
or its PVC. SQLite backups should use its backup API, not a live file copy.

Open `http://localhost:8000`. Retrieve the needed token from the ignored local
file `.local/access.json` in your editor and paste it into the dashboard.
The token stays in page memory and must be entered again after refresh.
The API uses `Authorization: Bearer <token>`. When no tokens are configured,
local advisory analysis is available but reviewer actions are disabled.
Do not commit the access file, kubeconfigs, or generated Secrets.

Health and work routes are public; recommendation records require credentials
when authentication is configured. Viewer credentials can analyze and inspect;
reviewer credentials can also validate, approve, or reject. Audit events record
the authenticated role and state transition. Database access remains an
operator trust boundary. Approval records do not deploy anything.

## Measure and propose

Use a steady load that represents the intended demo traffic. Defaults are
10 requests/second, `/work?iterations=20000`, and a two-minute load test.
`DURATION=8m` extends an observation run; `RATE` changes the arrival rate.
For Windows kind, share the node network to reach the Service:

```powershell
$serviceAddress = kubectl --kubeconfig .local/witness.kubeconfig --context kind-witness -n demo get service witness-app -o 'jsonpath={.spec.clusterIP}'
$loadDirectory = (Resolve-Path load).Path
docker run --rm --network container:witness-control-plane -e "BASE_URL=http://$serviceAddress" -e DURATION=8m -v "${loadDirectory}:/scripts:ro" grafana/k6:0.56.0 run /scripts/work.js
```

While that runs, forward Prometheus in another terminal:

```powershell
kubectl --kubeconfig .local/witness.kubeconfig --context kind-witness -n monitoring port-forward service/monitoring-kube-prometheus-prometheus 9090:9090
```

After at least six minutes of stable traffic, collect and prepare:

```powershell
.\.venv\Scripts\python.exe scripts/collect-observations.py --kubeconfig .local/witness.kubeconfig --context kind-witness --workload witness-app --hours 0.1 --representative --output .local/observation.json
.\.venv\Scripts\python.exe scripts/prepare-candidate.py .local/observation.json
```

`--representative` is an operator confirmation, not an automatic inference.
Six minutes is enough for a controlled demo, not evidence of daily or weekly
production behavior. Include relevant traffic peaks and startup behavior in
real evaluations. The API rejects fewer than 20 samples, less than five minutes
of coverage, gaps over two minutes, repeated timestamps, a latest sample older
than three minutes, samples older than 24 hours, and unconfirmed or insufficient
traffic. Timestamps require time zones. Schema version is 1.

Sizing uses p95 plus headroom, observed peak guards, VPA minimums, fixed floors,
and a maximum 50% reduction per iteration. Both SLOs must pass and estimated
cost reduction must be at least 5%. A blocked recommendation is a successful
safety outcome. Do not edit samples, prices, or thresholds to manufacture
eligibility. Import the snapshot into the dashboard promptly, before it expires.

## Validate and review

Stop the observation load before benchmarking so the baseline and candidate
receive the same traffic. A generated candidate is advisory. Run:

```powershell
.\.venv\Scripts\python.exe scripts/validate-candidate.py --kubeconfig .local/witness.kubeconfig --context kind-witness --cluster witness --release witness-app --candidate-values .local/candidate/values.yaml --observation .local/observation.json --output .local/validation --rollback-drill
```

This uses the live release as baseline, tests both configurations, records
k6 summaries and periodic Metrics Server CPU/memory output, and restores the
original Helm revision even on failure. With `--observation`, eligibility is
checked before benchmarking and resources must match its decision. Without
that argument the runner can test an experimental values file, but the result
does not establish current observation eligibility or reviewer approval.

The gates require at least 100 requests per phase, p95 below 500 ms, errors
below 1%, zero dropped iterations, at least 99% of baseline throughput, at most
10% p95 regression, no resource increase, and at least 5% estimated request
cost reduction. The optional rollback drill deliberately deploys an unavailable
image for up to 25 seconds, restores the previous revision, then runs a 30-second
recovery load. Run it on the isolated demo release.

Inspect `.local/validation/validation.json` and all raw evidence, including
usage snapshots and logs. As reviewer, import the report into the matching
proposed recommendation in the dashboard, then approve for Git review.
Server-side gates recompute the decision to accept load evidence; status labels
inside an uploaded report are not trusted. Evidence is supplied by the trusted
reviewer, not cryptographically attested by CI. Evidence expires after 24 hours.
Restart a Service port-forward after pod replacement.

## GitHub and Argo CD

The remaining external inputs are your Git repository URL and access rights.
Push the project to that repository and set its default branch to `main`.
Require the `unit` and `compare` checks and human review before merging resource
changes. Copy a validated candidate's request values into
`charts/demo-app/values-candidate.yaml` in a pull request and retain its evidence.
Unchanged placeholder values fail the optimization gate intentionally.

GitHub CI builds the app, creates kind, installs Metrics Server, runs the same
comparison and rollback runner, and uploads evidence even when a gate fails.
The publication workflow tests the app and publishes each main revision at
`ghcr.io/<owner>/<repo>:<full-commit-sha>` with a lowercase image name.
Confirm the publication workflow succeeded before supplying that image tag.

Install Argo CD with milestone 6. If it is already installed, use `-SkipInstall`:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/run-milestone6.ps1 -Witness -SkipInstall -RepositoryUrl https://github.com/OWNER/REPO.git -ImageRepository ghcr.io/owner/repo -ImageTag FULL_40_CHARACTER_COMMIT_SHA -GitRevision APPROVED_GIT_REVISION
```

The script validates parameters before changing the cluster, creates a scoped
AppProject, and targets the existing witness release name. The AppProject only
allows the chart's resource types in namespace `demo`. Monitoring, advisory VPA,
PVC history, and the existing `finops-access` Secret remain configured. Create
that Secret before sync. Repository credentials and private registry pull
credentials must be configured separately, outside Git. The chart accepts
`image.pullSecrets` entries such as `{name: registry-access}`.

Review the Argo diff, select the approved revision, and manually sync. Verify:

```powershell
kubectl --kubeconfig .local/witness.kubeconfig --context kind-witness -n argocd get application witness-app -o yaml
kubectl --kubeconfig .local/witness.kubeconfig --context kind-witness -n demo rollout status deployment/witness-app --timeout=120s
kubectl --kubeconfig .local/witness.kubeconfig --context kind-witness -n demo top pods
```

Confirm `status.sync.revision` matches the reviewed Git revision, the image SHA
matches the published package, the pod is ready, history remains available,
Prometheus scrapes the target, and SLOs pass under load. After GitOps adoption,
use Git/Argo for application changes so manual Helm changes do not create drift.

For rollback, revert the candidate values in Git, obtain review, and manually
sync the revert revision. Repeat readiness and load checks. The local Helm
rollback drill proves local recovery behavior; a successful Argo Git-revert
drill is a separate external acceptance gate.

## Production boundary

This is a single-workload local demonstrator with shared-role credentials and
example pricing. A production rollout additionally needs calibrated billing,
longer representative windows, identity-provider authentication, a suitable
multi-user database with backup/recovery, TLS, and organization-specific
approval and deployment controls. No automatic downsizing runs in this project.
