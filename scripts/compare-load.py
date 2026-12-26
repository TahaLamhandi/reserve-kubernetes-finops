"""Compatibility CLI for the shared application load gates."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'apps/demo-api'))
from app.validation import summary, validate


def metrics(path):
    with open(path, encoding='utf-8') as stream:
        result = summary(json.load(stream))
    # Validate the report independently; use a known reduction for resource gates.
    validate(result, result, [250, 256, 130, 128])
    return result


compare = validate


def main():
    try:
        compare(metrics(sys.argv[1]), metrics(sys.argv[2]), list(map(float, sys.argv[3:7])))
    except (ValueError, KeyError) as error:
        raise SystemExit(str(error))
    print('Candidate passed load and resource gates')


if __name__ == '__main__':
    main()
