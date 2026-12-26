"""Generate advisory candidate files from fresh, representative observations."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps/demo-api"))
from app.decision import RecommendationInput, recommend


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("observation")
    parser.add_argument("--output", default=".local/candidate")
    args = parser.parse_args()
    snapshot = json.loads(Path(args.observation).read_text(encoding="utf-8"))
    decision = recommend(RecommendationInput(**snapshot["recommendation_input"]))
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    (output / "recommendation.json").write_text(json.dumps(decision, indent=2), encoding="utf-8")
    if not decision["approved_for_test"]:
        (output / "values.yaml").unlink(missing_ok=True)
        raise SystemExit(decision["reason"])
    candidate = decision["candidate"]
    (output / "values.yaml").write_text(
        f"# Advisory candidate; requires load validation and human review.\nresources:\n  requests:\n    cpu: {candidate['cpu_millicores']}m\n    memory: {candidate['memory_mib']}Mi\n", encoding="utf-8")
    print(json.dumps(decision, indent=2))


if __name__ == "__main__":
    main()
