import os
import subprocess
import sys
from pathlib import Path

def test_example_eval_runs(tmp_path, monkeypatch):
    monkeypatch.setenv("LENS_JUDGE", "stub")
    root = Path(__file__).parent.parent
    db = str(tmp_path / "t.db")
    proc = subprocess.run([
        sys.executable, "-m", "lens.cli", "eval",
        str(root / "examples/demo_spec.py"),
        "--dataset", str(root / "examples/demo_dataset.yaml"),
        "--db", db,
    ], env={**os.environ, "PYTHONPATH": str(root / "src")},
        capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr  # deterministic fake target: always 2/2
    assert "2/2" in proc.stdout
    assert "report:" in proc.stdout
    assert Path(db).exists()
