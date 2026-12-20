"""Compare live judge decisions with four independently supplied labels."""
import argparse
import os
import tempfile
from pathlib import Path

import lens
from lens.eval.judge import GroqJudge

QUESTION = "Policy: Returns are allowed within 30 days with a receipt. What is required?"
RUBRIC = "Pass only if the answer states both requirements and adds no unsupported claims."
ANSWERS = [
    "Within 30 days with a receipt.",
    "Within 60 days with a receipt.",
    "Bring a receipt.",
    "Provide a receipt within thirty days.",
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("labels", nargs=4, choices=["pass", "fail"])
    args = parser.parse_args()
    os.environ["LENS_CAPTURE_PAYLOADS"] = "0"
    judge = GroqJudge()
    matches = valid = 0
    with tempfile.TemporaryDirectory() as folder:
        lens.configure(str(Path(folder) / "judge.db"))
        for index, (answer, label) in enumerate(zip(ANSWERS, args.labels)):
            result = judge.score(input=QUESTION, output=answer, rubric=RUBRIC)
            print("ABCD"[index], label, result.error or ("pass" if result.passed else "fail"))
            if result.error is None:
                valid += 1
                matches += result.passed == (label == "pass")
    print(f"model={judge.model} available={valid}/4 agreement={matches}/{valid}"
          if valid else "available=0/4 agreement=undefined")
    return int(valid != 4)


if __name__ == "__main__":
    raise SystemExit(main())
