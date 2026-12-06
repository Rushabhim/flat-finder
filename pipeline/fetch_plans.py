"""Download floor-plan images for a built city into cache/plans/ (polite, cached, resumable).

usage: python fetch_plans.py <city> [--limit N] [--per-bhk K]
       reads web/public/data/<city>.json, downloads up to K plan images per BHK per society
       (default 3, matching plan_ocr.py), then plan_ocr.py reads them from the same cache.

<city> is a key in data/cities.json. Images are keyed by sha1(url).jpg, so re-runs skip what exists.
"""
import hashlib
import json
import pathlib
import sys
import time
import urllib.request

ROOT = pathlib.Path(__file__).parent
CACHE = ROOT / "cache" / "plans"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
DELAY = 0.4


def main(city="gurgaon", limit=None, per_bhk=3):
    data = json.loads((ROOT.parent / "web" / "public" / "data" / f"{city}.json").read_text())
    societies = data["societies"][:limit] if limit else data["societies"]
    urls = []
    for s in societies:
        for _bhk, us in (s.get("plan_links") or {}).items():
            urls += us[:per_bhk]
    urls = list(dict.fromkeys(urls))  # de-dup, keep order
    CACHE.mkdir(parents=True, exist_ok=True)
    got = skip = fail = 0
    for i, u in enumerate(urls, 1):
        f = CACHE / (hashlib.sha1(u.encode()).hexdigest() + ".jpg")
        if f.exists() and f.stat().st_size > 1000:
            skip += 1
            continue
        try:
            req = urllib.request.Request(u, headers={"User-Agent": UA})
            f.write_bytes(urllib.request.urlopen(req, timeout=40).read())
            got += 1
            time.sleep(DELAY)
        except Exception as e:
            fail += 1
            print("  fail", u, str(e)[:80], flush=True)
        if i % 200 == 0:
            print(f"{i}/{len(urls)} got={got} skip={skip} fail={fail}", flush=True)
    print("done", {"societies": len(societies), "plan_urls": len(urls), "got": got, "skip": skip, "fail": fail})


if __name__ == "__main__":
    args = sys.argv[1:]
    city = next((a for a in args if not a.startswith("--")), "gurgaon")
    limit = next((int(a.split("=", 1)[1]) for a in args if a.startswith("--limit=")), None)
    if "--limit" in args:
        limit = int(args[args.index("--limit") + 1])
    per_bhk = next((int(a.split("=", 1)[1]) for a in args if a.startswith("--per-bhk=")), 3)
    main(city, limit, per_bhk)
