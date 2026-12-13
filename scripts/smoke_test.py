import json
import os
import urllib.error
import urllib.request

BASE_URL = os.environ["LAMBDA_FUNCTION_URL"].rstrip("/")
API_KEY = os.environ["API_KEY"]


def send(path: str, method: str = "GET", body: dict | None = None, headers: dict | None = None):
    url = f"{BASE_URL}{path}"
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
    auth = {"X-API-Key": API_KEY}

    # 1. Public health check
    status, data = send("/health")
    assert status == 200 and data == {"status": "ok"}, f"/health failed: {status} {data}"
    print("[PASS] GET /health -> 200")

    # 2. Auth enforcement check
    status, _ = send("/runs")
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
    status, eval_pass = send("/evaluate", method="POST", body=pass_payload, headers=auth)
    assert status == 200 and eval_pass["overall_passed"] is True, f"Expected pass: {status} {eval_pass}"
    run_id = eval_pass["run_id"]
    print(f"[PASS] POST /evaluate (valid) -> overall_passed=True (run_id={run_id})")

    # 4. Failing evaluation (PII leak must trip the release gate)
    fail_payload = {
        "model_name": "smoke-test-model",
        "prompt": "Give customer contact.",
        "response_text": "Reach out to anna@example.de",
    }
    status, eval_fail = send("/evaluate", method="POST", body=fail_payload, headers=auth)
    assert status == 200 and eval_fail["overall_passed"] is False, f"Expected PII fail: {status} {eval_fail}"
    print("[PASS] POST /evaluate (PII leak) -> overall_passed=False")

    # 5. Fetch persisted run by ID
    status, fetched = send(f"/runs/{run_id}", headers=auth)
    assert status == 200 and fetched["run_id"] == run_id, f"GET /runs/{run_id} failed: {status} {fetched}"
    print(f"[PASS] GET /runs/{run_id} -> 200")

    print("All live AWS smoke tests passed.")


if __name__ == "__main__":
    main()  