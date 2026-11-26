"""Import the three-column THRV coach PDF into an openGym profile."""
import argparse
import getpass
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

import pymupdf

CONFIG = Path.home() / ".config/opengym-plan"
TOKEN = CONFIG / "token"
CATALOGUE = {
    "bench press smith": "0748", "incline press smith": "0757",
    "peck deck": "1030", "overhead press smith": "0766",
    "lateral raise dumbells": "0334", "leg extensions": "0585",
    "hip adduction": "0598", "barbell curl": "0031", "hammer curl dumbells": "0313",
}
NUMBER = r"\d+(?:[.,]\d+)?"
LOAD = rf"{NUMBER}(?:[-/]{NUMBER})?"


def stable_id(prefix, name):
    return prefix + hashlib.sha256(name.encode()).hexdigest()[:24]


def parse_pdf(path):
    with pymupdf.open(path) as pdf:
        if len(pdf) not in (1, 2):
            raise ValueError("Expected a single three-day plan and optional feedback page.")
        page = pdf[0]
        if abs(page.rect.width - 842) > 2 or abs(page.rect.height - 596) > 2:
            raise ValueError("Unrecognized coach page dimensions.")
        lines = [line for block in page.get_text("dict")["blocks"]
                 for line in block.get("lines", [])]
        links = [link for link in page.get_links() if re.match(
            r"https?://(?:(?:www\.|m\.)?youtube\.com/|youtu\.be/)", link.get("uri", ""), re.I)]
        days = []
        for left in (18, 290, 562):
            rows = []
            cells = []
            for line in lines:
                x, y, _, _ = line["bbox"]
                if left <= x < left + 263:
                    cells.append((y, x, "".join(s["text"] for s in line["spans"]).strip()))
            for y, x, value in sorted(cells):
                if not rows or abs(y - rows[-1][0]) > 2:
                    rows.append((y, []))
                rows[-1][1].append((x, value))
            if not rows or len(rows[0][1]) != 1 or abs(rows[0][0] - 95) > 5:
                raise ValueError("Missing day title in coach PDF.")
            day = {"title": rows[0][1][0][1], "rows": []}
            for y, cells in rows[1:]:
                values = [v for _, v in sorted(cells)]
                warm = 138 <= y < 235
                if warm and len(values) in (2, 3):
                    name, target, *notes = values
                    sets, load = 1, ""
                elif y >= 250 and len(values) == 4:
                    name, sets, target, load = values
                    notes = []
                    if not sets.isdigit() or int(sets) < 1:
                        raise ValueError(f"Invalid sets for {name}: {sets}")
                else:
                    raise ValueError(f"Unrecognized row in {day['title']}: {values}")
                if not re.fullmatch(r'\d+(?:[-/]\d+|[”″"])?', target):
                    raise ValueError(f"Unrecognized target for {name}: {target}")
                if load and load != "BW" and not re.fullmatch(LOAD, load):
                    raise ValueError(f"Unrecognized load for {name}: {load}")
                videos = [link["uri"] for link in links
                          if left <= link["from"].x0 < left + 263
                          and link["from"].y0 <= y + 4 <= link["from"].y1]
                day["rows"].append(dict(name=name, sets=int(sets), target=target, load=load,
                                        warm=warm, videos=videos, notes=[v for v in notes if v != "-"]))
            if not any(not r["warm"] for r in day["rows"]):
                raise ValueError("Missing training rows.")
            days.append(day)
        return days


def merge(state, days, label):
    routines = state.setdefault("routines", [])
    customs = state.setdefault("customEx", [])
    new = 0
    linked = 0
    for index, day in enumerate(days, 1):
        rid = stable_id("coach_", f"{label.casefold()}:{index}")
        existing = next((r for r in routines if r["id"] == rid), None)
        routine = dict(id=rid, name=f"{label} · {index} · {day['title']}", emoji="figureStrength", ex=[])
        for row in day["rows"]:
            name, target, load = row["name"], row["target"], row["load"]
            eid = CATALOGUE.get(name.casefold()) or next((e["id"] for e in customs
                        if e.get("n", "").casefold() == name.casefold()), None)
            if existing is not None:
                if not row["videos"]:
                    continue
                slots = [slot for slot in existing["ex"] if slot["id"] == eid]
                if len(slots) != 1:
                    raise ValueError(f"Cannot uniquely match {name} in {existing['name']}")
                linked += append_videos(slots[0], row["videos"])
                continue
            if not eid:
                eid = stable_id("c_coach_", name.casefold())
                customs.append(dict(id=eid, n=name, bp="other", custom=True))
            note = ["Warm-up" if row["warm"] else name, target]
            if load:
                note.append(load if load == "BW" else load + " kg")
            note.extend(row["notes"])
            cfg = dict(id=eid, sets=row["sets"], note=" · ".join(note))
            nums = list(map(int, re.findall(r"\d+", target)))
            if target.endswith(('”', '″', '"')):
                cfg.update(mode="time", sec=nums[0])
            else:
                cfg.update(mode="reps", reps=nums[-1] if "-" in target else nums[0])
                if "-" in target:
                    cfg.update(repsMin=nums[0], prog="double")
            if re.fullmatch(NUMBER, load):
                kg = float(load.replace(",", "."))
                cfg["weight"] = round(kg * (2.20462262 if state.get("unit") == "lb" else 1), 2)
            linked += append_videos(cfg, row["videos"])
            routine["ex"].append(cfg)
        if existing is None:
            routines.append(routine)
            new += 1
    return new, linked


