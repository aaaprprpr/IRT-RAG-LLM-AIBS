"""Harness transport regression tests. No outside calls or real account credentials."""

import json
from unittest.mock import MagicMock

import pytest

from app import model


@pytest.fixture
def gateway(monkeypatch):
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as td:
        folder = Path(td) / "openai-gateway"
        folder.mkdir()
        (folder / "api-key").write_text("only-a-test-key\n", encoding="utf-8")
        monkeypatch.setenv("DSH_HOME", td)
        monkeypatch.delenv("DSH_OPENAI_GATEWAY_API_KEY", raising=False)
        monkeypatch.setenv("BANK_LLM_URL", "http://invalid.example")
        session = MagicMock()
        monkeypatch.setattr(model.requests, "Session", lambda: session)
        client = session.__enter__.return_value
        yield client


SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}


def response(client, content, route=model.ROUTE):
    reply = client.post.return_value
    payload = {"model": route, "choices": [{"message": {"content": content}, "finish_reason": "stop"}]}
    reply.status_code = 200
    reply.text = json.dumps(payload)
    reply.json.return_value = payload
    return reply


@pytest.mark.parametrize("solver", [False, True])
def test_only_deepseek_account_and_no_secret_in_export(gateway, solver):
    audit = []
    response(gateway, '```json\n{"ok":true}\n```')
    assert model.complete("check", SCHEMA, solver=solver, audit=audit) == {"ok": True}
    args, kwargs = gateway.post.call_args
    assert args[0] == f"http://127.0.0.1:{model.PORT}/v1/chat/completions"
    assert kwargs["headers"]["Authorization"] == "Bearer only-a-test-key"
    assert gateway.trust_env is False and not kwargs["allow_redirects"]
    assert kwargs["json"]["model"] == "deepseek-account/deepseek-flash"
    assert "seed" not in kwargs["json"]
    assert "only-a-test-key" not in json.dumps(audit)


def test_reject_unexpected_model_invalid_schema_and_redirect(gateway):
    response(gateway, '{"ok":true}', "aggregate/another-model")
    with pytest.raises(RuntimeError, match="模型"):
        model.complete("check", SCHEMA)
    response(gateway, '{"ok":"yes"}')
    with pytest.raises(RuntimeError, match="JSON"):
        model.complete("check", SCHEMA)
    reply = response(gateway, '{"ok":false}')
    reply.status_code = 302
    with pytest.raises(RuntimeError, match="302"):
        model.complete("check", SCHEMA)
    assert gateway.post.call_count == 3


def test_missing_key_never_runs_other_models(gateway, monkeypatch):
    monkeypatch.setenv("DSH_HOME", "does-not-exist")
    assert not model.status()["available"]
    with pytest.raises(RuntimeError, match="密钥"):
        model.complete("check", SCHEMA)
    gateway.post.assert_not_called()
