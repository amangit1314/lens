from lens.pricing import cost_usd

def test_known_model_cost():
    # gpt-4o-mini: 0.15 in / 0.60 out per 1M tokens
    assert cost_usd("gpt-4o-mini", 1_000_000, 1_000_000) == 0.75

def test_partial_tokens():
    assert cost_usd("gpt-4o-mini", 500_000, 0) == 0.075

def test_unknown_model_returns_none():
    assert cost_usd("no-such-model", 100, 100) is None

def test_none_tokens_returns_none():
    assert cost_usd("gpt-4o-mini", None, 50) is None
