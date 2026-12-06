"""Live cross-check against Metamath's own web page (replaces a browser shot).

Fetches https://us.metamath.org/mpeuni/<label>.html (urllib, 10 s timeout), reads the
"This proof depends on axioms:" list, says whether <axiom> is in it, and compares the
number of listed axioms with the count in our store (`axiomtrace axioms <label> --json`,
run live). If the site is unreachable it says so and exits 0 (the shot continues).

  python video/web_check.py zorn ax-ac2 [--json-out FILE]
"""
import argparse
import html
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

# the checkout with .venv and data/: $AXT_REPO (record_all.ps1 -Repo), else this checkout
REPO = Path(os.environ.get("AXT_REPO") or Path(__file__).resolve().parent.parent).resolve()
HEADING = "This proof depends on axioms:"


def page_axioms(label, timeout=10):
    url = f"https://us.metamath.org/mpeuni/{label}.html"
    req = urllib.request.Request(url, headers={"User-Agent": "axiomtrace-demo/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        text = r.read().decode("utf-8", "replace")
    i = text.find(HEADING)
    if i < 0:
        return url, None
    block = text[i:text.find("</TD>", i)]
    return url, [html.unescape(m) for m in re.findall(r'HREF="(ax-[^"]+)\.html"', block)]


def store_axioms(label):
    exe = REPO / ".venv" / "Scripts" / "axiomtrace.exe"
    argv = [str(exe)] if exe.exists() else [sys.executable, "-m", "axiomtrace"]
    out = subprocess.run(argv + ["axioms", label, "--json"], cwd=REPO, capture_output=True,
                         text=True, encoding="utf-8", timeout=120)
    return json.loads(out.stdout)["axioms"]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("label")
    ap.add_argument("axiom")
    ap.add_argument("--json-out")
    a = ap.parse_args()
    res = {"label": a.label, "axiom": a.axiom}
    print(f"GET https://us.metamath.org/mpeuni/{a.label}.html   (timeout 10 s)")
    t = time.time()
    try:
        url, web = page_axioms(a.label)
        res["fetch_seconds"] = round(time.time() - t, 2)
    except Exception as exc:  # network: report honestly, continue
        web = None
        res["error"] = f"{type(exc).__name__}: {exc}"
        print(f"  site unreachable right now ({res['error']}) - no web check in this take")
    if web is None and "error" not in res:
        res["error"] = "axiom list not found on the page"
        print(f"  '{HEADING}' not found on the page")
    ours = store_axioms(a.label)
    res.update({"store_count": len(ours), "store_has_axiom": a.axiom in ours})
    if web is not None:
        res.update({"web_count": len(web), "web_has_axiom": a.axiom in web,
                    "same_set": sorted(web) == sorted(ours)})
        print(f'  "{HEADING}" lists {len(web)} axioms')
        print(f"  {a.axiom} in the list:   {'YES' if a.axiom in web else 'NO'}")
    print(f"  our store ({a.label}):    {len(ours)} axioms, {a.axiom} "
          f"{'included' if a.axiom in ours else 'not included'}")
    if web is not None:
        verdict = "same set of axioms" if res["same_set"] else "DIFFERENT sets (page may use a newer set.mm)"
        print(f"  web page vs store:     {len(web)} vs {len(ours)} - {verdict}")
    json_out = a.json_out or (os.environ.get("AXT_CAPTURE_DIR") and
                              str(Path(os.environ["AXT_CAPTURE_DIR"]) / "web_check.json"))
    if json_out:
        Path(json_out).write_text(json.dumps(res, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
