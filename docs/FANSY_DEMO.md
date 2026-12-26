# Present Fansy and Reserve

1. Open [Fansy](http://localhost:8000/). Show the electronics catalog and promotions, then add a product to the cart and show the total in DH.
2. Open the [Reserve workspace](http://localhost:8010/experience/). Connect deployment **fansy** in namespace **demo** on **kind-witness**. Run the token command shown on that page and paste the copied reviewer token if asked.
3. From the project folder, run the shopping simulation. Leave the terminal open until it prints **REVIEW** or a validation blocker. The run takes about 12 minutes.

       .\.venv\Scripts\python.exe scripts/run-fansy-traffic.py

4. Open [Lab results](http://localhost:8010/lab#evidence). Compare the live baseline with the tested candidate. Both tests use the same Fansy image and shopping traffic. The smaller requests are tested on **fansy-preview**.
5. Open the graphical Kubernetes view from PowerShell. Paste the one-hour token copied by the launcher. Explore the [Headlamp map](http://localhost:8081/c/kind-witness/map?namespace=demo&group=namespace), then go to **Workloads → Deployments → fansy** to show live pods and rollout status. In the Lab, show the CPU and memory requests under **Live Fansy deployment**.

       .\.venv\Scripts\python.exe scripts/open-cluster.py

6. Select **Apply changes** after reviewing a passing result. Reserve commits the requests to local Git, syncs Argo CD, and verifies the live store under load. Show **Applied and verified** and the live after Grafana window, then refresh the Fansy deployment in Headlamp. **Restore baseline** returns the store to its pre-run requests for another presentation.

The storefront uses illustrative photography and indicative Moroccan prices. The cart calculates totals without taking payments. Reserve's savings use modeled CPU and memory prices. Grafana history depends on Prometheus retention, and the Lab keeps the recorded k6 summary and Kubernetes snapshots.

The eight added catalog photos are in [the Fansy image directory](../apps/demo-api/app/static/fansy/). The built-in image generator made a four-column, two-row sheet of white-background electronics packshots for the monitor, webcam, controller, SSD, hub, router, speakers, and battery. Each product was cropped to its own WebP.

## Set up the storefront on the local witness cluster

Build and deploy Fansy once before starting Reserve. Existing configured witness and monitoring services are used.

    docker build -f apps/demo-api/Dockerfile -t fansy:showcase-v5 apps/demo-api
    .\.tools\kind.exe load docker-image fansy:showcase-v5 --name witness
    .\.tools\helm.exe --kubeconfig .local/witness.kubeconfig --kube-context kind-witness -n demo upgrade --install fansy charts/demo-app -f charts/demo-app/values-fansy.yaml --wait
    npm.cmd run build --prefix frontend
    .\.venv\Scripts\python.exe scripts/start-studio.py --no-browser

Use the starter Helm values to provision the deliberately roomy store baseline. During an approved run, use Reserve's Git and Argo CD controls for the live Fansy revision.
