"""Client minimal de l'API Qase v1 (https://developers.qase.io)."""
import os
import re

import requests

API = os.environ.get("QASE_API_URL", "https://api.qase.io/v1")
PRIORITY = {"high": 1, "medium": 2, "low": 3}
ID_RE = re.compile(r"^\[(TC-REQ-\d+-\d+)\]")


class Qase:
    def __init__(self, token, project):
        self.project = project
        self.session = requests.Session()
        self.session.headers.update({"Token": token, "accept": "application/json"})

    @classmethod
    def from_env(cls):
        token, project = os.environ.get("QASE_API_TOKEN"), os.environ.get("QASE_PROJECT_CODE")
        if not token or not project:
            return None
        return cls(token, project)

    def _call(self, method, path, **kwargs):
        resp = self.session.request(method, f"{API}{path}", timeout=30, **kwargs)
        if resp.status_code >= 400:
            raise RuntimeError(f"Qase {method} {path} -> {resp.status_code} : {resp.text[:300]}")
        body = resp.json()
        if not body.get("status", True):
            raise RuntimeError(f"Qase {method} {path} : {body}")
        return body.get("result")

    def _paginate(self, path):
        offset = 0
        while True:
            page = self._call("GET", path, params={"limit": 100, "offset": offset})
            yield from page["entities"]
            offset += 100
            if offset >= page["total"]:
                return

    def suites_by_title(self):
        return {s["title"]: s["id"] for s in self._paginate(f"/suite/{self.project}")}

    def create_suite(self, title, description=""):
        return self._call("POST", f"/suite/{self.project}",
                          json={"title": title, "description": description})["id"]

    def cases_by_tc_id(self):
        """Associe 'TC-REQ-xx-yy' -> id Qase à partir du préfixe du titre."""
        mapping = {}
        for case in self._paginate(f"/case/{self.project}"):
            match = ID_RE.match(case["title"])
            if match:
                mapping[match.group(1)] = case["id"]
        return mapping

    def upsert_case(self, existing_id, payload):
        if existing_id:
            self._call("PATCH", f"/case/{self.project}/{existing_id}", json=payload)
            return existing_id
        return self._call("POST", f"/case/{self.project}", json=payload)["id"]

    def create_run(self, title, case_ids, description=""):
        return self._call("POST", f"/run/{self.project}",
                          json={"title": title, "cases": case_ids,
                                "description": description})["id"]

    def add_results(self, run_id, results):
        self._call("POST", f"/result/{self.project}/{run_id}/bulk", json={"results": results})

    def complete_run(self, run_id):
        self._call("POST", f"/run/{self.project}/{run_id}/complete")


def case_payload(case, suite_id, requirement_title):
    steps = [{"action": s["action"], "expected_result": s["expected"]} for s in case["steps"]]
    return {
        "title": f"[{case['id']}] {case['title']}"[:255],
        "description": f"Exigence : {requirement_title}\nType : {case['type']}",
        "preconditions": case.get("preconditions", ""),
        "postconditions": case["expected_result"],
        "priority": PRIORITY.get(case["priority"], 2),
        "automation": 2,  # automatisé
        "suite_id": suite_id,
        "steps": steps,
    }
