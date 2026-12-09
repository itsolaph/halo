"""Frontier API models in the InvariantGym harness, comparable with the Stage E Gate 2A and Stage F arms.

What stays the same as the arms' runs (`invariantgym.halo_eval`, the bundle used for Gate 2A and Stage F):
  - the episode loop itself: `halo_eval.episode` is called unchanged (system prompt of the base arm, no
    --system-extra; up to 3 turns; compiler / test feedback from `protocol.repair_prompt`; the episode ends when
    a file passes on the original contract);
  - the grader (`invariantgym.grader.grade`, template/foundry.toml with dynamic_test_linking = false and the 30M gas
    cap, build 240 s / test 120 s timeouts, fuzz seed 0x1) and the 24 mutants sampled per target;
  - decoding settings: temperature 0.6, max_tokens 16384 per turn, request seed 1000 + 17*seed + turn, and the same
    request body (including `chat_template_kwargs`, which hosted APIs ignore).
What changes: the client talks to a hosted OpenAI-compatible API instead of a local vLLM server, logs each call's
token usage and the gateway's cost, retries infrastructure errors (429/5xx/timeouts) with backoff instead of
scoring them as a no-code turn, and stops starting new episodes when the run's budget would be exceeded.

    export IGYM_API_KEY=...                       # the API key (never written to disk)
    python3 run_frontier.py --model deepseek/deepseek-v4-pro-0813 --label deepseek-v4-pro \
        --targets ../stageE/targets --budget 6 --out runs/gate2a/deepseek-v4-pro

Output in --out: rows.jsonl (append-only while running), extra.jsonl (the rows sorted, same keys as halo_eval's
rows), usage.jsonl (per-episode calls: tokens, cost, finish reason, latency), summary.json. Rerunning the same
command resumes: targets already in rows.jsonl are skipped.

Endpoint failover (--fallback-base-url): when the primary endpoint answers a call with 3 balance/credit errors in a
row, every later call of the run goes to the fallback endpoint (same model slug and request body). Each call, each
usage row and each scored row records the endpoint it ran on (`api`: "nous", "openrouter", or "nous+openrouter" for
an episode whose turns ran on both). If the fallback runs out of credit too, no new episode starts.
"""

from __future__ import annotations

import argparse
import collections
import concurrent.futures as cf
import fcntl
import json
import os
import random
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ORDER_SEED = 20261209       # one fixed target order for every model, so partial runs cover the same prefix
BALANCE_WORDS = ("balance", "credit", "insufficient")


class InfraError(RuntimeError):
    """The API failed for reasons that say nothing about the model (rate limit, 5xx, timeout)."""


def api_label(url: str) -> str:
    host = urllib.parse.urlparse(url).netloc
    return "nous" if "nousresearch" in host else "openrouter" if "openrouter" in host else host


