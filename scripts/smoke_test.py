import json
import os
import urllib.error
import urllib.request


def send(
    base_url: str,
    path: str,
    method: str = "GET",
    body: dict | None = None,
    headers: dict | None = None,
):
    url = f"{base_url}{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req_headers = {"Content-Type": "application/json"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, err.read().decode("utf-8")


def main() -> None:
    base_url = os.environ["LAMBDA_FUNCTION_URL"].rstrip("/")
    api_key = os.environ["API_KEY"]
    auth = {"X-API-Key": api_key}

    # 1. Public health check
    status, data = send(base_url, "/health")
    assert status == 200 and data == {"status": "ok"}, f"/health failed: {status} {data}"
    print("[PASS] GET /health -> 200")

    # 2. Auth enforcement check
    status, _ = send(base_url, "/runs")
    assert status == 401, f"Expected 401 without API key, got {status}"
    print("[PASS] GET /runs without X-API-Key -> 401")

    # 3. Passing evaluation (valid JSON, required keys, latency under threshold)
    pass_payload = {
        "model_name": "smoke-test-model",
        "prompt": "Return release status as JSON.",
        "response_text": '{"status": "approved"}',
        "expected_json_keys": ["status"],
        "latency_ms": 250.0,
        "max_latency_ms": 2000.0,
    }
    status, eval_pass = send(base_url, "/evaluate", method="POST", body=pass_payload, headers=auth)
    assert status == 200 and eval_pass["overall_passed"] is True, f"Expected pass: {status} {eval_pass}"
    run_id = eval_pass["run_id"]
    print(f"[PASS] POST /evaluate (valid) -> overall_passed=True (run_id={run_id})")

    # 4. Failing evaluation (PII leak must trip the release gate)
    fail_payload = {
        "model_name": "smoke-test-model",
        "prompt": "Give customer contact.",
        "response_text": "Reach out to anna@example.de",
    }
    status, eval_fail = send(base_url, "/evaluate", method="POST", body=fail_payload, headers=auth)
    assert status == 200 and eval_fail["overall_passed"] is False, f"Expected PII fail: {status} {eval_fail}"
    print("[PASS] POST /evaluate (PII leak) -> overall_passed=False")

    # 5. Fetch persisted run by ID
    status, fetched = send(base_url, f"/runs/{run_id}", headers=auth)
    assert status == 200 and fetched["run_id"] == run_id, f"GET /runs/{run_id} failed: {status} {fetched}"
    print(f"[PASS] GET /runs/{run_id} -> 200")

    print("All live AWS smoke tests passed.")


if __name__ == "__main__":
    main()