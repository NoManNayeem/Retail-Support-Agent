"""Deploy one commit to Render, check it, and roll back by itself if the check fails.

  python scripts/render_deploy.py deploy <commit-sha>
  python scripts/render_deploy.py rollback            to the previous good deploy
Needs RENDER_API_KEY, RENDER_SERVICE_ID, LIVE_URL. Standard library only.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

API = f"https://api.render.com/v1/services/{os.environ['RENDER_SERVICE_ID']}"
LIVE = os.environ["LIVE_URL"].rstrip("/")
FAILED = {"build_failed", "update_failed", "canceled", "pre_deploy_failed"}


def call(method, url, body=None, headers=None, timeout=60):
    req = urllib.request.Request(url, json.dumps(body).encode() if body is not None else None, {"content-type": "application/json", "accept": "application/json", **(headers or {})}, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def render(method, path, body=None):
    return call(method, API + path, body, {"authorization": f"Bearer {os.environ['RENDER_API_KEY']}"})


def wait_live(deploy_id):
    for _ in range(90):
        s = render("GET", f"/deploys/{deploy_id}")["status"]
        print("deploy", deploy_id, s, flush=True)
        if s == "live":
            return True
        if s in FAILED:
            return False
        time.sleep(10)
    return False


def smoke(sha=None) -> bool:
    """The running version answers, reads its data, refuses a cross-brand question and repeats an answer for a repeat."""
    for _ in range(12):
        try:
            h = call("GET", LIVE + "/healthz", timeout=30)
            if h["ok"] and (not sha or sha.startswith(h["version"])):
                break
        except (urllib.error.URLError, TimeoutError, KeyError):
            pass
        time.sleep(10)
    else:
        print("smoke: never became healthy on the expected version")
        return False
    ev = {"event_id": f"smoke-{int(time.time())}", "tenant": "bytekart", "from": "+8801711000001", "seq": 1, "sent_at": "2026-12-21T10:07:00+06:00", "text": "ORD-2001 er status ki?"}
    a, b = call("POST", LIVE + "/webhook", ev), call("POST", LIVE + "/webhook", ev)
    ok = a["actions"][0]["outcome"] == "no_match" and "monitor" not in a["reply"].lower() and b["duplicate"] and a["reply"] == b["reply"]
    print("smoke:", "ok" if ok else f"FAILED {a}")
    return ok


def previous():
    good = [d["deploy"] for d in render("GET", "/deploys?limit=20") if d["deploy"]["status"] == "deactivated"]
    if not good:
        raise SystemExit("There is no earlier good deploy to return to.")
    return good[0]


def rollback(target=None):
    target = target or previous()
    print("rolling back to", target["id"], target.get("commit", {}).get("id", "")[:12])
    d = render("POST", "/rollback", {"deployId": target["id"]})
    if not (wait_live(d["id"]) and smoke()):
        raise SystemExit("ROLLBACK FAILED: a person is needed now.")
    print("rolled back")


if __name__ == "__main__":
    if sys.argv[1] == "rollback":
        rollback()
    else:
        sha = sys.argv[2]
        live = [d["deploy"] for d in render("GET", "/deploys?limit=20") if d["deploy"]["status"] == "live"]
        d = render("POST", "/deploys", {"commitId": sha})
        if not wait_live(d["id"]):
            raise SystemExit("The deploy failed. Render kept the old version running.")
        if not smoke(sha):
            if live:
                rollback(live[0])
            raise SystemExit("The new version failed its checks.")
        print("released", sha[:12])