def env_key(name: str) -> str:
    """The key in env var `name`, else its line in $IGYM_ENV_FILE (never printed)."""
    v = os.environ.get(name, "")
    if not v and os.environ.get("IGYM_ENV_FILE"):
        for line in open(os.environ["IGYM_ENV_FILE"]):
            if line.startswith(name + "="):
                v = line.split("=", 1)[1].strip().strip('"').strip("'")
                break
    return v


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--igym", default=str(HERE.parent.parent / "invariantgym"),
                    help="directory holding the invariantgym package (default: competition/invariantgym)")
    ap.add_argument("--base-url", default="https://inference-api.nousresearch.com/v1")
    ap.add_argument("--model", required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--targets", required=True)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--workers", type=int, default=8, help="episodes in flight")
    ap.add_argument("--grade-jobs", type=int, default=4, help="grader calls (forge) running at once, host-wide")
    ap.add_argument("--grade-slots-dir", default=os.path.join(os.environ.get("TMPDIR", "/tmp"), "igym_grade_slots"))
    ap.add_argument("--budget", type=float, required=True, help="USD for this run; no new episode starts past it")
    ap.add_argument("--est-cost", type=float, default=0.05, help="USD per episode assumed before any finished")
    ap.add_argument("--limit", type=int, default=0, help="first N targets of the fixed order")
    ap.add_argument("--extra-body", default="", help="JSON merged into every request body")
    ap.add_argument("--fallback-base-url", default="",
                    help="endpoint for the rest of the run once the primary answers one call with 3 balance/credit "
                         "errors in a row (same model slug unless --fallback-model, same request body)")
    ap.add_argument("--fallback-model", default="")
    ap.add_argument("--fallback-key-env", default="OPENROUTER_API_KEY",
                    help="env var with the fallback endpoint's key (else its line in $IGYM_ENV_FILE)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    sys.path.insert(0, str(Path(a.igym).resolve()))
    from invariantgym import halo_eval
    from invariantgym.grader import extract_solidity, grade as _grade

    key = os.environ.get("IGYM_API_KEY", "")
    if not key:
        sys.exit("IGYM_API_KEY is not set")
    extra_body = json.loads(a.extra_body) if a.extra_body else {}
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    tl = threading.local()   # per-episode API call log (each episode runs in one worker thread)

    # Grading runs on this machine: cap concurrent forge runs so build/test timeouts behave as on the GPU hosts.
    # The cap is shared by every run_frontier process on the host (flock slots), so parallel model runs add up to
    # at most --grade-jobs forge runs at a time.
    slots_dir = Path(a.grade_slots_dir)
    slots_dir.mkdir(parents=True, exist_ok=True)
    glock = threading.Lock()

    def gated_grade(*args, **kw):
        while True:
            for i in range(a.grade_jobs):
                fd = os.open(slots_dir / f"slot{i}", os.O_RDWR | os.O_CREAT, 0o600)
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    os.close(fd)
                    continue
                try:
                    t0 = time.time()
                    g = _grade(*args, **kw)
                    rec = {"target_id": args[1].target_id, "turn": len(getattr(tl, "calls", [])) - 1,
                           "stage": g.stage, "killed": len(g.killed), "secs": g.secs,
                           "wall": round(time.time() - t0, 1), "timed_out": g.feedback.startswith("Timed out"),
                           "load1": round(os.getloadavg()[0], 1)}
                    with glock, (out / "grades.jsonl").open("a") as f:
                        f.write(json.dumps(rec) + "\n")
                    return g
                finally:
                    fcntl.flock(fd, fcntl.LOCK_UN)
                    os.close(fd)
            time.sleep(0.25)

    halo_eval.grade = gated_grade

    class APIClient(halo_eval.Client):
        def __init__(self):
            super().__init__(a.base_url, a.model, key)
            self.spent = 0.0
            self.lock = threading.Lock()
            self.api = api_label(a.base_url)
            self.primary_api = self.api
            self.fallback = None
            if a.fallback_base_url:
                fkey = env_key(a.fallback_key_env)
                if not fkey:
                    sys.exit(f"--fallback-base-url is set but {a.fallback_key_env} is not")
                self.fallback = (a.fallback_base_url.rstrip("/") + "/chat/completions", a.fallback_model or a.model,
                                 fkey, api_label(a.fallback_base_url))
            self.switched = None        # {"at": UTC time, "episodes_done": n} once the run moved to the fallback
            self.out_of_credit = False  # every endpoint answered with balance errors: start no new episode

        def switch_to_fallback(self):
            with self.lock:
                if self.fallback and self.url != self.fallback[0]:
                    self.url, self.model, self.key, self.api = self.fallback
                    self.switched = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                     "episodes_done": n_done[0]}
                    self._count("switched_to_fallback")
                    print(f"switching to the fallback endpoint ({self.api}) after balance errors", flush=True)

        def chat(self, messages, max_tokens, temperature, seed):
            # Same body as halo_eval.Client.chat (thinking flag included), plus --extra-body if given.
            think = os.environ.get("IGYM_THINKING", "0") == "1"
            errors, bad_request, balance = [], 0, collections.Counter()
            for attempt in range(10):
                with self.lock:   # the endpoint can change between attempts (failover)
                    url, model, api_key, api = self.url, self.model, self.key, self.api
                body = {"model": model, "messages": messages, "max_tokens": max_tokens,
                        "temperature": temperature, "seed": seed, "chat_template_kwargs": {"enable_thinking": think},
                        **extra_body}
                data = json.dumps(body).encode()
                headers = {"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"}
                t0 = time.time()
                try:
                    req = urllib.request.Request(url, data=data, headers=headers)
                    with urllib.request.urlopen(req, timeout=self.timeout) as r:
                        resp = json.loads(r.read())
                    ch = resp["choices"][0]
                except urllib.error.HTTPError as e:
                    txt = e.read().decode(errors="replace")[:500]
                    errors.append({"http": e.code, "body": txt, "secs": round(time.time() - t0, 1), "api": api})
                    self._count(f"http_{e.code}")
                    if any(w in txt.lower() for w in BALANCE_WORDS):
                        balance[url] += 1
                        if balance[url] >= 3:
                            if self.fallback and url != self.fallback[0]:
                                self.switch_to_fallback()
                                continue
                            self.out_of_credit = True
                            self._count("out_of_credit")
                            raise InfraError(json.dumps(errors[-3:]))
                    infra_words = ("rate", "credit", "balance", "quota", "insufficient", "overload", "capacity")
                    if e.code in (400, 413, 422) and not any(w in txt.lower() for w in infra_words):
                        bad_request += 1
                        if bad_request >= 3:   # deterministic rejection of this request: a refusal / no answer
                            self._count("rejected_request")
                            tl.calls.append({"turn": len(tl.calls), "seed": seed, "rejected": True, "errors": errors,
                                             "api": api})
                            return ""
                        time.sleep(5)
                        continue
                    time.sleep(min(120, 10 * 2 ** attempt))
                    continue
                except Exception as e:  # noqa: BLE001 - network, timeout, malformed JSON: infrastructure
                    errors.append({"error": f"{type(e).__name__}: {str(e)[:300]}", "secs": round(time.time() - t0, 1),
                                   "api": api})
                    self._count("request_error")
                    time.sleep(min(120, 10 * 2 ** attempt))
                    continue
                msg = ch.get("message") or {}
                content = msg.get("content") or ""
                if isinstance(content, list):   # content parts: keep the text, as a chat UI would show it
                    content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
                    self._count("content_parts")
                u = resp.get("usage") or {}
                cd = u.get("completion_tokens_details") or {}
                pd = u.get("prompt_tokens_details") or {}
                cost = float(u.get("cost") or 0.0)
                has_code = extract_solidity(content) is not None if content else False
                rec = {"turn": len(tl.calls), "seed": seed, "finish": ch.get("finish_reason"),
                       "prompt_tokens": u.get("prompt_tokens", 0), "completion_tokens": u.get("completion_tokens", 0),
                       "reasoning_tokens": cd.get("reasoning_tokens", 0) or 0,
                       "cached_tokens": pd.get("cached_tokens", 0) or 0, "cost": cost,
                       "cost_source": (u.get("cost_details") or {}).get("source"),
                       "content_chars": len(content), "has_code": has_code,
                       "reasoning_chars": len(msg.get("reasoning") or msg.get("reasoning_content") or ""),
                       "served_model": resp.get("model"), "secs": round(time.time() - t0, 1), "errors": errors,
                       "api": api, "upstream_provider": resp.get("provider")}
                if not has_code:
                    rec["content_head"] = content[:600]
                    rec["content_tail"] = content[-300:] if len(content) > 600 else ""
                tl.calls.append(rec)
                with self.lock:
                    self.spent += cost
                self._count(f"finish_{ch.get('finish_reason')}", *([] if content.strip() else ["empty_content"]))
                return content
            self._count("gave_up")
            raise InfraError(json.dumps(errors[-3:]))

    client = APIClient()

    files = sorted(Path(a.targets).glob("*.json"))
    random.Random(ORDER_SEED).shuffle(files)
    if a.limit:
        files = files[:a.limit]
    rows_path, usage_path = out / "rows.jsonl", out / "usage.jsonl"
    done_ids = set()
    if rows_path.exists():
        for line in rows_path.read_text().splitlines():
            done_ids.add(json.loads(line)["target_id"])
    if usage_path.exists():
        for line in usage_path.read_text().splitlines():
            u = json.loads(line)
            client.spent += u["cost"]   # every logged episode, kept or not
    todo = [f for f in files if f.stem not in done_ids]
    print(f"{a.label}: {len(files)} targets, {len(done_ids)} done, {len(todo)} to run, spent ${client.spent:.3f}",
          flush=True)

    wlock = threading.Lock()
    n_done = [len(done_ids)]
    infra_failed = []

    def run_one(path: Path):
        tl.calls = []
        t0 = time.time()
        try:
            row = halo_eval.episode(client, path, a.seed)
            status = "ok"
        except InfraError as e:
            row, status = None, f"infra: {str(e)[:400]}"
        cost = sum(c.get("cost", 0.0) for c in tl.calls)
        api = "+".join(sorted({c["api"] for c in tl.calls if c.get("api")}, key=lambda s: s != client.primary_api)) \
            or client.api
        urow = {"target_id": path.stem, "status": status, "cost": round(cost, 6), "calls": tl.calls,
                "secs": round(time.time() - t0, 1), "api": api}
        if row is not None:
            row["api"] = api
        with wlock:
            with usage_path.open("a") as f:
                f.write(json.dumps(urow) + "\n")
            if row is not None:
                with rows_path.open("a") as f:
                    f.write(json.dumps(row) + "\n")
                n_done[0] += 1
            else:
                infra_failed.append(path.stem)
        return row, urow

    stop = "all targets started"
    pending, it, finished_costs = set(), iter(todo), []
    t_start = time.time()
    with cf.ThreadPoolExecutor(a.workers) as ex:
        while True:
            while len(pending) < a.workers and stop == "all targets started":
                if client.out_of_credit:
                    stop = "out of API credit: balance errors on every endpoint"
                    break
                f = next(it, None)
                if f is None:
                    break
                avg = (sum(finished_costs) / len(finished_costs)) if finished_costs else a.est_cost
                if client.spent + (len(pending) + 1) * avg > a.budget:
                    stop = f"budget: spent ${client.spent:.3f} + {len(pending) + 1} x ${avg:.4f} > ${a.budget}"
                    break
                pending.add(ex.submit(run_one, f))
            if not pending:
                break
            done, pending = cf.wait(pending, return_when=cf.FIRST_COMPLETED)
            for fu in done:
                row, urow = fu.result()
                finished_costs.append(urow["cost"])
                tag = "/".join(row["stages"]) if row else urow["status"][:60]
                kill = f"{row['kill_rate']:.2f}" if row else "-"
                print(f"[{n_done[0]}/{len(files)}] {urow['target_id']:58s} {tag:28s} kill={kill} "
                      f"${urow['cost']:.4f} total ${client.spent:.3f} {urow['secs']:.0f}s", flush=True)

    rows = [json.loads(l) for l in rows_path.read_text().splitlines()] if rows_path.exists() else []
    rows.sort(key=lambda r: r["target_id"])
    (out / "extra.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    usage = [json.loads(l) for l in usage_path.read_text().splitlines()] if usage_path.exists() else []
    calls = [c for u in usage for c in u["calls"]]
    tot = collections.Counter()
    for c in calls:
        for k in ("prompt_tokens", "completion_tokens", "reasoning_tokens", "cached_tokens"):
            tot[k] += c.get(k, 0) or 0
    cost_by_api = collections.defaultdict(float)
    for u in usage:
        cost_by_api[u.get("api", "unrecorded")] += u["cost"]
    summary = {
        "model": a.model, "label": a.label, "base_url": a.base_url, "seed": a.seed, "targets_dir": Path(a.targets).name,
        "fallback_base_url": a.fallback_base_url or None, "fallback_model": a.fallback_model or None,
        "switched_to_fallback": client.switched,
        "episodes_by_api": dict(collections.Counter(r.get("api", "unrecorded") for r in rows)),
        "settings": {"temperature": halo_eval.TEMPERATURE, "max_tokens": halo_eval.MAX_TOKENS,
                     "max_turns": halo_eval.MAX_TURNS, "mutants": halo_eval.MUTANTS, "extra_body": extra_body,
                     "workers": a.workers, "grade_jobs": a.grade_jobs},
        "targets_total": len(files), "episodes_scored": len(rows),
        "episodes_infra_failed": sorted({u["target_id"] for u in usage if u["status"] != "ok"} - {r["target_id"] for r in rows}),
        "stop": stop, "budget_usd": a.budget,
        "splits": {"extra": halo_eval.summarize(rows)},
        "usage": {"calls": len(calls), **tot, "cost_usd": round(sum(u["cost"] for u in usage), 4),
                  "cost_usd_by_api": {k: round(v, 4) for k, v in sorted(cost_by_api.items())},
                  "calls_by_api": dict(collections.Counter(str(c.get("api") or u.get("api", "unrecorded"))
                                                           for u in usage for c in u["calls"])),
                  "upstream_providers": dict(collections.Counter(str(c.get("upstream_provider")) for c in calls)),
                  "finish": dict(collections.Counter(str(c.get("finish")) for c in calls)),
                  "no_code_turns": sum(1 for c in calls if not c.get("has_code")),
                  "rejected_requests": sum(1 for c in calls if c.get("rejected")),
                  "served_models": dict(collections.Counter(str(c.get("served_model")) for c in calls))},
        "client_stats": dict(client.stats), "secs": round(time.time() - t_start),
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({k: summary[k] for k in ("label", "episodes_scored", "targets_total", "stop")}
                     | {"kill": summary["splits"]["extra"].get("kill_rate"), "cost": summary["usage"]["cost_usd"]}))


if __name__ == "__main__":
    main()
