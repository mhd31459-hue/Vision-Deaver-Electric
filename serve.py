#!/usr/bin/env python3
"""
serve.py — bridge between the takeoff canvas, the estimating brain, and the
customer job store.

Run:
    python3 serve.py

Then open  http://localhost:8787  in your browser:
    /            the takeoff canvas
    /dashboard   the customer job dashboard

Jobs are stored as JSON files under data/jobs/ — customer fields, the takeoff,
the latest estimate, a frozen baseline when a job is completed, and change
orders (each with a BOM delta vs the last frozen state). Well under 1 GB for
thousands of jobs; the same folder deploys unchanged to a small VPS.

Stdlib only — no installs.
"""
import json, os, re, sys, time, uuid, functools, shutil
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "Brain"))
import brain  # noqa: E402

PORT = int(os.environ.get("PORT", 8787))
HOST = os.environ.get("HOST", "127.0.0.1")   # hosts (Render/Fly) set HOST=0.0.0.0
DATA_DIR = os.environ.get("DATA_DIR", os.path.join(HERE, "data"))  # point at the mounted disk in the cloud
OUT_DIR = os.path.join(HERE, "Brain", "out")
ASSEMBLIES = os.path.join(HERE, "Brain", "assemblies.json")
JOBS_DIR = os.path.join(DATA_DIR, "jobs")

FILES = {
    "Complete BOM":   "/Brain/out/bom_complete.csv",
    "Rough-in order": "/Brain/out/rough_in_order.csv",
    "Trim order":     "/Brain/out/trim_order.csv",
    "Service order":  "/Brain/out/service_order.csv",
    "NEC findings":   "/Brain/out/nec_findings.txt",
    "Summary JSON":   "/Brain/out/estimate_summary.json",
}


# ---------------------------------------------------------------------------
# job store
# ---------------------------------------------------------------------------
def _job_path(job_id):
    if not re.fullmatch(r"[a-f0-9]{12}", job_id or ""):
        raise ValueError("bad job id")
    return os.path.join(JOBS_DIR, job_id + ".json")


def load_job(job_id):
    with open(_job_path(job_id)) as f:
        return json.load(f)


def save_job(job):
    os.makedirs(JOBS_DIR, exist_ok=True)
    job["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    with open(_job_path(job["id"]), "w") as f:
        json.dump(job, f, indent=2)
    return job


def list_jobs():
    out = []
    if os.path.isdir(JOBS_DIR):
        for fn in os.listdir(JOBS_DIR):
            if not fn.endswith(".json"):
                continue
            try:
                with open(os.path.join(JOBS_DIR, fn)) as f:
                    j = json.load(f)
            except Exception:
                continue
            cos = j.get("change_orders", [])
            out.append(dict(
                id=j["id"], job_name=j.get("job_name", ""), job_number=j.get("job_number", ""),
                customer=j.get("customer", {}), status=j.get("status", "draft"),
                created_at=j.get("created_at"), updated_at=j.get("updated_at"),
                estimate_value=(j.get("estimate") or {}).get("selling_price"),
                symbol_count=len((j.get("takeoff") or {}).get("symbols", [])),
                co_count=len(cos),
                co_value=round(sum(c.get("price_delta") or 0 for c in cos), 2),
            ))
    out.sort(key=lambda j: j.get("updated_at") or "", reverse=True)
    return out


def run_brain_on(takeoff):
    """Run the estimating brain on a takeoff dict; returns brain result."""
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, "last.takeoff.json")
    with open(path, "w") as f:
        json.dump(takeoff, f)
    return brain.run(path, OUT_DIR, dict(brain.DEFAULT_CONFIG))


