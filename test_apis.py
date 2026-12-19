"""
Automated API Test Cases for Campus Complaint & Maintenance Management System
Includes Positive & Negative Test Cases (Requirement: >= 3 test cases, >= 1 negative)

Run while server.py is running:
    python test_apis.py
"""

from getpass import getpass
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from uuid import uuid4

BASE_URL = f"http://127.0.0.1:{os.environ.get('CCMS_PORT', '8090')}"


def request(method: str, path: str, body: dict | None = None, token: str | None = None) -> tuple[int, dict]:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Session-Token"] = token
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(f"{BASE_URL}{path}", data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


def main() -> None:
    admin_email = os.environ.get("CCMS_TEST_ADMIN_EMAIL", "admin@cui.edu.pk")
    admin_password = os.environ.get("CCMS_TEST_ADMIN_PASSWORD") or getpass("Application administrator password: ")
    status, health = request("GET", "/api/health")
    assert status == 200 and health == {"status": "ok", "database": "postgresql"}, (status, health)
    status, response = request("GET", "/api/categories")
    assert status == 200 and response["categories"], (status, response)
    category_id = response["categories"][0]["category_id"]

    suffix = uuid4().hex
    test_email = f"test_{suffix}@cui.edu.pk"
    test_reg = f"TEST/{suffix.upper()}"
    student_password = uuid4().hex

    # Test Case 1 (Negative): Invalid login credentials must return 401
    status, data = request("POST", "/api/login", {"email": test_email, "password": "bad", "role": "student"})
    assert status == 401, f"Expected 401, got {status}: {data}"
    print("[PASS] TC-01 (Negative): Invalid login rejected with 401 Unauthorized.")

    # Test Case 2 (Positive): Student registration + login + complaint submission
    status, data = request(
        "POST",
        "/api/register",
        {
            "full_name": "Test Student",
            "reg_no": test_reg,
            "department": "Software Engineering",
            "email": test_email,
            "password": student_password,
        },
    )
    assert status == 201, f"Register failed: {status} {data}"

    status, login_res = request(
        "POST", "/api/login", {"email": test_email, "password": student_password, "role": "student"}
    )
    assert status == 200 and "token" in login_res, f"Student login failed: {status} {login_res}"
    assert login_res["user"]["role"] == "student" and login_res["user"]["user_id"] == data["user_id"]
    stu_token = login_res["token"]

    # Negative check inside submission: empty fields must fail with 400
    status, bad_comp = request(
        "POST",
        "/api/complaints",
        {"category_id": category_id, "location": "", "priority": "High", "title": "", "description": ""},
        token=stu_token,
    )
    assert status == 400, f"Expected 400 for empty complaint, got {status}: {bad_comp}"
    print("[PASS] TC-02 (Negative): Empty complaint submission rejected with 400 Bad Request.")

    # Positive complaint submission
    status, comp_res = request(
        "POST",
        "/api/complaints",
        {
            "category_id": category_id,
            "location": "CS Lab 1",
            "priority": "High",
            "title": "System keyboard missing keys",
            "description": "Workstation 12 keyboard has broken spacebar and enter keys.",
        },
        token=stu_token,
    )
    assert status == 201, f"Complaint creation failed: {status} {comp_res}"
    complaint_id = comp_res["complaint_id"]
    tracking_code = comp_res["tracking_code"]
    assert tracking_code.startswith("CMP-2026-") and tracking_code.rsplit("-", 1)[1].isdigit()
    query = urllib.parse.urlencode({"q": tracking_code.lower(), "status": "Pending"})
    status, listing = request("GET", f"/api/complaints?{query}", token=stu_token)
    assert status == 200 and [item["complaint_id"] for item in listing["complaints"]] == [complaint_id]
    status, detail = request("GET", f"/api/complaints/{complaint_id}", token=stu_token)
    assert status == 200 and detail["complaint"]["tracking_code"] == tracking_code
    assert detail["history"][0]["new_status"] == "Pending"
    print(f"[PASS] TC-03 (Positive): Student registered, signed in, submitted, and tracked {tracking_code}.")

    # Test Case 4 (Positive): Admin login + status update + summary verification
    status, admin_login = request(
        "POST", "/api/login", {"email": admin_email, "password": admin_password, "role": "admin"}
    )
    assert status == 200 and admin_login["user"]["role"] == "admin", f"Admin login failed: {status} {admin_login}"
    admin_token = admin_login["token"]
    status, before = request("GET", "/api/summary", token=admin_token)
    assert status == 200 and before["statuses"]["Pending"] >= 1, (status, before)

    status, upd = request(
        "PUT",
        f"/api/complaints/{complaint_id}/status",
        {"status": "Resolved", "remarks": "Keyboard replaced by lab attendant."},
        token=admin_token,
    )
    assert status == 200, f"Status update failed: {status} {upd}"

    status, detail = request("GET", f"/api/complaints/{complaint_id}", token=stu_token)
    assert status == 200 and detail["complaint"]["status"] == "Resolved"
    assert detail["history"][0]["old_status"] == "Pending" and detail["history"][0]["new_status"] == "Resolved"

    status, summary = request("GET", "/api/summary", token=admin_token)
    assert status == 200 and summary["total"] == before["total"], f"Summary failed: {status} {summary}"
    assert summary["statuses"]["Resolved"] == before["statuses"]["Resolved"] + 1
    assert summary["statuses"]["Pending"] == before["statuses"]["Pending"] - 1
    assert summary["by_category"] == before["by_category"]
    assert summary["by_priority"] == before["by_priority"]
    print("[PASS] TC-04 (Positive): Admin updated complaint status to Resolved and retrieved summary.")
    print("\nAll four API test cases passed against PostgreSQL.")


if __name__ == "__main__":
    main()
