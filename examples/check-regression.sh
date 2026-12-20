#!/usr/bin/env bash
set -eu
examples=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
cd "$work"
export LENS_DB="$work/demo.db" LENS_JUDGE=stub NO_COLOR=1
lens eval "$examples/demo_spec.py" --dataset "$examples/demo_dataset.yaml" > baseline.log
cat baseline.log
sed 's/return "4"/return "five"/' "$examples/demo_spec.py" > broken.py
status=0
lens eval broken.py --dataset "$examples/demo_dataset.yaml" > candidate.log || status=$?
cat candidate.log
test "$status" = 1
grep -q 'Newly failing: math' report-*.html
baseline=$(awk '/^run: / {print $2}' baseline.log)
candidate=$(awk '/^run: / {print $2}' candidate.log)
status=0
lens diff "$candidate" "$baseline" --fail-on-regression || status=$?
test "$status" = 1
echo "Verified math regression. Reports in $work"
