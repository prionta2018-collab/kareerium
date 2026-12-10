#!/usr/bin/env python3
"""Kareerium update bot.

Runs every week on GitHub Actions (see .github/workflows/update-data.yml). It:
  1. refreshes exchange rates in index.html from a free public rates feed, with a safety check;
  2. checks every external link in index.html and remembers which ones keep failing;
  3. watches official source pages and notes which ones changed since the last run.

It never edits salaries, pay scales, age limits or eligibility rules: those need a person
to read the circular or gazette. Changes it notices go into report.md, which the workflow
posts as a GitHub issue so the repository owner is notified.

Only the Python standard library is used. Run locally with:  python3 tools/update_data.py
"""
import datetime as dt
import difflib
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX = os.path.join(ROOT, "index.html")
STATE = os.path.join(ROOT, ".bot")
SNAP = os.path.join(STATE, "snapshots")
REPORT = os.path.join(ROOT, "report.md")

RATES_URL = "https://open.er-api.com/v6/latest/USD"  # ExchangeRate-API open access, no key needed
RATES_CREDIT = '<a href="https://www.exchangerate-api.com" target="_blank" rel="noopener">ExchangeRate-API</a>'
CURRENCIES = ["USD", "EUR", "GBP", "CAD", "AUD", "AED", "SGD", "JPY"]
MAX_JUMP = 0.15          # refuse a rate that moved more than 15% since last time
LINK_FAIL_REPORT = 2     # report a dead link only after it fails this many runs in a row
DEAD = (404, 410, -1)    # page not found, page removed, domain gone. Timeouts and 403s are not reported:
                         # many government sites block or ignore automated checks from overseas servers.

# Official pages whose content should be re-read by a person when it changes.
WATCH = {
    "BPSC (BCS circulars and rules)": "https://bpsc.gov.bd",
    "Ministry of Finance (pay scale)": "https://mof.gov.bd",
    "Bangladesh Bank exchange rates": "https://www.bb.org.bd/en/index.php/econdata/exchangerate",
    "Germany: EU Blue Card salary threshold": "https://www.arbeitsagentur.de/vor-ort/zav/working-and-living-in-germany/iss-en/issue-03-2026/blue-card",
    "Erasmus Mundus scholarship": "https://erasmus-plus.ec.europa.eu/opportunities/opportunities-for-individuals/students/erasmus-mundus-joint-masters",
    "UKRI PhD stipend": "https://www.ukri.org/apply-for-funding/studentships-and-doctoral-training/get-a-studentship-to-fund-your-doctorate/",
    "US BLS: postsecondary teachers": "https://www.bls.gov/ooh/education-training-and-library/postsecondary-teachers.htm",
    "Canada Job Bank: civil engineers": "https://www.jobbank.gc.ca/wagereport/occupation/22375",
    "Australia: civil engineering professionals": "https://www.jobsandskills.gov.au/data/occupation-and-industry-profiles/occupations/2332-civil-engineering-professionals",
}

UA = "Mozilla/5.0 (compatible; KareeriumUpdateBot/1.0; +https://github.com/prionta2018-collab/kareerium)"
TODAY = dt.date.today()


def fetch(url, timeout=30, tries=2):
    """Return (status, text). status 0 means no response."""
    last = (0, "")
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/json;q=0.9,*/*;q=0.8"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read(3_000_000)
                cs = r.headers.get_content_charset() or "utf-8"
                return r.status, raw.decode(cs, "replace")
        except urllib.error.HTTPError as e:
            last = (e.code, "")
            if e.code in (401, 403, 404, 410):
                break
        except urllib.error.URLError as e:  # -1 = the domain no longer exists
            gone = "Name or service not known" in str(e.reason) or "nodename nor servname" in str(e.reason)
            last = (-1 if gone else 0, type(e).__name__)
            if gone:
                break
        except Exception as e:  # timeouts, TLS
            last = (0, type(e).__name__)
        time.sleep(3 * (i + 1))
    return last


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False, sort_keys=True)
        f.write("\n")


# ---------- 1. exchange rates ----------
FX_RE = re.compile(r"/\*BOT:FX\*/const FX0=(\{.*?\});const FXD='([^']*)';/\*/BOT:FX\*/")
NOTE_RE = re.compile(r"<!--BOT:FXNOTE-->.*?<!--/BOT:FXNOTE-->", re.S)


