#!/usr/bin/env python3
"""
Speaker history for IFC 2024-2026: who spoke each year, in which sessions, and how those sessions
(and, where we have it, the speaker personally) were rated. Used to check 2027 speaker applications.

Reads (all in private/, never uploaded):
  speaker-history/programme-2024.txt, programme-2025.txt   session lists from the RA website
  ifc2025-evals.json                                        2025 Cvent session evaluations (tools: parsed from
                                                            "IFC - All Session Evaluations.xlsx")
  live-2026-11-10.json                                      2026 sessions + responses (dashboard data)
Writes:
  speaker-history/speakers.json      one record per person, all years
  speaker-history/speakers.csv       the same, one row per person (for a quick look in Excel)
  speaker-history/name-check.txt     names that might be the same person spelled differently (check by hand)

Ratings are kept on each year's own scale:
  2026  per-speaker rating (1-5 stars, "How would you rate the speaker, X?"), plus the session's overall rating
  2025  "How did you find the speaker/s?" for the whole session (Very dissatisfied 1 to Very satisfied 5),
        plus "How valuable did you find the information?" (same scale)
  2024  no feedback data yet (programme only)
"""
import csv
import difflib
import json
import re
import statistics as st
import unicodedata
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).parent.parent
PRIV = ROOT / "private"
OUT = PRIV / "speaker-history"

# Same person, different spelling across years -> the name we use
ALIASES = {
    "josh leigh": "Joshua Leigh",
    "bob osborne": "Robert Osborne",
    "luke genevrier-mallett": "Luke Mallett",
    "erin hamalainen": "Erin Hamilainen",
    "dr colin habberton": "Colin Habberton",
    "mariana zayat chammas": "Mariana Chammas",
}
PARTICLES = {"de", "van", "von", "da", "la", "del", "der", "den", "du", "dos", "das", "di", "y", "e", "le", "jr", "st"}


