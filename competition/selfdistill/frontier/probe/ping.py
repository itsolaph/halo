import json, os, sys, time, urllib.request, urllib.error
KEY = os.environ.get("NOUS_API_KEY") or [l.split("=", 1)[1].strip().strip('"') for l in open(os.environ.get("IGYM_ENV_FILE", ".env"))
                                         if l.startswith("NOUS_API_KEY=")][0]
URL = "https://inference-api.nousresearch.com/v1/chat/completions"
def call(model, extra=None, max_tokens=400, msg="Reply with exactly: PONG"):
    body = {"model": model, "messages": [{"role":"system","content":"You are terse."},{"role": "user", "content": msg}],
            "max_tokens": max_tokens, "temperature": 0.6, "seed": 1000}
    body.update(extra or {})
    t = time.time()
    req = urllib.request.Request(URL, json.dumps(body).encode(), {"Authorization": "Bearer " + KEY, "Content-Type": "application/json"})
    try:
        r = json.load(urllib.request.urlopen(req, timeout=300))
    except urllib.error.HTTPError as e:
        return {"model": model, "extra": extra, "http": e.code, "err": e.read().decode()[:400], "secs": round(time.time()-t,1)}
    ch = r["choices"][0]; m = ch["message"]
    return {"model": model, "extra": extra, "ret_model": r.get("model"), "provider": r.get("provider"), "finish": ch.get("finish_reason"),
            "content": (m.get("content") if isinstance(m.get("content"), str) else str(m.get("content")))[:120],
            "has_reasoning_field": bool(m.get("reasoning") or m.get("reasoning_content")),
            "usage": r.get("usage"), "secs": round(time.time()-t,1)}
if __name__ == "__main__":
    from concurrent.futures import ThreadPoolExecutor
    cases = json.loads(sys.argv[1])
    with ThreadPoolExecutor(8) as ex:
        for res in ex.map(lambda c: call(c[0], c[1] if len(c)>1 else None), cases):
            print(json.dumps(res))
