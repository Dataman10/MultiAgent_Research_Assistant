import tomllib
from pathlib import Path

import pytest

from app.llm.client import extract_text
from app.services.evaluation import _parse_score
from app.storage.memory import diff_reports

ROOT = Path(__file__).resolve().parents[1]


def test_extract_text_skips_reasoning_blocks():
    body = {"content": [{"type": "thought", "text": "hmm"}, {"type": "text", "text": "answer"}]}
    assert extract_text(body) == "answer"


def test_extract_text_rejects_empty_reply():
    with pytest.raises(ValueError):
        extract_text({"content": [{"type": "thought", "text": "hmm"}]})


def test_parse_score():
    assert _parse_score("SCORE: 8/10\nfine") == 0.8
    assert _parse_score("no score") is None


def test_diff_needs_two_reports():
    assert diff_reports([], 5) is None


def test_gateway_models():
    config = tomllib.loads((ROOT / "gateway/tensorzero.toml").read_text())
    providers = config["models"]["research_model"]["providers"]
    assert providers["gemini_primary"]["model_name"] == "gemini-3.1-flash-lite"
    assert providers["groq_fallback"]["model_name"] == "openai/gpt-oss-120b"
    for function in config["functions"].values():
        for variant in function["variants"].values():
            assert (ROOT / "gateway" / variant["system_template"]).is_file()