def plain(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9' -]", " ", s.lower().replace("’", "'"))).strip()


def canon(name):
    n = re.sub(r"^(dr|prof)\.? ", "", name.strip(), flags=re.I)
    return ALIASES.get(plain(name), ALIASES.get(plain(n), n))


def key(name):
    return plain(canon(name))


def looks_like_name(part):
    words = part.strip().split()
    if not 1 < len(words) <= 6 or re.search(r"\d|[.!?:;]$", part.strip()):
        return False
    return all(w[0].isupper() or w.lower().strip(".") in PARTICLES or w[0] in "'’" for w in words)


def read_programme(year):
    """Sessions from the website text: [{title, track, speakers:[{name, role}]}]"""
    lines = [l.strip() for l in (OUT / f"programme-{year}.txt").read_text(encoding="utf-8").splitlines()]
    sessions, cur = [], None
    for l in lines:
        if l.startswith("## ") or not l:
            continue
        if l.startswith("Track:"):
            cur = {"track": l[6:].strip(), "title": None, "speakers": []}
            continue
        if cur is None:
            continue
        if l == "[Learn more]":
            sessions.append(cur); cur = None
            continue
        if cur["title"] is None:
            cur["title"] = re.sub(r"^SOLD OUT[!:]?\s*", "", l, flags=re.I)
            continue
        name, _, role = l.partition(",")
        if looks_like_name(name):
            cur["speakers"].append({"name": canon(name), "role": role.strip()})
        # anything else is the session description: skipped
    return sessions


def kind_of(track):
    t = track.lower()
    if "online" in t: return "Online workshop"
    if "mini masterclass" in t: return "Mini masterclass"
    if "masterclass" in t: return "Masterclass"
    if "keynote" in t: return "Keynote"
    if "innovation" in t: return "Innovation Hub"
    if "open discussion" in t: return "Open Discussion"
    if "big topic" in t: return "Big Topic"
    return "Workshop"


def mean(v):
    return round(st.mean(v), 2) if v else None


def main():
    people = {}          # key -> record
    def person(name):
        k = key(name)
        if k not in people:
            people[k] = {"name": canon(name), "roles": {}, "years": {}}
        return people[k]

    # ---------- 2024 and 2025: programme from the website ----------
    sat = {"Very Dissatisfied": 1, "Dissatisfied": 2, "Neutral": 3, "Satisfied": 4, "Very Satisfied": 5}
    evals = json.load(open(PRIV / "ifc2025-evals.json"))
    Q13 = "13. How valuable did you find the information presented at this session?"
    Q14 = "14. How did you find the speaker/s?"
    ev = defaultdict(list)       # (plain title, masterclass?) -> responses
    for r in evals:
        m = re.match(r"^(Full Masterclass|Mini Masterclass|Workshop|Open Discussion|Big Topic|Innovation Hub|Opening Keynote|Closing Keynote)\s*:\s*(.*)$", r["session"])
        if not m:
            continue
        ev[(plain(m.group(2)), "masterclass" in m.group(1).lower())].append(r)
    unmatched_evals = set(ev)

    for year in (2024, 2025):
        for s in read_programme(year):
            kind = kind_of(s["track"])
            rating = None
            if year == 2025:
                k = (plain(s["title"]), "masterclass" in kind.lower())
                rs = ev.get(k, [])
                if kind == "Online workshop":
                    rs = []              # Cvent's online feedback was per day, not per session
                if rs:
                    unmatched_evals.discard(k)
                    rating = {
                        "responses": len(rs),
                        "speakers_1to5": mean([sat[r[Q14]] for r in rs if r.get(Q14) in sat]),
                        "valuable_1to5": mean([sat[r[Q13]] for r in rs if r.get(Q13) in sat]),
                        "scale": "2025 Cvent: Very dissatisfied (1) to Very satisfied (5), for the session's speakers together",
                    }
            others = [sp["name"] for sp in s["speakers"]]
            for sp in s["speakers"]:
                p = person(sp["name"])
                p["roles"][str(year)] = sp["role"]
                p["years"].setdefault(str(year), []).append({
                    "session": s["title"], "type": kind, "track": s["track"],
                    "with": [o for o in others if o != sp["name"]], "rating": rating})

    # ---------- 2026: our own data ----------
    d = json.load(open(PRIV / "live-2026-11-10.json"))
    resp = [r for r in d["responses"] if r.get("Came from") != "Load test"]
    by_session = defaultdict(list)
    for r in resp:
        by_session[str(r.get("Session ID"))].append(r)
    titles_done = {}
    for s in d["sessions"]:
        names = [canon(n) for n in re.split(r"\s*,\s*", str(s.get("Speakers") or "")) if n.strip()]
        orgs = [o.strip() for o in str(s.get("Organisations") or "").split(",") if o.strip()]
        kind = kind_of(str(s.get("Type") or s.get("Track") or ""))
        rs = by_session.get(str(s["ID"]), [])
        per = defaultdict(list)
        for r in rs:
            for part in str(r.get("Speaker ratings") or "").split(";"):
                m = re.match(r"^\s*(.*\S)\s*:\s*([1-5](?:\.\d)?)\s*$", part)
                if m:
                    for nm in re.split(r"\s+and\s+|\s*&\s*", m.group(1)):
                        per[key(nm)].append(float(m.group(2)))
        overall = [float(r["Overall (1-5)"]) for r in rs if str(r.get("Overall (1-5)") or "").strip()]
        spk_all = [float(r["Speakers (1-5)"]) for r in rs if str(r.get("Speakers (1-5)") or "").strip()]
        for i, n in enumerate(names):
            p = person(n)
            if len(orgs) == len(names):
                p["roles"].setdefault("2026", orgs[i])
            own = per.get(key(n), [])
            entry = {
                "session": s["Title"], "type": kind, "track": s.get("Track") or "",
                "when": f"{s.get('Date', '')} {s.get('Start', '')}", "room": s.get("Room") or "", "id": s["ID"],
                "with": [o for o in names if o != n],
                "rating": {
                    "responses": len(rs),
                    "speaker_1to5": mean(own), "speaker_ratings": len(own),
                    "speakers_1to5": mean(spk_all),
                    "overall_1to5": mean(overall),
                    "scale": "2026: 1-5 stars. speaker_1to5 = this person's own rating; speakers_1to5 = all the session's speakers together",
                } if rs else None,
            }
            p["years"].setdefault("2026", []).append(entry)

    # ---------- summary per person ----------
    for p in people.values():
        ys = sorted(p["years"])
        p["years_spoken"] = ys
        p["three_in_a_row"] = all(str(y) in p["years"] for y in (2024, 2025, 2026))
        p["spoke_2026"] = "2026" in p["years"]
        def year_score(y):
            # best available per-speaker number for that year: own rating, else the session's speakers rating
            vals = []
            for e in p["years"].get(y, []):
                r = e.get("rating") or {}
                v = r.get("speaker_1to5") or r.get("speakers_1to5")
                if v:
                    vals.append((v, r.get("speaker_ratings") or r.get("responses") or 1))
            if not vals:
                return None
            tot = sum(w for _, w in vals)
            return round(sum(v * w for v, w in vals) / tot, 2)
        p["score"] = {y: year_score(y) for y in ("2025", "2026")}

    OUT.mkdir(exist_ok=True)
    rows = sorted(people.values(), key=lambda p: (-len(p["years_spoken"]), p["name"]))
    json.dump(rows, open(OUT / "speakers.json", "w"), ensure_ascii=False, indent=1)
    with open(OUT / "speakers.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Speaker", "Years spoken", "3 years in a row", "2024 sessions", "2025 sessions", "2026 sessions",
                    "2025 speaker score (1-5)", "2026 speaker score (1-5)", "Latest role / organisation"])
        for p in rows:
            w.writerow([p["name"], ", ".join(p["years_spoken"]), "Yes" if p["three_in_a_row"] else "",
                        "; ".join(e["session"] for e in p["years"].get("2024", [])),
                        "; ".join(e["session"] for e in p["years"].get("2025", [])),
                        "; ".join(sorted({e["session"] for e in p["years"].get("2026", [])})),
                        p["score"]["2025"] or "", p["score"]["2026"] or "",
                        p["roles"].get("2026") or p["roles"].get("2025") or p["roles"].get("2024") or ""])

    # names that might be one person (same surname + similar first name, or very similar overall)
    ks = sorted(people)
    lines = []
    for i, a in enumerate(ks):
        for b in ks[i + 1:]:
            sa, sb = a.split(), b.split()
            if (sa[-1] == sb[-1] and sa[0][0] == sb[0][0]) or difflib.SequenceMatcher(None, a, b).ratio() > 0.86:
                lines.append(f"{people[a]['name']}  ({', '.join(people[a]['years_spoken'])})   <->   {people[b]['name']}  ({', '.join(people[b]['years_spoken'])})")
    (OUT / "name-check.txt").write_text("Possible same person (add to ALIASES in tools/build_speaker_history.py if so):\n" + "\n".join(lines) + "\n")

    print(f"{len(people)} people | spoke 3 years running: {sum(p['three_in_a_row'] for p in rows)} | "
          f"2 of 3 years: {sum(len(p['years_spoken']) == 2 for p in rows)}")
    print("2025 evaluations not matched to a programme session:", sorted(t for t, _ in unmatched_evals))
    print(f"name pairs to check: {len(lines)} (speaker-history/name-check.txt)")


if __name__ == "__main__":
    main()
