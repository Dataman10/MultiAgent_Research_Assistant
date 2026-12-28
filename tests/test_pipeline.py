"""End to end through the API and worker, with Redis faked and no AWS, database or LLM."""
import time
from types import SimpleNamespace

import fakeredis
import pytest
from fastapi.testclient import TestClient

import app.agents.graph as graph
import app.main as main
import app.progress as progress
import app.worker as worker
from app.api import routes


@pytest.fixture
def client(monkeypatch):
    config = SimpleNamespace(
        api_key="secret", redis_url="", app_role="all", metrics_namespace="", worker_concurrency=2,
        job_claim_idle_ms=60000, job_max_deliveries=3, stream_key="research:jobs", consumer_group="workers",
        consumer_name="test", result_ttl=60, session_ttl=60, session_max_messages=5,
        session_content_truncate=100, rate_limit_requests=10, rate_limit_window=60, cache_ttl=60,
        cache_similarity_threshold=0.99, agent_report_truncate=1000, agent_max_iterations=2,
    )

    async def nothing(*args, **kwargs):
        return None

    async def ok(*args, **kwargs):
        return True, ""

    verdicts = iter(["NO: add detail", "YES"])

    async def llm(config, function_name, message):
        if message.startswith("Review this report"):
            return next(verdicts)
        return "# Report"

    stages = []
    real_set_progress = worker.set_progress

    async def record(redis, config, job_id, value):
        stages.append(value["stage"])
        await real_set_progress(redis, config, job_id, value)

    monkeypatch.setattr(main, "Config", lambda: config)
    monkeypatch.setattr(main.aioredis, "from_url", lambda *a, **k: fakeredis.FakeAsyncRedis(decode_responses=True))
    for name in ("init_pool", "db_migrate", "close_pool"):
        monkeypatch.setattr(main, name, nothing)
    for name in ("ltm_search", "ltm_search_related", "ltm_store", "ltm_diff", "evaluate_report"):
        monkeypatch.setattr(worker, name, nothing)
    monkeypatch.setattr(worker, "validate_output", ok)
    monkeypatch.setattr(routes, "validate_input", ok)
    monkeypatch.setattr(graph, "llm_call", llm)
    monkeypatch.setattr(worker, "set_progress", record)
    with TestClient(main.app) as test_client:
        test_client.stages = stages
        yield test_client


def test_frontend_is_served(client):
    assert "Research Agent" in client.get("/").text
    for asset in ("css/styles.css", "js/main.js", "js/scene.js", "vendor/three.module.min.js", "vendor/three.core.min.js"):
        assert client.get(f"/static/{asset}").status_code == 200


def test_api_key_is_required(client):
    assert client.post("/research", json={"topic": "x"}).status_code == 401


def test_job_runs_and_reports_each_stage(client):
    headers = {"X-API-Key": "secret"}
    job = client.post("/research", json={"topic": "edge AI"}, headers=headers).json()
    for _ in range(100):
        result = client.get(f"/result/{job['job_id']}", headers=headers).json()
        if result["status"] != "pending":
            break
        time.sleep(0.05)
    assert result["status"] == "done", result
    assert client.stages == ["recall", "search", "summarize", "write", "verify", "write", "verify", "guard"]