def parse_js_obj(s):
    return {k: float(v) for k, v in re.findall(r"([A-Z]{3}):([0-9.]+)", s)}


def fmt_rate(v):
    return f"{v:.4f}".rstrip("0").rstrip(".") if v < 10 else f"{v:.2f}".rstrip("0").rstrip(".")


def update_rates(page, notes):
    m = FX_RE.search(page)
    if not m:
        notes.append("- **Exchange rates:** could not find the rates block in index.html, so nothing was changed.")
        return page, False
    old = parse_js_obj(m.group(1))
    status, body = fetch(RATES_URL)
    try:
        data = json.loads(body) if status == 200 else {}
    except ValueError:
        data = {}
    if data.get("result") != "success" or "BDT" not in data.get("rates", {}):
        notes.append(f"- **Exchange rates:** the rates feed did not answer properly (status {status}), so the old rates were kept.")
        return page, False
    r = data["rates"]
    new, refused = {"BDT": 1}, []
    for c in CURRENCIES:
        if c not in r or not r[c]:
            new[c] = old.get(c)
            refused.append(f"{c} (missing from the feed)")
            continue
        val = float(fmt_rate(r["BDT"] / r[c]))
        prev = old.get(c)
        if prev and abs(val - prev) / prev > MAX_JUMP:
            new[c] = prev
            refused.append(f"{c}: {prev} → {val} taka is a jump of more than {int(MAX_JUMP*100)}%")
        else:
            new[c] = val
    gm = time.gmtime(data.get("time_last_update_unix", time.time()))
    updated = f"{gm.tm_mday} {time.strftime('%b %Y', gm)}"
    obj = "{" + ",".join(f"{k}:{fmt_rate(v) if k != 'BDT' else 1}" for k, v in new.items()) + "}"
    block = f"/*BOT:FX*/const FX0={obj};const FXD='{updated}';/*/BOT:FX*/"
    note = (f"<!--BOT:FXNOTE-->Market mid-rates of {updated} from {RATES_CREDIT}, refreshed every week by the update bot. "
            f"Bangladesh Bank’s official rates can differ slightly. You can type your own rates below.<!--/BOT:FXNOTE-->")
    page2 = page[:m.start()] + block + page[m.end():]
    page2 = NOTE_RE.sub(lambda _: note, page2, count=1)
    changed = [f"{c} {old.get(c)} → {new[c]}" for c in CURRENCIES if old.get(c) != new[c]]
    if changed:
        notes.append(f"- **Exchange rates updated** ({updated}): " + "; ".join(changed) + ".")
    else:
        notes.append(f"- **Exchange rates:** no change ({updated}).")
    if refused:
        notes.append("  - ⚠️ Not applied, please check by hand: " + "; ".join(refused) + ".")
    return page2, page2 != page


# ---------- 2. link check ----------
def check_links(page, notes):
    urls = sorted(set(html.unescape(u) for u in re.findall(r"""https?://[^\s"'<>`\\)]+""", page)))
    skip = ("fonts.googleapis.com", "fonts.gstatic.com", "prionta2018-collab.github.io", "kareerium.web.app", "exchangerate-api.com", "open.er-api.com", "www.w3.org")
    urls = [u.rstrip(".,;") for u in urls if not any(s in u for s in skip)]
    state = load_json(os.path.join(STATE, "links.json"), {})
    bad, unsure = [], 0
    for u in urls:
        status, _ = fetch(u, timeout=25)
        dead = status in DEAD
        rec = state.get(u, {"fails": 0})
        rec["fails"] = rec.get("fails", 0) + 1 if dead else 0
        rec["last"] = status
        rec["checked"] = TODAY.isoformat()
        state[u] = rec
        if not (200 <= status < 400) and not dead:
            unsure += 1
        if rec["fails"] >= LINK_FAIL_REPORT:
            why = "the website no longer exists" if status == -1 else f"page not found (HTTP {status})"
            bad.append(f"  - {u} — {why}, for {rec['fails']} runs in a row")
    for u in list(state):
        if u not in urls:
            del state[u]
    save_json(os.path.join(STATE, "links.json"), state)
    extra = (f" {unsure} could not be checked from GitHub’s servers (slow or blocking automated visitors), which is normal for many government sites."
             if unsure else "")
    notes.append(f"- **Links:** checked {len(urls)} links.{extra}" + (" These are broken:" if bad else " None are broken."))
    notes.extend(bad)


