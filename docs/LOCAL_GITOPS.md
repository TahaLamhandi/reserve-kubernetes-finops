# Local GitOps acceptance path

This path verifies Git-driven Argo CD delivery without a hosted account. It
uses a read-only Git daemon on the kind Docker network, an isolated source
repository under `.local/gitops`, source-SHA images loaded into kind, and real
Argo CD sync operations. No host Git server port is published. The application
and Grafana remain accessible through localhost port-forwards.

1. Complete the observation and candidate validation steps in `RUNBOOK.md`.
   Record the fresh recommendation through the API before its input expires.
   Keep its response in `.local/final-proposal.json`, observations in
   `.local/final-observation.json`, generated values in
   `.local/final-candidate/values.yaml`, and the passing validation directory at
   `.local/final-validation/`. The validation must use that observation.
2. Run `powershell -ExecutionPolicy Bypass -File scripts/start-local-git.ps1`.
   Copy its repository URL; the container IP is local to this Docker network.
3. Run `.\.venv\Scripts\python.exe scripts/local-gitops.py --repository-url URL`.

The delivery script records reviewer approval for the authorized local demo,
copies Git-visible source files into an isolated repository, commits them with
the explicit automation identity `FinOps local demonstration`, builds and loads
the source-SHA image, and creates baseline and candidate configuration commits.
No user Git configuration or original repository history is changed.

Argo CD syncs the baseline, then the approved candidate. The script tests the
candidate, syncs back to the baseline Git revision and tests recovery, then
syncs the candidate again and tests the final deployment. Each acceptance load
lasts 30 seconds at 10 requests/second and must satisfy SLO, traffic and resource
gates. A failure restores the baseline through Argo CD. The same resource values
and image are used across the Git rollback and final redeployment.

Raw evidence, revisions, Argo status snapshots and the final receipt are saved
in `.local/final-delivery/`. A successful receipt is persisted through the API
and shown in the control room. Only after verified deployment does the script
copy the approved candidate values into the original chart for GitHub review.

The snapshot bootstrap is intentionally a one-time operation per workspace.
It refuses to overwrite an existing isolated source repository. Keep that
repository for subsequent Git review and Argo operations, or use a fresh clone
for another full bootstrap. Keep the Git server container available while Argo
uses its repository. If its Docker address changes, update both the Argo source
URL and the AppProject source allowlist.

Local acceptance does not prove GitHub Actions execution, GHCR publication,
branch protection, or remote credentials. Connect the intended GitHub repository
to verify those hosted gates separately. The UI distinguishes local Argo CD
delivery from hosted CI instead of marking unexecuted hosted steps as complete.