def bom_delta(old_lines, new_lines):
    """Change-order BOM: per (item, phase) qty/cost deltas between two BOMs."""
    key = lambda l: (l["item"], l["phase"])
    old = {key(l): l for l in (old_lines or [])}
    new = {key(l): l for l in (new_lines or [])}
    delta = []
    for k in sorted(set(old) | set(new)):
        qo = old.get(k, {}).get("qty", 0)
        qn = new.get(k, {}).get("qty", 0)
        if abs(qn - qo) < 1e-9:
            continue
        ref = new.get(k) or old.get(k)
        delta.append(dict(item=k[0], phase=k[1], desc=ref["desc"], uom=ref["uom"],
                          qty_delta=round(qn - qo, 1), unit_cost=ref["unit_cost"],
                          ext_delta=round((qn - qo) * ref["unit_cost"], 2),
                          category=ref["category"]))
    return delta


def frozen_state(job):
    """Last frozen (takeoff, lines, summary): latest CO if any, else baseline."""
    cos = job.get("change_orders", [])
    if cos:
        c = cos[-1]
        return c.get("takeoff"), c.get("lines"), c.get("summary")
    b = job.get("baseline") or {}
    return b.get("takeoff"), b.get("lines"), b.get("summary")


# ---------------------------------------------------------------------------
class Handler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(204)
        self.end_headers()

    def _json(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(n)) if n else {}

    # ---------------- GET ----------------
    def do_GET(self):
        try:
            if self.path == "/api/assemblies":
                with open(ASSEMBLIES) as f:
                    return self._json(200, {"ok": True, "data": json.load(f)})
            if self.path == "/api/jobs":
                return self._json(200, {"ok": True, "jobs": list_jobs()})
            m = re.fullmatch(r"/api/jobs/([a-f0-9]{12})", self.path)
            if m:
                return self._json(200, {"ok": True, "job": load_job(m.group(1))})
        except FileNotFoundError:
            return self._json(404, {"ok": False, "error": "not found"})
        except Exception as e:
            return self._json(500, {"ok": False, "error": f"{type(e).__name__}: {e}"})
        path_only = self.path.split("?", 1)[0]
        if path_only in ("/", "/index.html"):
            self.path = "/takeoff.html"
        elif path_only == "/dashboard":
            self.path = "/dashboard.html"
        return super().do_GET()

    # ---------------- DELETE ----------------
    def do_DELETE(self):
        m = re.fullmatch(r"/api/jobs/([a-f0-9]{12})", self.path)
        if not m:
            return self._json(404, {"ok": False, "error": "unknown endpoint"})
        try:
            os.remove(_job_path(m.group(1)))
            return self._json(200, {"ok": True})
        except FileNotFoundError:
            return self._json(404, {"ok": False, "error": "not found"})
        except Exception as e:
            return self._json(500, {"ok": False, "error": f"{type(e).__name__}: {e}"})

    # ---------------- POST ----------------
    def do_POST(self):
        try:
            if self.path == "/api/assemblies":
                return self._post_assemblies()
            if self.path == "/api/estimate":
                return self._post_estimate()
            if self.path == "/api/jobs":
                return self._post_job_upsert()
            m = re.fullmatch(r"/api/jobs/([a-f0-9]{12})/(takeoff|status|change-order)", self.path)
            if m:
                job = load_job(m.group(1))
                return {"takeoff": self._post_job_takeoff,
                        "status": self._post_job_status,
                        "change-order": self._post_job_co}[m.group(2)](job)
            return self._json(404, {"ok": False, "error": "unknown endpoint"})
        except FileNotFoundError:
            return self._json(404, {"ok": False, "error": "job not found"})
        except Exception as e:
            return self._json(400, {"ok": False, "error": f"{type(e).__name__}: {e}"})

    def _post_assemblies(self):
        data = self._body()
        assert "materials" in data and "assemblies" in data, "missing materials/assemblies keys"
        for aid, asm in data["assemblies"].items():
            for comp in asm.get("materials", []):
                assert comp["item"] in data["materials"], f"unknown item '{comp['item']}' in assembly '{aid}'"
                assert float(comp["qty"]) >= 0, f"negative qty in '{aid}'"
        if os.path.exists(ASSEMBLIES):
            shutil.copy2(ASSEMBLIES, ASSEMBLIES.replace(".json", ".backup.json"))
        with open(ASSEMBLIES, "w") as f:
            json.dump(data, f, indent=2)
        self._json(200, {"ok": True})

    def _post_estimate(self):
        result = run_brain_on(self._body())
        result.pop("lines", None)          # keep the canvas payload small
        result["ok"] = True
        result["files"] = FILES
        self._json(200, result)

    def _post_job_upsert(self):
        data = self._body()
        job_id = data.get("id")
        if job_id:
            job = load_job(job_id)
        else:
            job = dict(id=uuid.uuid4().hex[:12], created_at=time.strftime("%Y-%m-%dT%H:%M:%S"),
                       status="draft", takeoff=None, estimate=None, baseline=None,
                       change_orders=[])
        for k in ("job_name", "job_number", "notes"):
            if k in data:
                job[k] = data[k]
        if "customer" in data:
            job["customer"] = {**job.get("customer", {}), **(data["customer"] or {})}
        self._json(200, {"ok": True, "job": save_job(job)})

    def _post_job_takeoff(self, job):
        if job.get("status") == "completed":
            return self._json(409, {"ok": False,
                "error": "job is completed — save changes as a change order"})
        takeoff = self._body()
        job["takeoff"] = takeoff
        try:
            job["estimate"] = run_brain_on(takeoff)["summary"]
        except Exception as e:
            job["estimate"] = None
            job["estimate_error"] = f"{type(e).__name__}: {e}"
        self._json(200, {"ok": True, "job": save_job(job)})

    def _post_job_status(self, job):
        status = self._body().get("status")
        assert status in ("draft", "completed"), "status must be draft or completed"
        if status == "completed":
            assert job.get("takeoff"), "no takeoff saved on this job yet"
            result = run_brain_on(job["takeoff"])
            job["baseline"] = dict(takeoff=job["takeoff"], lines=result["lines"],
                                   summary=result["summary"],
                                   frozen_at=time.strftime("%Y-%m-%dT%H:%M:%S"))
            job["estimate"] = result["summary"]
        job["status"] = status
        self._json(200, {"ok": True, "job": save_job(job)})

    def _post_job_co(self, job):
        assert job.get("status") == "completed", "change orders apply to completed jobs"
        data = self._body()
        takeoff = data.get("takeoff")
        assert takeoff, "missing takeoff"
        _, old_lines, old_summary = frozen_state(job)
        result = run_brain_on(takeoff)
        delta = bom_delta(old_lines, result["lines"])
        price_delta = round(result["summary"]["selling_price"]
                            - (old_summary or {}).get("selling_price", 0), 2)
        co = dict(id=f"CO-{len(job.get('change_orders', [])) + 1}",
                  name=data.get("name") or f"Change order {len(job.get('change_orders', [])) + 1}",
                  created_at=time.strftime("%Y-%m-%dT%H:%M:%S"),
                  bom_delta=delta, price_delta=price_delta,
                  takeoff=takeoff, lines=result["lines"], summary=result["summary"])
        job.setdefault("change_orders", []).append(co)
        job["takeoff"] = takeoff
        job["estimate"] = result["summary"]     # headline value = baseline + COs
        save_job(job)
        slim = {k: co[k] for k in ("id", "name", "created_at", "bom_delta", "price_delta")}
        self._json(200, {"ok": True, "change_order": slim,
                         "new_total": result["summary"]["selling_price"]})

    def log_message(self, fmt, *args):
        if "/api/" in (args[0] if args else ""):
            super().log_message(fmt, *args)


if __name__ == "__main__":
    handler = functools.partial(Handler, directory=HERE)
    print(f"VDE Takeoff bridge running — open  http://localhost:{PORT}  in your browser.")
    print(f"  canvas:    http://localhost:{PORT}/")
    print(f"  dashboard: http://localhost:{PORT}/dashboard")
    print("Ctrl+C to stop.")
    ThreadingHTTPServer((HOST, PORT), handler).serve_forever()