# ---------- 3. watch official pages ----------
class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "svg", "nav", "footer", "header"):
            self.skip += 1
        if tag in ("p", "div", "li", "tr", "br", "h1", "h2", "h3", "h4", "td", "th", "section"):
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "svg", "nav", "footer", "header") and self.skip:
            self.skip -= 1

    def handle_data(self, d):
        if not self.skip:
            self.out.append(d)


NOISE = re.compile(r"^[\W\d_]*$|visitor|hits?:|last updated|updated on|copyright|©|cookie|\b\d{1,2}:\d{2}\b", re.I)


def page_text(body):
    p = Text()
    try:
        p.feed(body)
    except Exception:
        pass
    lines = [re.sub(r"\s+", " ", l).strip() for l in "".join(p.out).split("\n")]
    return [l for l in lines if len(l) > 2 and not NOISE.search(l)]


def watch_pages(notes):
    os.makedirs(SNAP, exist_ok=True)
    changed, failed, first = [], [], []
    for name, url in WATCH.items():
        status, body = fetch(url, timeout=40)
        if status != 200 or not body:
            failed.append(f"  - {name}: could not read the page ({'no response' if status == 0 else 'HTTP ' + str(status)})")
            continue
        lines = page_text(body)
        path = os.path.join(SNAP, hashlib.sha1(url.encode()).hexdigest()[:12] + ".txt")
        old = None
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                old = f.read().split("\n")
        with open(path, "w", encoding="utf-8") as f:
            f.write(url + "\n" + "\n".join(lines))
        if old is None:
            first.append(name)
            continue
        old = old[1:]
        if old == lines:
            continue
        diff = [d for d in difflib.unified_diff(old, lines, lineterm="", n=0) if d[:1] in "+-" and d[:3] not in ("+++", "---")]
        if not diff:
            continue
        shown = "\n".join(d[:220] for d in diff[:16])
        more = f"\n… and {len(diff) - 16} more changed lines" if len(diff) > 16 else ""
        changed.append(f"<details><summary><b>{name}</b> — {len(diff)} changed line{"s" if len(diff) != 1 else ""} (<a href=\"{url}\">open page</a>)</summary>\n\n```diff\n{shown}{more}\n```\n</details>")
    if first:
        notes.append("- **Watched pages:** saved a first copy of " + ", ".join(first) + ". Changes will be reported from the next run.")
    if changed:
        notes.append("- **Watched pages that changed:** read these and update Kareerium if a rule or figure changed.")
        notes.extend(changed)
    elif not first:
        notes.append("- **Watched pages:** no changes.")
    if failed:
        notes.append("- **Watched pages that could not be read this time:**")
        notes.extend(failed)
    return bool(changed)


def main():
    with open(INDEX, encoding="utf-8") as f:
        page = f.read()
    notes = []
    page, rates_changed = update_rates(page, notes)
    if rates_changed:
        with open(INDEX, "w", encoding="utf-8") as f:
            f.write(page)
    check_links(page, notes)
    pages_changed = watch_pages(notes)
    needs_person = pages_changed or any("⚠️" in n or "These are broken:" in n for n in notes)
    head = f"Weekly data check, {TODAY.isoformat()}"
    body = [f"# {head}", "",
            "This report was written by the Kareerium update bot. It refreshes exchange rates by itself; "
            "everything else below needs a person to check before Kareerium is changed.", ""] + notes
    with open(REPORT, "w", encoding="utf-8") as f:
        f.write("\n".join(body) + "\n")
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as f:
            f.write(f"needs_person={'true' if needs_person else 'false'}\n")
            f.write(f"rates_changed={'true' if rates_changed else 'false'}\n")
            f.write(f"title={head}\n")
    print("\n".join(body))


if __name__ == "__main__":
    sys.exit(main())
