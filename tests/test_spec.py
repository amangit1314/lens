import pytest
from lens.eval.spec import load_spec

def test_load_spec(tmp_path):
    p = tmp_path / "myspec.py"
    p.write_text(
        "def target(x):\n    return x.upper()\n"
        "scorers = []\n"
        "label = 'demo'\n"
    )
    spec = load_spec(p)
    assert spec.label == "demo"
    assert spec.target("hi") == "HI"
    assert spec.scorers == []

def test_spec_defaults_label_to_stem(tmp_path):
    p = tmp_path / "repo_rag.py"
    p.write_text("def target(x):\n    return x\nscorers = []\n")
    assert load_spec(p).label == "repo_rag"

def test_spec_missing_target_raises(tmp_path):
    p = tmp_path / "bad.py"
    p.write_text("scorers = []\n")
    with pytest.raises(ValueError):
        load_spec(p)
