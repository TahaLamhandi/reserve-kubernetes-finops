# REX operator workflow

## Connect and analyze

Build the frontend from the repository root with `npm.cmd ci --prefix frontend`
and `npm.cmd run build --prefix frontend`. Use the same virtual environment
as the demo and run `.\.venv\Scripts\python.exe scripts/start-studio.py --terminal-only`.
REX runs on loopback and executes in the operator's local environment.

1. From **Overview**, select **Get Started**. Run `.\scripts\rex.cmd token` in PowerShell,
   and paste the access token. `.\scripts\rex.cmd contexts` lists local
   contexts in the CLI. On macOS or Linux, use `python scripts/rex.py`.
2. Select a context and namespace. REX uses your existing Kubernetes
   credentials with read permissions on Deployments, ReplicaSets, pods,
   HPAs, available VPAs, and the Argo Application used for delivery. The
   Cluster view reads Nodes and Namespaces when your permissions allow it.
3. Forward your Prometheus service. Use your cluster's actual namespace
   and service name. Choose a free localhost port if 9090 is occupied.

```powershell
kubectl --context my-cluster -n monitoring port-forward svc/monitoring-kube-prometheus-prometheus 9090:9090
```

4. Select the Deployment and container. Choose an observation period
   covering expected peaks, then select **Analyze**. Prometheus needs
   kubelet/cAdvisor CPU and working-set series. REX evaluates the
   current pods, so a recent rollout can leave too little history for a
   favorable recommendation. The report includes a coverage check,
   busiest-replica p95 and peaks, HPA/VPA checks, recent restart and OOM
   indicators, and illustrative monthly CPU and RAM reservation savings.
   When hourly history supports it, REX also estimates next-hour demand
   with a linear trend checked against the last two observed hours.
   Switch between **Cluster**, **Namespace**, and **Workload** to inspect
   real infrastructure. In Workload view, **Current**, **Recommended**,
   and **Compare** change the request visualization for the same pods.
5. In staging, run the same k6 scenario and traffic schedule against both
   configurations with `k6 run --summary-export baseline.json ...` and
   `k6 run --summary-export candidate.json ...`. Import both summary files
   into **Compare**. Configure your Grafana and Argo CD URLs under
   **Integrations**. The local demo at `/lab`
   runs the complete paired test and generates historical Grafana links
   for its own workload.

## Propose and deploy

1. Confirm the selected Deployment is already managed by a single-source
   Argo CD Application with automated sync enabled. Its source should use a
   GitHub repository and track the PR base branch. The CLI accepts an
   explicit Deployment YAML file or a Helm values file listed in Argo CD's
   `helm.valueFiles` as its last values file, with top-level `resources.requests`. Render and test
   the proposed manifest in staging before merging. Helm values precedence
   and custom chart structure can affect the actual result.
2. In **Prepare PR**, upload the current Deployment manifest or Helm values
   file to validate a local YAML preview. Then enter the Argo application and
   namespace, the local checkout, the YAML path relative to the Git repo, and
   the base branch. Use **Check Argo status** to confirm the app is tracked.
3. Sign in with `gh auth login` and configure Git HTTPS authentication with
   `gh auth setup-git` when your repository requires credentials. Copy and
   run **Preview the diff**. REX remeasures the live
   workload and compares its requests with the latest YAML on the tracked
   Git branch. Review the resulting diff. To adjust the proposal, use
   `--cpu` or `--memory` within the measured range. You can include both k6 summary
   paths to attach passed comparison metrics to the review.
4. Make sure your Git author identity is configured. Run the generated
   command ending with `--submit` to push a separate
   branch and open the pull request. Use a repository where you can push
   branches.
5. The team reviews and merges the pull request. Argo CD auto-sync applies
   the new revision. Open **Deploy**, check the application, and compare the
   reported revision with the merge commit. The team can revert the change
   in Git to restore the earlier requests.

The local demo and connected-cluster workflows run in the same application.
REX right-sizes CPU and memory requests for selected Deployment containers.
