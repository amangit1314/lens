import json
import pytest
from lens.eval.dataset import load_dataset, Case

def test_load_yaml(tmp_path):
    p = tmp_path / "d.yaml"
    p.write_text("- id: a\n  input: hi\n  expected: yo\n- id: b\n  input: bye\n")
    cases = load_dataset(p)
    assert [c.id for c in cases] == ["a", "b"]
    assert cases[0].expected == "yo"
    assert cases[1].expected is None

def test_load_jsonl(tmp_path):
    p = tmp_path / "d.jsonl"
    p.write_text('{"id": "a", "input": "hi"}\n{"id": "b", "input": "bye"}\n')
    assert len(load_dataset(p)) == 2

def test_missing_field_raises(tmp_path):
    p = tmp_path / "d.yaml"
    p.write_text("- id: a\n")
    with pytest.raises(ValueError):
        load_dataset(p)


@pytest.mark.parametrize("data", ["[]", "- {id: a, input: hi}\n- {id: a, input: bye}"])
def test_invalid_baseline(tmp_path, data):
    path = tmp_path / "cases.yaml"
    path.write_text(data)
    with pytest.raises(ValueError, match="unique IDs"):
        load_dataset(path)
