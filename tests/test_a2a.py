"""Tests for the stateless, deterministic A2A JSON-RPC 2.0 endpoint (/a2a)."""

from __future__ import annotations

from starlette.testclient import TestClient

from toolbox24_mcp.transports.http import create_http_app


def _make_client(rate_limit_requests: int = 120) -> TestClient:
    app = create_http_app(rate_limit_requests=rate_limit_requests, disable_network_checkers=True)
    return TestClient(app)


def test_a2a_get_returns_agent_card() -> None:
    with _make_client() as client:
        resp = client.get("/a2a")
        assert resp.status_code == 200
        assert resp.headers.get("a2a-version") == "1.0"
        card = resp.json()
        assert card["name"] == "ToolBox24 Metrology Agent"
        assert card["supportedInterfaces"][0]["url"] == "https://www.toolbox24.org/a2a"
        assert card["capabilities"]["streaming"] is False
        assert len(card["skills"]) >= 3


def test_a2a_send_message_text_conversion() -> None:
    with _make_client() as client:
        resp = client.post(
            "/a2a",
            json={
                "jsonrpc": "2.0",
                "id": "req-1",
                "method": "SendMessage",
                "params": {
                    "message": {
                        "role": "ROLE_USER",
                        "messageId": "m-1",
                        "parts": [{"text": "Convert 14.7 psi to pascal"}],
                    }
                },
            },
        )
        assert resp.status_code == 200
        assert resp.headers.get("a2a-version") == "1.0"
        body = resp.json()
        assert body["id"] == "req-1"
        task = body["result"]["task"]
        assert task["status"]["state"] == "TASK_STATE_COMPLETED"
        data_part = task["artifacts"][0]["parts"][1]["data"]
        assert abs(float(data_part["value_exact"]) - 101352.9322) < 0.05
        assert "canonical_url" in data_part["citation"]


def test_a2a_send_message_datapart_conversion_and_calculator() -> None:
    with _make_client() as client:
        # DataPart unit-conversion (v0.3 alias message/send)
        resp = client.post(
            "/a2a",
            json={
                "jsonrpc": "2.0",
                "id": "req-2",
                "method": "message/send",
                "params": {
                    "message": {
                        "role": "ROLE_USER",
                        "parts": [
                            {
                                "data": {
                                    "skill": "unit-conversion",
                                    "value": 100,
                                    "from": "celsius",
                                    "to": "kelvin",
                                }
                            }
                        ],
                    }
                },
            },
        )
        assert resp.status_code == 200
        data_part = resp.json()["result"]["task"]["artifacts"][0]["parts"][1]["data"]
        assert abs(float(data_part["value_exact"]) - 373.15) < 1e-6

        # DataPart engineering-calculator
        resp2 = client.post(
            "/a2a",
            json={
                "jsonrpc": "2.0",
                "id": "req-3",
                "method": "SendMessage",
                "params": {
                    "message": {
                        "role": "ROLE_USER",
                        "parts": [
                            {
                                "data": {
                                    "skill": "engineering-calculator",
                                    "tool": "significant-figures",
                                    "params": {"value": "0.0045020", "round_to": 3},
                                }
                            }
                        ],
                    }
                },
            },
        )
        assert resp2.status_code == 200
        calc_task = resp2.json()["result"]["task"]
        assert calc_task["status"]["state"] == "TASK_STATE_COMPLETED"
        calc_data = calc_task["artifacts"][0]["parts"][1]["data"]
        assert calc_data["significant_figures"] == 5
        assert "canonical_url" in calc_data["citation"]


def test_a2a_input_required_fallback_for_unstructured_text() -> None:
    with _make_client() as client:
        resp = client.post(
            "/a2a",
            json={
                "jsonrpc": "2.0",
                "id": "req-4",
                "method": "SendMessage",
                "params": {
                    "message": {
                        "role": "ROLE_USER",
                        "parts": [{"text": "Tell me a joke about physics"}],
                    }
                },
            },
        )
        assert resp.status_code == 200
        task = resp.json()["result"]["task"]
        assert task["status"]["state"] == "TASK_STATE_INPUT_REQUIRED"
        assert "deterministic" in task["status"]["message"]["parts"][0]["text"].lower()


def test_a2a_stateless_get_task_and_unsupported_stream() -> None:
    with _make_client() as client:
        r_get = client.post(
            "/a2a",
            json={"jsonrpc": "2.0", "id": "req-5", "method": "GetTask", "params": {"id": "tb24-abc"}},
        )
        assert r_get.status_code == 200
        assert r_get.json()["error"]["code"] == -32001

        r_stream = client.post(
            "/a2a",
            json={"jsonrpc": "2.0", "id": "req-6", "method": "SendStreamingMessage", "params": {}},
        )
        assert r_stream.status_code == 200
        assert r_stream.json()["error"]["code"] == -32004


def test_a2a_respects_rate_limiter() -> None:
    with _make_client(rate_limit_requests=2) as client:
        assert client.get("/a2a").status_code == 200
        assert client.get("/a2a").status_code == 200
        assert client.get("/a2a").status_code == 429
