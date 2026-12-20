"""Live Groq calibration on ten public, manually labeled UCI examples."""
import io
import os
import tempfile
import urllib.request
import zipfile
from pathlib import Path

import lens
from lens.eval.judge import GroqJudge

URL = "https://archive.ics.uci.edu/static/public/331/sentiment+labelled+sentences.zip"
RUBRIC = ("Pass only if the output correctly classifies the review's sentiment. "
          "The two possible classes are positive and negative.")


def main():
    with urllib.request.urlopen(URL, timeout=30) as response:
        archive = zipfile.ZipFile(io.BytesIO(response.read()))
    rows = archive.read("sentiment labelled sentences/yelp_labelled.txt").decode().splitlines()
    os.environ["LENS_CAPTURE_PAYLOADS"] = "0"
    judge = GroqJudge()
    errors, disagreements = [], []
    with tempfile.TemporaryDirectory() as folder:
        lens.configure(str(Path(folder) / "judge.db"))
        for index, row in enumerate(rows[:10], 1):
            review, label = row.rsplit("\t", 1)
            if label not in ("0", "1"):
                raise ValueError("unexpected reference label")
            result = judge.score(input=review, output="positive", rubric=RUBRIC)
            if result.error:
                errors.append((index, result.error))
            elif result.passed != (label == "1"):
                disagreements.append(index)
    total = len(rows[:10])
    valid = total - len(errors)
    print(f"{judge.model} available={valid}/{total} errors={errors}")
    print("agreement", f"{valid-len(disagreements)}/{valid}" if valid else "undefined",
          "disagreements", disagreements)
    return int(total != 10 or bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