def counts(days):
    return [dict(exercises=len(day["rows"]),
                 videos=sum(len(set(row["videos"])) for row in day["rows"])) for day in days]


def append_videos(slot, videos):
    notes = slot.get("notes") or ""
    missing = [url for url in dict.fromkeys(videos) if url not in notes.split()]
    if missing:
        slot["notes"] = "\n".join(filter(None, [notes, *missing]))
    return len(missing)


def server_url():
    saved = CONFIG / "url"
    url = os.environ.get("OPENGYM_URL") or (saved.read_text() if saved.is_file() else "")
    url = url.strip().rstrip("/")
    parts = urlsplit(url)
    local = parts.hostname in ("localhost", "127.0.0.1")
    if not (parts.hostname and (parts.scheme == "https" or (parts.scheme == "http" and local))):
        raise ValueError(f"Put your server's https:// address in {saved} or set OPENGYM_URL.")
    return url


class NoRedirect(HTTPRedirectHandler):
    # urllib would carry the Authorization header to wherever a redirect points.
    def redirect_request(self, *args):
        return None


def api(token, route, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = Request(server_url() + "/api/token/" + route, data=data,
                  method="PUT" if data else "GET",
                  headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    with build_opener(NoRedirect).open(req, timeout=30) as response:
        return json.load(response)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmds = parser.add_subparsers(dest="cmd", required=True)
    cmds.add_parser("login", help="Store a scoped token privately on this Mac")
    for cmd in ("preview", "push"):
        p = cmds.add_parser(cmd)
        p.add_argument("pdf", type=Path)
        p.add_argument("--label", help="Stable block/week label when missing from the filename")
        if cmd == "preview":
            p.add_argument("--counts", action="store_true", help="Print totals only, no plan contents")
    args = parser.parse_args()
    if args.cmd == "login":
        token = (getpass.getpass("openGym API token: ") if sys.stdin.isatty() else sys.stdin.readline()).strip()
        if not token.startswith("ogt_") or api(token, "me")["token"]["scopes"].get("plans") != "apply":
            raise ValueError("A token with Plans & routines → Change directly is required.")
        TOKEN.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        import tempfile
        with tempfile.NamedTemporaryFile(dir=TOKEN.parent, mode="w", delete=False) as tmp:
            tmp.write(token)
        os.replace(tmp.name, TOKEN)
        return
    days = parse_pdf(args.pdf)
    match = re.search(r"week[ _-]*(\d+)[ _-]+block[ _-]*(\d+)", args.pdf.name, re.I)
    # The label names the routines: the same label on a later import updates them instead of adding.
    label = " ".join((args.label or "").split()) or (
        f"Block {int(match[2])} Week {int(match[1])}" if match else None)
    if not label:
        parser.error("Supply --label 'Block N Week N' for a renamed attachment.")
    if args.cmd == "preview":
        if args.counts:
            days = counts(days)
        print(json.dumps(dict(label=label, days=days), ensure_ascii=False, indent=2))
        return
    if not TOKEN.is_file():
        raise ValueError("Run opengym-plan login once with a Plans & routines token.")
    token = TOKEN.read_text().strip()
    for attempt in range(3):
        doc = api(token, "data")
        if doc["state"] is None:
            raise ValueError("Open and sync the profile once before importing.")
        added, linked = merge(doc["state"], days, label)
        if added or linked:
            try:
                api(token, "data", dict(state=doc["state"], baseRev=doc["rev"], baseWid=doc.get("wid")))
            except HTTPError as error:
                if error.code == 409 and attempt < 2:
                    continue
                raise
        print(json.dumps(dict(label=label, routines_added=added, links_added=linked), ensure_ascii=False))
        return


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, URLError, RuntimeError) as error:
        sys.exit(str(error))
