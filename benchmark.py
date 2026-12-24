"""Load checked fixtures and optionally evaluate live tool routing."""
import argparse
import csv
import os
from pathlib import Path


def cases():
    with Path(__file__).with_name("benchmark.csv").open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def observed(frame, case):
    if case["filter_column"]:
        frame = frame[frame[case["filter_column"]] == case["filter_value"]]
    if len(frame) != 1:
        raise ValueError("Expected exactly one matching evidence row.")
    return float(frame.iloc[0][case["result_column"]])


def main():
    from assistant import ask
    from generate import DB, build

    parser = argparse.ArgumentParser(description="Run a paid live tool-routing evaluation.")
    parser.add_argument("--limit", type=int, default=30)
    args = parser.parse_args()
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        parser.error("Set OPENAI_API_KEY before running the live evaluation.")
    if not DB.exists():
        build()
    sample = cases()[:args.limit]
    passed = 0
    for case in sample:
        answer = ask(case["question"], key, os.getenv("OPENAI_MODEL", "gpt-4.1-mini"))
        matches = [
            item for item in answer.evidence
            if (item.metric, item.start, item.end) == (case["metric"], case["start"], case["end"])
        ]
        correct = any(abs(observed(item.table, case) - float(case["expected"])) < .001 for item in matches)
        passed += correct
        print(f"{'PASS' if correct else 'REVIEW'} | {case['question']} | {answer.text}")
    print(f"{passed}/{len(sample)} correct evidence routes. Review the answer text separately.")
    return 0 if passed == len(sample) else 1


if __name__ == "__main__":
    raise SystemExit(main())
