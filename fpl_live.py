#!/usr/bin/env python3
"""
FPL Live - live Fantasy Premier League points for the players you pick.

Run:   python fpl_live.py          (live data from the official FPL API)
       python fpl_live.py --demo   (made-up sample gameweek, works offline)
Then open http://localhost:8765 (it opens automatically).

Why a tiny server? Browsers block web pages from calling the FPL API directly
(CORS), so this script fetches the data for the page and caches it briefly.
Only the Python standard library is used - nothing to install.
"""
import json, random, re, sys, threading, time, urllib.error, urllib.request, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

API = "https://fantasy.premierleague.com/api/"
PORT = 8765
DEMO = "--demo" in sys.argv
SAFE = re.compile(r"^[a-z0-9\-_/]+/?(\?[a-z0-9=&_]+)?$", re.I)
CACHE, LOCK = {}, threading.Lock()


def ttl(path):
    if path.startswith("bootstrap-static"):
        return 300
    if "future" in path:
        return 600
    if path.startswith(("entry/", "leagues-classic/")):
        return 120
    return 20  # live points and fixtures


def fetch(path):
    now = time.time()
    with LOCK:
        hit = CACHE.get(path)
    if hit and now - hit[0] < ttl(path):
        return 200, hit[1]
    req = urllib.request.Request(API + path, headers={
        "User-Agent": "Mozilla/5.0 (FPL Live personal app)", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            body = r.read()
    except urllib.error.HTTPError as e:
        if hit:
            return 200, hit[1]
        msg = f"FPL returned error {e.code}"
        if e.code == 503:
            msg += " - the game is being updated, try again in a few minutes"
        if e.code == 404:
            msg += " - not found (check the ID or gameweek)"
        return e.code, json.dumps({"error": msg}).encode()
    except Exception as e:  # network down etc.
        if hit:
            return 200, hit[1]
        return 502, json.dumps({"error": f"Could not reach FPL: {e}"}).encode()
    with LOCK:
        CACHE[path] = (now, body)
    return 200, body


# ---------------------------------------------------------------- demo data
TEAMS = [("ARS", "Arsenal"), ("AVL", "Aston Villa"), ("BOU", "Bournemouth"), ("BRE", "Brentford"),
         ("BHA", "Brighton"), ("BUR", "Burnley"), ("CHE", "Chelsea"), ("CRY", "Crystal Palace"),
         ("EVE", "Everton"), ("FUL", "Fulham"), ("LEE", "Leeds"), ("LIV", "Liverpool"),
         ("MCI", "Man City"), ("MUN", "Man Utd"), ("NEW", "Newcastle"), ("NFO", "Nott'm Forest"),
         ("SUN", "Sunderland"), ("TOT", "Spurs"), ("WHU", "West Ham"), ("WOL", "Wolves")]
NAMES = ("Adams Baker Carter Diaz Evans Fischer Garcia Hughes Ito Jensen Kovac Lopes Moreau Novak Okafor "
         "Petit Quinn Rossi Silva Tanaka Usman Vidal Walsh Xavier Young Zielinski Abbott Brandt Costa Duarte "
         "Egan Ford Grant Holm Ivanov Jones Keane Lund Mendes Nash Ortiz Price Reyes Stone Torres Varga Wood").split()


def award_bonus(lst):
    """lst sorted by bps desc -> {element: bonus}; FPL tie rules."""
    out, pos, i = {}, 0, 0
    while i < len(lst) and pos < 3:
        v = lst[i]["value"]
        grp = [x for x in lst[i:] if x["value"] == v]
        for x in grp:
            out[x["element"]] = (3, 2, 1)[pos]
        pos += len(grp)
        i += len(grp)
    return out


def base_points(pos, m):
    mins = m.get("minutes", 0)
    p = (2 if mins >= 60 else 1) if mins else 0
    p += m.get("goals_scored", 0) * {1: 10, 2: 6, 3: 5, 4: 4}[pos] + m.get("assists", 0) * 3
    if m.get("clean_sheets") and mins >= 60:
        p += {1: 4, 2: 4, 3: 1, 4: 0}[pos]
    if pos == 1:
        p += m.get("saves", 0) // 3
    if pos <= 2:
        p -= m.get("goals_conceded", 0) // 2
    p += m.get("penalties_saved", 0) * 5 - m.get("penalties_missed", 0) * 2
    p -= m.get("yellow_cards", 0) + m.get("red_cards", 0) * 3 + m.get("own_goals", 0) * 2
    dc = m.get("defensive_contribution", 0)
    if (pos == 2 and dc >= 10) or (pos >= 3 and dc >= 12):
        p += 2
    return p


def build_demo():
    rnd, gw = random.Random(13), 13
    teams = [{"id": i + 1, "code": i + 1, "name": n, "short_name": s} for i, (s, n) in enumerate(TEAMS)]
    els = []
    for t in teams:
        for pos, n in ((1, 2), (2, 5), (3, 5), (4, 3)):
            for k in range(n):
                nm = rnd.choice(NAMES)
                cost = {1: 45, 2: 45, 3: 55, 4: 60}[pos] + rnd.randint(0, 6) * 5 + (30 if k == 0 and pos > 2 else 0)
                els.append({"id": len(els) + 1, "web_name": nm, "first_name": "", "second_name": nm,
                            "team": t["id"], "team_code": t["code"], "element_type": pos, "now_cost": cost,
                            "total_points": rnd.randint(5, 40) + (cost - 40) // 2, "form": str(round(rnd.uniform(0, 8), 1)),
                            "selected_by_percent": str(round(rnd.uniform(0.2, 45), 1)), "status": "a", "_k": k})
                e = els[-1]
                e["points_per_game"] = str(round(rnd.uniform(1.5, 6.5) + (cost - 50) / 40, 1))
                e["ep_next"] = str(round(max(0.5, float(e["form"]) * 0.6 + float(e["points_per_game"]) * 0.4 + rnd.uniform(-1, 1)), 1))
                e["minutes"] = rnd.randint(200, 1170)
                e["chance_of_playing_next_round"], e["news"] = None, ""
                roll = rnd.random()
                if roll < 0.05:
                    e.update(status="i", chance_of_playing_next_round=0, news="Hamstring injury - unknown return date")
                elif roll < 0.10:
                    e.update(status="d", chance_of_playing_next_round=rnd.choice([25, 50, 75]), news="Knock - doubtful")
    ids = [t["id"] for t in teams]
    rnd.shuffle(ids)
    fixtures, live = [], {e["id"]: {"id": e["id"], "stats": {}, "explain": []} for e in els}
    for fi in range(10):
        h, a = ids[fi * 2], ids[fi * 2 + 1]
        minute = 90 if fi < 5 else (31, 62, 81)[fi - 5] if fi < 8 else 0
        f = {"id": 100 + fi, "event": gw, "team_h": h, "team_a": a, "started": minute > 0,
             "finished": fi < 5, "finished_provisional": fi < 5, "minutes": minute,
             "kickoff_time": f"2026-12-0{6 if fi < 8 else 7}T15:00:00Z",
             "team_h_score": None, "team_a_score": None, "stats": []}
        fixtures.append(f)
        if not minute:
            continue
        goals = {h: rnd.choice([0, 0, 1, 1, 2, 3]), a: rnd.choice([0, 1, 1, 2])}
        if minute < 90:
            goals = {t: g * minute // 90 for t, g in goals.items()}
        f["team_h_score"], f["team_a_score"] = goals[h], goals[a]
        bps = {h: [], a: []}
        for tid, opp in ((h, a), (a, h)):
            squad = [e for e in els if e["team"] == tid]
            starters = [e for e in squad if (e["element_type"], e["_k"]) in
                        {(1, 0), (2, 0), (2, 1), (2, 2), (2, 3), (3, 0), (3, 1), (3, 2), (3, 3), (4, 0), (4, 1)}]
            m_of = {}
            for e in starters:
                m_of[e["id"]] = minute if rnd.random() > 0.25 or minute < 70 else rnd.randint(60, 80)
            attackers = [e for e in starters if e["element_type"] >= 2]
            weights = [{2: 1, 3: 3, 4: 5}[e["element_type"]] + (3 if e["_k"] == 0 else 0) for e in attackers]
            scored = {}
            assisted = {}
            for _ in range(goals[tid]):
                s = rnd.choices(attackers, weights)[0]
                scored[s["id"]] = scored.get(s["id"], 0) + 1
                if rnd.random() < 0.75:
                    x = rnd.choice([e for e in attackers if e["id"] != s["id"]])
                    assisted[x["id"]] = assisted.get(x["id"], 0) + 1
            for e in starters:
                pos, mins = e["element_type"], m_of[e["id"]]
                conc = goals[opp]
                m = {"minutes": mins, "goals_scored": scored.get(e["id"], 0), "assists": assisted.get(e["id"], 0),
                     "clean_sheets": 1 if conc == 0 and mins >= 60 else 0, "goals_conceded": conc,
                     "saves": rnd.randint(0, 6) if pos == 1 else 0,
                     "yellow_cards": 1 if rnd.random() < 0.08 else 0,
                     "defensive_contribution": 0 if pos == 1 else rnd.randint(2, 14)}
                b = (6 if mins >= 60 else 3) + m["goals_scored"] * {1: 12, 2: 12, 3: 18, 4: 24}[pos] + m["assists"] * 9
                b += (12 if pos <= 2 and m["clean_sheets"] else 0) + m["saves"] * 2 - m["yellow_cards"] * 3 + rnd.randint(0, 12)
                bps[tid].append({"element": e["id"], "value": b})
                m["bps"] = b
                live[e["id"]]["_m"] = m
                live[e["id"]]["_f"] = f["id"]
        side = {e: "h" for e in [x["element"] for x in bps[h]]}
        allb = sorted(bps[h] + bps[a], key=lambda x: -x["value"])
        f["stats"].append({"identifier": "bps", "h": sorted(bps[h], key=lambda x: -x["value"]),
                           "a": sorted(bps[a], key=lambda x: -x["value"])})
        bon = {"identifier": "bonus", "h": [], "a": []}
        if f["finished"]:
            for el, v in award_bonus(allb).items():
                bon["h" if el in side else "a"].append({"element": el, "value": v})
        f["stats"].append(bon)
    for f in fixtures:
        bon = next((s for s in f["stats"] if s["identifier"] == "bonus"), None)
        if bon:
            for x in bon["h"] + bon["a"]:
                live[x["element"]]["_m"]["bonus"] = x["value"]
    by_id = {e["id"]: e for e in els}
    for pid, L in live.items():
        m = L.pop("_m", None)
        fid = L.pop("_f", None)
        pos = by_id[pid]["element_type"]
        if not m:
            L["stats"] = {"minutes": 0, "total_points": 0, "bonus": 0, "bps": 0}
            continue
        pts = base_points(pos, m) + m.get("bonus", 0)
        L["stats"] = dict(m, total_points=pts, bonus=m.get("bonus", 0))
        L["explain"] = [{"fixture": fid, "stats": [{"identifier": k, "value": v, "points": 0}
                                                  for k, v in m.items() if v and k not in ("bps",)]}]
        by_id[pid]["event_points"] = pts
    for e in els:
        e.setdefault("event_points", 0)
    events = [{"id": i, "name": f"Gameweek {i}", "is_current": i == gw, "is_next": i == gw + 1,
               "finished": i < gw, "average_entry_score": 38 if i == gw else rnd.randint(40, 60),
               "highest_score": 110 if i == gw else rnd.randint(100, 140)} for i in range(1, 39)]
    future = []
    for ev in range(gw + 1, gw + 4):
        order = [t["id"] for t in teams]
        rnd.shuffle(order)
        for i in range(10):
            future.append({"id": 1000 + ev * 10 + i, "event": ev, "team_h": order[i * 2], "team_a": order[i * 2 + 1],
                           "team_h_difficulty": rnd.randint(2, 5), "team_a_difficulty": rnd.randint(2, 5),
                           "started": False, "finished": False, "kickoff_time": None, "stats": []})
    return {"fixtures/?future=1": future,
            "bootstrap-static/": {"events": events, "teams": teams, "elements": els},
            f"event/{gw}/live/": {"elements": list(live.values())},
            f"fixtures/?event={gw}": fixtures}


def demo(path):
    data = build_demo() if not hasattr(demo, "d") else demo.d
    demo.d = data
    if path in data:
        return 200, json.dumps(data[path]).encode()
    m = re.match(r"event/(\d+)/live/", path)
    if m:
        return 200, json.dumps({"elements": []}).encode()
    if path.startswith("fixtures/"):
        return 200, b"[]"
    m = re.match(r"entry/(\d+)/event/(\d+)/picks/", path)
    if m:
        rnd = random.Random(int(m.group(1)))
        els = data["bootstrap-static/"]["elements"]
        chosen, club = [], {}
        for pos, n in ((1, 2), (2, 5), (3, 5), (4, 3)):
            pool = [e for e in els if e["element_type"] == pos]
            rnd.shuffle(pool)
            for e in pool:
                if sum(1 for c in chosen if c["element_type"] == pos) >= n:
                    break
                if club.get(e["team"], 0) < 3:
                    chosen.append(e)
                    club[e["team"]] = club.get(e["team"], 0) + 1
        order = [chosen[0]] + chosen[2:6] + chosen[7:11] + chosen[12:14] + [chosen[1], chosen[6], chosen[11], chosen[14]]
        picks = [{"element": e["id"], "position": i + 1, "multiplier": 2 if i == 9 else (1 if i < 11 else 0),
                  "is_captain": i == 9, "is_vice_captain": i == 5} for i, e in enumerate(order)]
        return 200, json.dumps({"picks": picks, "active_chip": None,
                                "entry_history": {"points": 0, "rank": 4512331, "overall_rank": 812345,
                                                  "event_transfers_cost": rnd.choice([0, 0, 0, 4]), "bank": rnd.randint(0, 25)}}).encode()
    m = re.match(r"entry/(\d+)/$", path)
    if m:
        return 200, json.dumps({"id": int(m.group(1)), "name": "Demo XI", "player_first_name": "Demo",
                                "player_last_name": "Manager", "summary_overall_rank": 812345,
                                "leagues": {"classic": [{"id": 555, "name": "Friends League", "league_type": "x"},
                                                        {"id": 777, "name": "Work League", "league_type": "x"},
                                                        {"id": 314, "name": "Overall", "league_type": "s"}]}}).encode()
    m = re.match(r"leagues-classic/(\d+)/standings/", path)
    if m:
        rnd = random.Random(int(m.group(1)))
        res = [{"entry": 2000 + i, "entry_name": f"{rnd.choice(NAMES)} {rnd.choice(['FC', 'United', 'XI', 'Rovers', 'Athletic'])}",
                "player_name": f"{rnd.choice(NAMES)} {rnd.choice(NAMES)}", "total": rnd.randint(620, 780),
                "event_total": 0} for i in range(12)]
        res.sort(key=lambda r: -r["total"])
        for i, r in enumerate(res):
            r["rank"], r["last_rank"] = i + 1, i + 1
        return 200, json.dumps({"league": {"id": int(m.group(1)), "name": "Friends League" if m.group(1) == "555" else "Demo League"},
                                "standings": {"has_next": False, "page": 1, "results": res}}).encode()
    return 404, json.dumps({"error": "Not in demo data"}).encode()


# ---------------------------------------------------------------- server
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            return self.send(200, PAGE.replace("__DEMO__", "true" if DEMO else "false").encode(), "text/html; charset=utf-8")
        if self.path.startswith("/api/"):
            path = self.path[5:]
            if not SAFE.match(path) or ".." in path:
                return self.send(400, b'{"error":"bad path"}', "application/json")
            code, body = demo(path) if DEMO else fetch(path)
            return self.send(code, body, "application/json")
        self.send(404, b"not found", "text/plain")


PAGE = r'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>FPL Live</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Barlow:wght@500;600;700;800&display=swap" rel="stylesheet">
<style>
:root{--deep:#2b0030;--plum:#37003c;--panel:#46004d;--line:#ffffff22;--ink:#fff;--mut:#d9c6dc;--cyan:#05f0ff;--blue:#7367ff;--green:#00ff85;--pink:#e90052;--grass:#00a04a}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--deep);color:var(--ink);font:16px/1.45 Barlow,system-ui,Segoe UI,sans-serif;overflow-x:clip}
button,input,select{font:inherit}
button{cursor:pointer;border:0;border-radius:8px;min-height:40px;padding:0 14px;background:#ffffff1a;color:#fff;font-weight:600}
button:hover{background:#ffffff2e}button:focus-visible,input:focus-visible,select:focus-visible{outline:3px solid var(--cyan);outline-offset:2px}
button.pri{background:linear-gradient(90deg,var(--cyan),var(--blue));color:var(--plum)}
button:disabled{opacity:.35;cursor:not-allowed}
input,select{background:#fff;color:#222;border:0;border-radius:8px;min-height:42px;padding:0 12px;font-size:16px}
.wrap{max-width:1040px;margin:0 auto;padding:0 max(3vw,12px)}
.top{display:flex;align-items:center;gap:12px;justify-content:space-between;padding:14px 0}
.brand{font-weight:800;font-size:20px;letter-spacing:-.01em}.brand b{color:var(--green)}
.livepill{font-size:13px;color:var(--mut);display:flex;align-items:center;gap:8px}
.dot{width:9px;height:9px;border-radius:50%;background:#888}.dot.on{background:var(--green);box-shadow:0 0 0 0 #00ff8580;animation:p 1.6s infinite}
@keyframes p{70%{box-shadow:0 0 0 8px #00ff8500}100%{box-shadow:0 0 0 0 #00ff8500}}
@media (prefers-reduced-motion:reduce){.dot.on{animation:none}}
.hero{background:var(--plum);border-radius:16px;padding:18px 16px 22px}
.gwnav{display:flex;align-items:center;justify-content:center;gap:16px}
.gwnav h1{font-size:26px;margin:0;font-weight:800}
.gwnav button{width:40px;padding:0;border-radius:50%;background:#ffffff14}
.stats{display:grid;grid-template-columns:1fr 1fr auto 1fr 1fr;align-items:center;gap:10px;margin-top:14px;text-align:center}
.stat b{display:block;font-size:clamp(22px,3.4vw,32px);font-weight:800;line-height:1.1}.stat span{font-size:13px;color:var(--mut)}
.big{background:linear-gradient(135deg,var(--cyan),var(--blue));color:var(--plum);border-radius:14px;padding:12px 26px;min-width:130px}
.big b{font-size:clamp(40px,6vw,58px);line-height:1;display:block;font-weight:800}.big span{font-size:13px;font-weight:600}
.ticker{display:flex;gap:8px;overflow-x:auto;padding:14px 0 4px;scroll-snap-type:x mandatory}
.fx{flex:none;scroll-snap-align:start;background:#ffffff10;border-radius:10px;padding:6px 10px;font-size:14px;display:flex;gap:8px;align-items:center;white-space:nowrap}
.fx .m{font-size:12px;color:var(--mut)}.fx.live{background:#00ff8522}.fx.live .m{color:var(--green);font-weight:700}
.bar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;justify-content:space-between;margin:18px 0 12px}
.seg{display:flex;background:var(--plum);border-radius:10px;padding:4px}.seg button{background:none}.seg button.on{background:#ffffff26}
.acts{display:flex;gap:8px;flex-wrap:wrap}
.pitch{position:relative;border-radius:14px;overflow:hidden;padding:24px 6px 18px;min-height:520px;background:#00953f}
.turf{position:absolute;inset:-90px -10% 0;transform:perspective(900px) rotateX(16deg);transform-origin:50% 100%;
 background:repeating-linear-gradient(180deg,#00a84f 0 56px,#009a48 56px 112px)}
.turf svg{position:absolute;inset:0;width:100%;height:100%}
.rows{position:relative;display:flex;flex-direction:column;gap:clamp(10px,2.4vw,22px)}
.row{display:flex;justify-content:center;gap:clamp(4px,2vw,22px)}
.card{width:clamp(62px,11vw,104px);display:flex;flex-direction:column;align-items:center;background:none;padding:0;min-height:0;border-radius:6px;position:relative}
.card:hover{background:none;transform:translateY(-2px)}
.card svg{width:72%;height:auto;filter:drop-shadow(0 4px 4px #0006)}
.nm{background:#fff;color:#222;width:100%;font-size:clamp(11px,1.5vw,14px);font-weight:700;padding:2px 3px;border-radius:4px 4px 0 0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pt{background:var(--plum);width:100%;font-size:clamp(12px,1.6vw,15px);font-weight:700;padding:2px 0;border-radius:0 0 4px 4px}
.pt.up{background:linear-gradient(90deg,var(--green),#05f0ff);color:var(--plum)}.pt.wait{font-weight:500;font-size:12px;color:var(--mut)}
.badge{position:absolute;top:2px;left:4px;width:22px;height:22px;border-radius:50%;background:#111;color:#fff;font-size:12px;font-weight:800;display:grid;place-items:center}
.prov{position:absolute;top:2px;right:6px;font-size:11px;background:#ffd400;color:#222;border-radius:4px;padding:0 4px;font-weight:800}
.benchwrap{background:#ffffff12;border-radius:12px;margin-top:12px;padding:12px 6px 14px}
.benchwrap h3,.sec h2{margin:0 0 8px;font-size:15px;color:var(--mut);font-weight:600;text-align:center}
.empty{position:relative;text-align:center;padding:120px 20px;font-size:18px}
.empty p{max-width:420px;margin:0 auto 16px}
.warn{background:#ffd40026;border-radius:10px;padding:8px 12px;font-size:14px;margin:0 0 10px}
.sec{margin:28px 0 40px}.sec h2{text-align:left;font-size:24px;color:#fff;font-weight:800}
.filters{display:flex;gap:8px;flex-wrap:wrap;margin:6px 0 12px}
.chip{background:#ffffff14;border-radius:20px;min-height:36px}.chip.on{background:var(--green);color:var(--plum)}
table{width:100%;border-collapse:collapse;background:var(--plum);border-radius:12px;overflow:hidden;font-size:15px}
th,td{padding:9px 10px;text-align:left;border-bottom:1px solid var(--line)}th{font-size:13px;color:var(--mut);font-weight:600}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
tr.click{cursor:pointer}tr.click:hover{background:#ffffff0d}
.pl{display:flex;align-items:center;gap:8px}.pl svg{width:28px;flex:none}.pl small{display:block;color:var(--mut);font-size:12px}
.add{min-height:34px;padding:0 10px;background:var(--green);color:var(--plum)}.add.rm{background:#ffffff22;color:#fff}
.scroll{overflow-x:auto}
.ov{position:fixed;inset:0;background:#0009;display:none;align-items:flex-start;justify-content:center;padding:5vh 12px;z-index:9;overflow-y:auto}
.ov.on{display:flex}
.dlg{background:var(--plum);border-radius:16px;width:min(620px,100%);padding:18px;box-shadow:0 20px 60px #000a}
.dlg h3{margin:0;font-size:22px}.dlg .hd{display:flex;justify-content:space-between;gap:10px;align-items:start;margin-bottom:12px}
.dlg .x{width:40px;padding:0;flex:none}
.brk td{border-bottom:1px solid var(--line)}.brk tr:last-child td{border:0;font-weight:800}
.btns{display:flex;flex-wrap:wrap;gap:8px;margin-top:14px}
.err{background:#e9005233;border-radius:10px;padding:10px 12px;margin:10px 0}
.list{max-height:56vh;overflow-y:auto;margin-top:10px;border-radius:10px}
.up1{color:var(--green);font-size:12px}.dn1{color:#ff5c8a;font-size:12px}.same{color:var(--mut);font-size:12px}
tr.me td{background:#00ff8514}.tag{font-size:11px;background:#ffffff22;border-radius:4px;padding:1px 5px;margin-left:4px;font-weight:700}
.note{color:var(--mut);font-size:13px;margin:8px 0 0}
.sub{position:absolute;top:2px;right:4px;font-size:10px;font-weight:800;border-radius:4px;padding:1px 4px}.sub.in{background:var(--green);color:var(--plum)}.sub.out{background:var(--pink);color:#fff}
.card .prov{top:22px}.card.off{opacity:.55}
.sg{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,2fr);gap:14px;background:var(--plum);border-radius:12px;padding:14px;margin-bottom:10px}
.sg .out{border-right:1px solid var(--line);padding-right:14px}.sg .lbl{font-size:12px;color:var(--mut);font-weight:600;margin-bottom:4px}
.rk{display:inline-grid;place-items:center;width:24px;height:24px;border-radius:50%;background:var(--pink);font-size:12px;font-weight:800;margin-right:6px}
.why{display:flex;flex-wrap:wrap;gap:4px;margin-top:6px}.why span{font-size:12px;background:#e9005233;border-radius:4px;padding:1px 6px}
.cand{display:grid;grid-template-columns:minmax(0,1fr) auto auto;gap:10px;align-items:center;padding:7px 0;border-bottom:1px solid var(--line)}.cand:last-child{border:0}
.gain{color:var(--green);font-weight:700;font-size:14px;white-space:nowrap;text-align:right}
.fdr{display:inline-flex;flex-wrap:wrap;gap:3px;margin-top:3px}.fdr i{font-style:normal;font-size:11px;font-weight:700;border-radius:3px;padding:0 4px;line-height:17px}
.f1,.f2{background:#01fc7a;color:#222}.f3{background:#e7e7e7;color:#222}.f4{background:#ff1751;color:#fff}.f5{background:#80072d;color:#fff}
@media(max-width:640px){.sg{grid-template-columns:1fr}.sg .out{border-right:0;border-bottom:1px solid var(--line);padding:0 0 10px}}
.foot{color:var(--mut);font-size:13px;text-align:center;padding:10px 0 30px}
@media(max-width:640px){.stats{grid-template-columns:1fr 1fr;}.big{grid-column:1/-1;order:-1;justify-self:center}.pitch{min-height:420px}.hide-s{display:none}th,td{padding:8px 6px}}
</style></head><body>
<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs><linearGradient id="shd" x1="0" x2="1"><stop offset="0" stop-color="#000" stop-opacity=".28"/><stop offset=".3" stop-color="#fff" stop-opacity=".12"/><stop offset=".55" stop-color="#fff" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity=".3"/></linearGradient></defs></svg>
<div class="wrap">
 <div class="top"><div class="brand">FPL <b>Live</b></div><div class="livepill"><span class="dot" id="dot"></span><span id="upd">Loading…</span></div></div>
 <div class="hero">
  <div class="gwnav"><button id="prev" aria-label="Previous gameweek">‹</button><h1 id="gwt">Gameweek</h1><button id="next" aria-label="Next gameweek">›</button></div>
  <div class="stats">
   <div class="stat"><b id="avg">–</b><span>Average points</span></div>
   <div class="stat"><b id="hi">–</b><span>Highest points</span></div>
   <div class="big"><b id="mine">0</b><span>Your live points</span></div>
   <div class="stat"><b id="bench">–</b><span>Bench points</span></div>
   <div class="stat"><b id="games">–</b><span id="gamesl">Games live</span></div>
  </div>
  <div class="ticker" id="ticker"></div>
 </div>
 <div id="msg"></div>
 <div class="bar">
  <div class="seg"><button id="vPitch" class="on">Pitch</button><button id="vList">List</button></div>
  <div class="acts"><button class="pri" id="pick">Pick players</button><button id="imp">Import FPL team</button><button id="refresh">Refresh</button></div>
 </div>
 <div id="team"></div>
 <div class="sec">
  <h2>Transfer suggestions</h2>
  <div class="filters" style="align-items:center"><label for="bank" style="color:var(--mut);font-size:14px">Money in the bank £</label><input id="bank" type="number" step="0.1" min="0" inputmode="decimal" style="width:96px"><span style="color:var(--mut);font-size:14px">m</span></div>
  <div id="sugg"></div>
 </div>
 <div class="sec">
  <h2>Mini-league</h2>
  <form class="filters" id="lgf"><select id="lgsel" aria-label="Your leagues" style="flex:1 1 220px"></select><input id="lgid" inputmode="numeric" pattern="[0-9]+" placeholder="or league ID" style="flex:0 1 150px"><button class="pri">Load league</button></form>
  <div id="lgbody"></div>
 </div>
 <div class="sec">
  <h2>Best players this gameweek</h2>
  <div class="filters" id="bpos"></div>
  <div class="scroll"><table id="best"></table></div>
 </div>
 <div class="foot">Unofficial fan tool. Data from the public Fantasy Premier League API, refreshed every 60 seconds while games are live. Points are calculated from the scoring rules; bonus marked <b style="background:#ffd400;color:#222;border-radius:3px;padding:0 3px">B?</b> is provisional until FPL confirms it.</div>
</div>
<div class="ov" id="ov"><div class="dlg" id="dlg"></div></div>
<script>
{
const DEMO=__DEMO__;
const POS={1:'GKP',2:'DEF',3:'MID',4:'FWD'},GOAL={1:10,2:6,3:5,4:4},LIMIT={1:2,2:5,3:5,4:3};
const KIT={ARS:{b:'#db0007',s:'#fff',t:'#fff'},AVL:{b:'#7b0f3d',s:'#9bc6ea',t:'#9bc6ea'},BOU:{b:'#d71920',st:'#111',s:'#111',t:'#111'},BRE:{b:'#e30613',st:'#fff',s:'#e30613',t:'#111'},BHA:{b:'#0057b8',st:'#fff',s:'#0057b8',t:'#fff'},BUR:{b:'#6c1d45',s:'#99d6ea',t:'#99d6ea'},CHE:{b:'#034694',s:'#034694',t:'#fff'},CRY:{b:'#c4122e',st:'#1b458f',s:'#1b458f',t:'#1b458f'},EVE:{b:'#003399',s:'#003399',t:'#fff'},FUL:{b:'#f7f7f7',s:'#f7f7f7',t:'#111'},LEE:{b:'#f7f7f7',s:'#f7f7f7',t:'#1d428a'},LIV:{b:'#c8102e',s:'#c8102e',t:'#fff'},MCI:{b:'#6cabdd',s:'#6cabdd',t:'#1c2c5b'},MUN:{b:'#da291c',s:'#da291c',t:'#fff'},NEW:{b:'#111',st:'#f7f7f7',s:'#111',t:'#111'},NFO:{b:'#dd0000',s:'#dd0000',t:'#fff'},SUN:{b:'#eb172b',st:'#f7f7f7',s:'#eb172b',t:'#111'},TOT:{b:'#f7f7f7',s:'#f7f7f7',t:'#132257'},WHU:{b:'#7a263a',s:'#1bb1e7',t:'#1bb1e7'},WOL:{b:'#fdb913',s:'#fdb913',t:'#231f20'},IPS:{b:'#0044a9',s:'#fff',t:'#fff'},LEI:{b:'#003090',s:'#003090',t:'#fdbe11'},SOU:{b:'#d71920',st:'#fff',s:'#d71920',t:'#111'}};
const GKC=['#2fd06f','#f5d000','#ff7a00','#8e44ec','#00b4d8','#e84393','#3b3b3b','#c6f432'];
const TORSO='M18 6 24 4Q30 10 36 4L42 6 44 22V56H16V22Z',SLV='M42 6 56 16 50 26 44 22ZM18 6 4 16 10 26 16 22Z',CUF='M53.8 14.5 56 16 50 26 47.8 24.6ZM6.2 14.5 4 16 10 26 12.2 24.6Z';
let sid=0;
const $=id=>document.getElementById(id);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const S={els:new Map(),teams:new Map(),events:[],gw:1,cur:1,live:null,fx:[],calc:new Map(),view:'pitch',bpos:0,bsort:'gw',bq:'',ppos:0,pq:'',squad:load(),eff:{xi:[],bench:[],subs:[]},future:[],lg:{id:lget(),data:null,picks:new Map(),busy:false,err:''},timer:null};
function load(){try{const s=JSON.parse(localStorage.getItem('fplLiveSquad'));if(s&&Array.isArray(s.xi))return s}catch(e){}return {xi:[],bench:[],c:null,v:null,entry:null,entryName:''}}
function lget(){try{return localStorage.getItem('fplLiveLeague')}catch(e){return null}}
function lset(v){try{localStorage.setItem('fplLiveLeague',v)}catch(e){}}
function save(){try{localStorage.setItem('fplLiveSquad',JSON.stringify(S.squad))}catch(e){}}
async function api(p){const r=await fetch('/api/'+p);let j=null;try{j=await r.json()}catch(e){}if(!r.ok)throw new Error((j&&j.error)||('HTTP '+r.status));return j}
function msg(t){$('msg').innerHTML=t?'<div class="err">'+esc(t)+'</div>':''}

function shirt(el){const t=S.teams.get(el.team)||{};let k=KIT[t.short_name]||{b:'#888',s:'#aaa',t:'#fff'};
 if(el.element_type===1){const g=GKC[(el.team||0)%GKC.length];k={b:g,s:g,t:'#111'}}
 const id='k'+(++sid);
 const stripes=k.st?`<g clip-path="url(#${id})">${[1,3,5].map(i=>`<rect x="${16+i*4}" y="0" width="4" height="60" fill="${k.st}"/>`).join('')}</g>`:'';
 return `<svg viewBox="0 0 60 60" aria-hidden="true"><defs><clipPath id="${id}"><path d="${TORSO}"/></clipPath></defs><path d="${TORSO}" fill="${k.b}"/>${stripes}<path d="${SLV}" fill="${k.s}"/><path d="${CUF}" fill="${k.t}"/><path d="M24 4Q30 10 36 4" fill="none" stroke="${k.t}" stroke-width="2.6"/><path d="${TORSO}${SLV}" fill="url(#shd)" stroke="#0006" stroke-width=".7"/></svg>`}

function award(list){const out=[];let pos=0,i=0;while(i<list.length&&pos<3){const v=list[i].value;const g=list.slice(i).filter(x=>x.value===v);g.forEach(x=>out.push([x.element,[3,2,1][pos]]));pos+=g.length;i+=g.length}return out}

function compute(){
 const conf=new Map(),prov=new Map();
 for(const f of S.fx){const st=k=>(f.stats||[]).find(s=>s.identifier===k);const b=st('bonus');const bl=b?[...b.h,...b.a]:[];
  if(bl.length){bl.forEach(x=>conf.set(f.id+':'+x.element,x.value));f._b='ok'}
  else if(f.started){const bp=st('bps');const l=bp?[...bp.h,...bp.a].sort((x,y)=>y.value-x.value):[];award(l).forEach(([e,p])=>prov.set(f.id+':'+e,p));f._b='prov'}}
 S.calc.clear();
 for(const le of (S.live?.elements||[])){const el=S.els.get(le.id);if(!el)continue;S.calc.set(le.id,calcPlayer(el,le,conf,prov))}
}
function calcPlayer(el,le,conf,prov){
 const pos=el.element_type,rows=[],s=le.stats||{};let total=0,isProv=false;
 const add=(label,val,pts,force)=>{if(pts||force){rows.push({label,val,pts});total+=pts}};
 const ex=le.explain||[];
 const parts=ex.length?ex.map(x=>({fid:x.fixture,m:Object.fromEntries((x.stats||[]).map(q=>[q.identifier,q.value]))})):(s.minutes?[{fid:null,m:s}]:[]);
 for(const p of parts){const m=p.m,mins=m.minutes||0;
  if(mins)add('Minutes played',mins,mins>=60?2:1,true);
  if(m.goals_scored)add('Goals scored',m.goals_scored,m.goals_scored*GOAL[pos]);
  if(m.assists)add('Assists',m.assists,m.assists*3);
  if(m.clean_sheets&&mins>=60)add('Clean sheet',1,pos<=2?4:pos===3?1:0);
  if(pos===1&&m.saves)add('Saves',m.saves,Math.floor(m.saves/3),true);
  if(m.penalties_saved)add('Penalties saved',m.penalties_saved,m.penalties_saved*5);
  if(m.penalties_missed)add('Penalties missed',m.penalties_missed,-2*m.penalties_missed);
  if(pos<=2&&m.goals_conceded)add('Goals conceded',m.goals_conceded,-Math.floor(m.goals_conceded/2),true);
  if(m.yellow_cards)add('Yellow cards',m.yellow_cards,-m.yellow_cards);
  if(m.red_cards)add('Red cards',m.red_cards,-3*m.red_cards);
  if(m.own_goals)add('Own goals',m.own_goals,-2*m.own_goals);
  let dc=m.defensive_contribution;
  if(dc==null&&parts.length===1)dc=s.defensive_contribution??((s.clearances_blocks_interceptions||0)+(s.tackles||0)+(pos>=3?(s.recoveries||0):0));
  const thr=pos===2?10:pos>=3?12:Infinity;
  if(dc)add('Defensive contributions',dc,dc>=thr?2:0,pos>1);
  let b=0;
  if(p.fid!=null){const k=p.fid+':'+el.id;if(conf.has(k))b=conf.get(k);else if(prov.has(k)){b=prov.get(k);isProv=true}}else b=s.bonus||0;
  if(b)add(isProv?'Bonus (provisional)':'Bonus',b,b);
 }
 return {rows,total,minutes:s.minutes||0,official:s.total_points,prov:isProv,bps:s.bps||0}
}
const ptsOf=id=>S.calc.get(id)?.total||0;
const teamFx=t=>S.fx.filter(f=>f.team_h===t||f.team_a===t);
function oppText(el){const fs=teamFx(el.team);if(!fs.length)return 'No game';return fs.map(f=>{const h=f.team_h===el.team;const o=S.teams.get(h?f.team_a:f.team_h);return (o?o.short_name:'?')+' ('+(h?'H':'A')+')'}).join(', ')}
const started=el=>teamFx(el.team).some(f=>f.started);
const allDone=el=>teamFx(el.team).every(f=>f.finished||f.finished_provisional);

const played=id=>(S.calc.get(id)?.minutes||0)>0;
const doneP=id=>{const el=S.els.get(id);return el?allDone(el):true};
function autoSubs(xi,bench){xi=[...xi];bench=[...bench];const subs=[];
 for(const id of [...xi]){if(played(id)||!doneP(id))continue;const el=S.els.get(id);if(!el)continue;
  for(let j=0;j<bench.length;j++){const b=bench[j],be=S.els.get(b);if(!be||!played(b))continue;
   if((el.element_type===1)!==(be.element_type===1))continue;
   const nx=xi.map(x=>x===id?b:x);if(xi.length===11&&formationIssues(nx).length)continue;
   xi=nx;bench.splice(j,1,id);subs.push([id,b]);break}}
 return {xi,bench,subs}}
function multipliers(){const q=S.squad,e=S.eff,m=new Map();e.xi.forEach(id=>m.set(id,1));
 let cap=q.c&&e.xi.includes(q.c)?q.c:null;
 if(q.c&&(!cap||(!played(cap)&&doneP(cap)))&&q.v&&e.xi.includes(q.v)&&played(q.v))cap=q.v;
 if(cap&&m.has(cap))m.set(cap,2);return m}

function render(){compute();S.eff=autoSubs(S.squad.xi,S.squad.bench);renderHead();renderTeam();renderSugg();renderLeague();renderBest()}
function renderHead(){const ev=S.events.find(e=>e.id===S.gw)||{};
 $('gwt').textContent=ev.name||('Gameweek '+S.gw);
 $('avg').textContent=ev.average_entry_score??'–';$('hi').textContent=ev.highest_score??'–';
 const m=multipliers();let t=0;m.forEach((k,id)=>t+=ptsOf(id)*k);$('mine').textContent=t;
 $('bench').textContent=S.eff.bench.reduce((a,id)=>a+ptsOf(id),0);
 const live=S.fx.filter(f=>f.started&&!f.finished_provisional);
 $('games').textContent=live.length?live.length:S.fx.filter(f=>f.finished_provisional).length+'/'+S.fx.length;
 $('gamesl').textContent=live.length?'Games live':'Games finished';
 $('dot').classList.toggle('on',live.length>0);
 $('prev').disabled=S.gw<=1;$('next').disabled=S.gw>=38;
 $('ticker').innerHTML=S.fx.map(f=>{const h=S.teams.get(f.team_h),a=S.teams.get(f.team_a);const isL=f.started&&!f.finished_provisional;
  const sc=f.started?`${f.team_h_score??0} – ${f.team_a_score??0}`:'v';
  const st=isL?f.minutes+"'":f.finished_provisional?'FT':f.kickoff_time?new Date(f.kickoff_time).toLocaleString([], {weekday:'short',hour:'2-digit',minute:'2-digit'}):'TBC';
  return `<div class="fx${isL?' live':''}"><b>${esc(h?.short_name)}</b> ${esc(sc)} <b>${esc(a?.short_name)}</b><span class="m">${esc(st)}</span></div>`}).join('')}

function card(id,mult,sub){const el=S.els.get(id);if(!el)return '';const c=S.calc.get(id);const q=S.squad;
 const st=started(el);const p=(c?.total||0)*(mult||1);
 const lab=st||c?.minutes?`<div class="pt${p>=6?' up':''}">${p}</div>`:`<div class="pt wait">${esc(oppText(el))}</div>`;
 const bd=q.c===id?'<span class="badge">C</span>':q.v===id?'<span class="badge">V</span>':'';
 return `<button class="card${sub==='out'?' off':''}" data-p="${id}" aria-label="${esc(el.web_name)}">${bd}${sub?`<span class="sub ${sub}">${sub==='in'?'IN':'OUT'}</span>`:''}${c?.prov?'<span class="prov">B?</span>':''}${shirt(el)}<div class="nm">${esc(el.web_name)}</div>${lab}</button>`}

function formationIssues(xi){const n={1:0,2:0,3:0,4:0};xi.forEach(id=>{const e=S.els.get(id);if(e)n[e.element_type]++});const w=[];
 if(xi.length===11){if(n[1]!==1)w.push('exactly 1 goalkeeper');if(n[2]<3)w.push('at least 3 defenders');if(n[3]<2)w.push('at least 2 midfielders');if(n[4]<1)w.push('at least 1 forward')}return w}
function canComplete(xi){const n={1:0,2:0,3:0,4:0};xi.forEach(id=>n[S.els.get(id).element_type]++);if(n[1]>1)return false;
 const need=Math.max(0,1-n[1])+Math.max(0,3-n[2])+Math.max(0,2-n[3])+Math.max(0,1-n[4]);return need<=11-xi.length}

function renderTeam(){const q=S.squad;
 if(!q.xi.length&&!q.bench.length){$('team').innerHTML=`<div class="pitch"><div class="turf">${marks()}</div><div class="empty"><p><b>No players yet.</b> Pick up to 15 players, or import your real FPL team with your team ID.</p><button class="pri" data-a="pick">Pick players</button> <button data-a="imp">Import FPL team</button></div></div>`;return}
 const m=multipliers();const w=formationIssues(q.xi);const E=S.eff;const sin=new Set(E.subs.map(x=>x[1])),sout=new Set(E.subs.map(x=>x[0]));
 const subNote=E.subs.length?`<div class="note" style="margin:0 0 8px">Auto-subs: ${E.subs.map(([o,i])=>esc(S.els.get(o)?.web_name)+' → '+esc(S.els.get(i)?.web_name)).join(', ')}</div>`:'';
 const head=(q.entryName?`<div style="color:var(--mut);margin:0 0 8px">${esc(q.entryName)}</div>`:'')+(q.xi.length<11?`<div class="warn">Starting XI has ${q.xi.length}/11 players. Add more with “Pick players”.</div>`:'')+(w.length?`<div class="warn">Formation needs ${esc(w.join(', '))}.</div>`:'')+(!q.c&&q.xi.length?'<div class="warn">No captain yet. Tap a player to make them captain (double points).</div>':'')+subNote;
 if(S.view==='list'){const all=[...E.xi.map(id=>[id,1]),...E.bench.map(id=>[id,0])];
  $('team').innerHTML=head+`<div class="scroll"><table><thead><tr><th>Player</th><th class="hide-s">Fixture</th><th class="n">Mins</th><th class="n">BPS</th><th class="n">Pts</th></tr></thead><tbody>${all.map(([id,xi])=>{const el=S.els.get(id);if(!el)return '';const c=S.calc.get(id);const k=xi?(m.get(id)||1):1;
   return `<tr class="click" data-p="${id}"><td><div class="pl">${shirt(el)}<div>${esc(el.web_name)}${q.c===id?' (C)':q.v===id?' (V)':''}<small>${esc(POS[el.element_type])} · ${esc(S.teams.get(el.team)?.short_name)}${sin.has(id)?' · auto-sub in':sout.has(id)?' · subbed off':xi?'':' · bench'}</small></div></div></td><td class="hide-s">${esc(oppText(el))}</td><td class="n">${c?.minutes||0}</td><td class="n">${c?.bps||0}</td><td class="n"><b>${(c?.total||0)*k}</b>${k===2?' <small>(×2)</small>':''}</td></tr>`}).join('')}</tbody></table></div>`;return}
 const rows=[1,2,3,4].map(p=>E.xi.filter(id=>S.els.get(id)?.element_type===p));
 $('team').innerHTML=head+`<div class="pitch"><div class="turf">${marks()}</div><div class="rows">${rows.map(r=>`<div class="row">${r.map(id=>card(id,m.get(id),sin.has(id)?'in':'')).join('')}</div>`).join('')}</div></div>`+
  (E.bench.length?`<div class="benchwrap"><h3>Bench</h3><div class="row">${E.bench.map(id=>card(id,1,sout.has(id)?'out':'')).join('')}</div></div>`:'')}
function marks(){return `<svg viewBox="0 0 100 100" preserveAspectRatio="none"><g fill="none" stroke="#fff" stroke-opacity=".8" stroke-width=".35" vector-effect="non-scaling-stroke"><rect x="3" y="14" width="94" height="110"/><rect x="25" y="14" width="50" height="16"/><rect x="38" y="14" width="24" height="6"/><path d="M42 30 Q50 35 58 30"/><line x1="3" y1="92" x2="97" y2="92"/><path d="M38 92 A12 9 0 0 1 62 92"/></g></svg>`}

function renderBest(){
 const chips=[[0,'All'],[1,'Goalkeepers'],[2,'Defenders'],[3,'Midfielders'],[4,'Forwards']];
 $('bpos').innerHTML=chips.map(([k,l])=>`<button class="chip${S.bpos===k?' on':''}" data-bp="${k}">${l}</button>`).join('')+
  `<select id="bsort" aria-label="Sort by"><option value="gw"${S.bsort==='gw'?' selected':''}>Gameweek points</option><option value="season"${S.bsort==='season'?' selected':''}>Season points</option><option value="form"${S.bsort==='form'?' selected':''}>Form</option><option value="bps"${S.bsort==='bps'?' selected':''}>BPS this GW</option></select>`;
 $('bsort').onchange=e=>{S.bsort=e.target.value;renderBest()};
 const key={gw:e=>ptsOf(e.id),season:e=>e.total_points||0,form:e=>parseFloat(e.form)||0,bps:e=>S.calc.get(e.id)?.bps||0}[S.bsort];
 const list=[...S.els.values()].filter(e=>!S.bpos||e.element_type===S.bpos).sort((a,b)=>key(b)-key(a)||(b.total_points-a.total_points)).slice(0,30);
 $('best').innerHTML=`<thead><tr><th class="n">#</th><th>Player</th><th class="n hide-s">Price</th><th class="n hide-s">Mins</th><th class="n">GW pts</th><th class="n hide-s">Season</th><th></th></tr></thead><tbody>${list.map((e,i)=>{const c=S.calc.get(e.id);const ins=inSquad(e.id);
  return `<tr class="click" data-p="${e.id}"><td class="n">${i+1}</td><td><div class="pl">${shirt(e)}<div>${esc(e.web_name)}<small>${esc(POS[e.element_type])} · ${esc(S.teams.get(e.team)?.short_name)}${c?.prov?' · bonus provisional':''}</small></div></div></td><td class="n hide-s">£${(e.now_cost/10).toFixed(1)}m</td><td class="n hide-s">${c?.minutes||0}</td><td class="n"><b>${c?.total||0}</b></td><td class="n hide-s">${e.total_points}</td><td class="n"><button class="add${ins?' rm':''}" data-${ins?'rm':'add'}="${e.id}" aria-label="${ins?'Remove':'Add'} ${esc(e.web_name)}">${ins?'−':'+'}</button></td></tr>`}).join('')}</tbody>`}

const inSquad=id=>S.squad.xi.includes(id)||S.squad.bench.includes(id);
function addPlayer(id){const q=S.squad,el=S.els.get(id);if(!el||inSquad(id))return;
 const all=[...q.xi,...q.bench];
 if(all.length>=15)return toast('Your squad already has 15 players.');
 if(all.filter(x=>S.els.get(x)?.element_type===el.element_type).length>=LIMIT[el.element_type])return toast(`You can only have ${LIMIT[el.element_type]} ${POS[el.element_type]} players.`);
 if(all.filter(x=>S.els.get(x)?.team===el.team).length>=3)return toast('Max 3 players from one club.');
 if(q.xi.length<11&&canComplete([...q.xi,id]))q.xi.push(id);else q.bench.push(id);
 if(q.entry){q.entry=null;q.entryName='Custom squad'}save();render()}
function removePlayer(id){const q=S.squad;q.xi=q.xi.filter(x=>x!==id);q.bench=q.bench.filter(x=>x!==id);if(q.c===id)q.c=null;if(q.v===id)q.v=null;save();render()}
let tt;function toast(t){msg(t);clearTimeout(tt);tt=setTimeout(()=>msg(''),3500)}

function open(html){$('dlg').innerHTML=html;$('ov').classList.add('on');const f=$('dlg').querySelector('input,button');f&&f.focus()}
function close(){$('ov').classList.remove('on')}
function playerDlg(id){const el=S.els.get(id);if(!el)return;const c=S.calc.get(id)||{rows:[],total:0};const q=S.squad;const t=S.teams.get(el.team);
 const inXi=q.xi.includes(id),inB=q.bench.includes(id);
 let swaps='';
 if(inXi||inB){const others=inXi?q.bench:q.xi;const ok=others.filter(o=>{const nx=q.xi.map(x=>x===(inXi?id:o)?(inXi?o:id):x);return !formationIssues(nx).length&&canComplete(nx)});
  swaps=ok.length?`<div style="margin-top:12px;color:var(--mut);font-size:14px">${inXi?'Swap with bench player':'Swap into starting XI for'}</div><div class="btns">${ok.map(o=>`<button data-swap="${o}">${esc(S.els.get(o).web_name)}</button>`).join('')}</div>`:''}
 open(`<div class="hd"><div class="pl" style="gap:12px"><div style="width:54px">${shirt(el)}</div><div><h3>${esc(el.first_name)} ${esc(el.second_name)}</h3><div style="color:var(--mut)">${esc(POS[el.element_type])} · ${esc(t?.name)} · £${(el.now_cost/10).toFixed(1)}m · ${esc(oppText(el))}</div></div></div><button class="x" data-a="close" aria-label="Close">✕</button></div>
 <table class="brk"><thead><tr><th>Statistic</th><th class="n">Value</th><th class="n">Pts</th></tr></thead><tbody>${c.rows.length?c.rows.map(r=>`<tr><td>${esc(r.label)}</td><td class="n">${esc(r.val)}</td><td class="n">${r.pts>0?'+':''}${r.pts}</td></tr>`).join(''):'<tr><td colspan="3" style="color:var(--mut)">'+(started(el)?'Has not played yet.':'Match not started.')+'</td></tr>'}<tr><td>Total this gameweek</td><td></td><td class="n">${c.total}</td></tr></tbody></table>
 <div style="font-size:13px;color:var(--mut);margin-top:6px">BPS ${c.bps||0}${c.official!=null?` · FPL's own live total: ${esc(c.official)}`:''} · Season ${el.total_points} pts · Selected by ${esc(el.selected_by_percent)}%</div>
 <div class="btns">${inXi?`<button data-cap="${id}" ${q.c===id?'disabled':''}>Make captain</button><button data-vice="${id}" ${q.v===id?'disabled':''}>Make vice-captain</button>${q.bench.length<4?`<button data-tob="${id}">Move to bench</button>`:''}`:''}${inB&&q.xi.length<11&&canComplete([...q.xi,id])?`<button data-tox="${id}">Move to starting XI</button>`:''}${inXi||inB?`<button data-rm="${id}">Remove from team</button>`:`<button class="pri" data-add="${id}">Add to my team</button>`}</div>${swaps}`);
 $('dlg').dataset.pid=id}

function pickDlg(){open(`<div class="hd"><h3>Pick players</h3><button class="x" data-a="close" aria-label="Close">✕</button></div>
 <div style="color:var(--mut);font-size:14px;margin-bottom:8px" id="pcount"></div>
 <div class="filters" style="margin:0"><input id="pq" placeholder="Search player or club" value="${esc(S.pq)}" style="flex:1 1 200px">${[[0,'All'],[1,'GKP'],[2,'DEF'],[3,'MID'],[4,'FWD']].map(([k,l])=>`<button class="chip${S.ppos===k?' on':''}" data-pp="${k}">${l}</button>`).join('')}</div>
 <div class="list"><table id="plist"></table></div><div class="btns"><button class="pri" data-a="close">Done</button>${S.squad.xi.length+S.squad.bench.length?'<button data-a="clear">Clear squad</button>':''}</div>`);
 $('pq').oninput=e=>{S.pq=e.target.value;pickList()};pickList()}
function pickList(){const q=S.pq.trim().toLowerCase();const all=[...S.squad.xi,...S.squad.bench];
 $('pcount').textContent=`${all.length}/15 picked · ${[1,2,3,4].map(p=>`${all.filter(x=>S.els.get(x)?.element_type===p).length}/${LIMIT[p]} ${POS[p]}`).join(' · ')}`;
 const l=[...S.els.values()].filter(e=>(!S.ppos||e.element_type===S.ppos)&&(!q||(e.web_name+' '+e.first_name+' '+e.second_name+' '+(S.teams.get(e.team)?.name||'')+' '+(S.teams.get(e.team)?.short_name||'')).toLowerCase().includes(q))).sort((a,b)=>b.total_points-a.total_points).slice(0,80);
 $('plist').innerHTML=`<tbody>${l.map(e=>{const ins=inSquad(e.id);return `<tr><td><div class="pl">${shirt(e)}<div>${esc(e.web_name)}<small>${esc(POS[e.element_type])} · ${esc(S.teams.get(e.team)?.short_name)} · £${(e.now_cost/10).toFixed(1)}m</small></div></div></td><td class="n">${e.total_points} pts</td><td class="n"><button class="add${ins?' rm':''}" data-${ins?'rm':'add'}="${e.id}">${ins?'Remove':'Add'}</button></td></tr>`}).join('')||'<tr><td>No players match.</td></tr>'}</tbody>`}

function impDlg(err){open(`<div class="hd"><h3>Import your FPL team</h3><button class="x" data-a="close" aria-label="Close">✕</button></div>
 <p style="margin-top:0;color:var(--mut)">Your team ID is the number in the address when you open “Points” on the FPL site: fantasy.premierleague.com/entry/<b>1234567</b>/event/13.${DEMO?' (Demo mode: any number works.)':''}</p>
 ${err?`<div class="err">${esc(err)}</div>`:''}
 <form id="impf" class="filters"><input id="eid" inputmode="numeric" pattern="[0-9]+" required placeholder="Team ID" value="${esc(S.squad.entry||'')}" style="flex:1 1 160px"><button class="pri">Import</button></form>`);
 $('impf').onsubmit=async e=>{e.preventDefault();const id=$('eid').value.trim();if(!/^\d+$/.test(id))return;try{await importEntry(id,S.gw);close();render()}catch(x){impDlg(x.message)}}}
function pickLeagues(info){const c=(info.leagues&&info.leagues.classic)||[];const priv=c.filter(l=>l.league_type==='x');return (priv.length?priv:c).map(l=>({id:l.id,name:l.name}))}
async function importEntry(id,gw){const g=Math.min(gw,S.cur);const [info,p]=await Promise.all([api(`entry/${id}/`),api(`entry/${id}/event/${g}/picks/`)]);
 const pk=[...p.picks].sort((a,b)=>a.position-b.position);
 S.squad={xi:pk.slice(0,11).map(x=>x.element),bench:pk.slice(11).map(x=>x.element),c:pk.find(x=>x.is_captain)?.element||null,v:pk.find(x=>x.is_vice_captain)?.element||null,entry:id,leagues:pickLeagues(info),bank:p.entry_history?.bank??0,me:id,entryName:`${info.name||'Team'} · ${info.player_first_name||''} ${info.player_last_name||''}`.trim()+(g!==gw?` (GW${g} picks)`:'')};save()}

document.addEventListener('click',e=>{const b=e.target.closest('[data-tr],[data-lg],[data-copy],[data-p],[data-a],[data-add],[data-rm],[data-cap],[data-vice],[data-tob],[data-tox],[data-swap],[data-bp],[data-pp]');
 if(e.target===$('ov'))return close();if(!b)return;const d=b.dataset,inDlg=b.closest('#dlg'),num=v=>parseInt(v,10);
 if(d.add){e.stopPropagation();addPlayer(num(d.add));if(inDlg){$('plist')?pickList():playerDlg(num(d.add))}return}
 if(d.rm){e.stopPropagation();removePlayer(num(d.rm));if(inDlg){$('plist')?pickList():close()}return}
 if(d.cap){const q=S.squad,id=num(d.cap);if(q.v===id)q.v=q.c;q.c=id;save();render();return playerDlg(id)}
 if(d.vice){const q=S.squad,id=num(d.vice);if(q.c===id)q.c=q.v;q.v=id;save();render();return playerDlg(id)}
 if(d.tob){const q=S.squad,id=num(d.tob);q.xi=q.xi.filter(x=>x!==id);q.bench.push(id);if(q.c===id)q.c=null;if(q.v===id)q.v=null;save();render();return playerDlg(id)}
 if(d.tox){const q=S.squad,id=num(d.tox);q.bench=q.bench.filter(x=>x!==id);q.xi.push(id);save();render();return playerDlg(id)}
 if(d.swap){const q=S.squad,id=num($('dlg').dataset.pid),o=num(d.swap);const inXi=q.xi.includes(id);const out=inXi?id:o,inn=inXi?o:id;
  q.xi=q.xi.map(x=>x===out?inn:x);q.bench=q.bench.map(x=>x===inn?out:x);if(q.c===out)q.c=inn;if(q.v===out)q.v=inn;save();render();return playerDlg(id)}
 if(d.bp!=null){S.bpos=num(d.bp);return renderBest()}
 if(d.pp!=null){S.ppos=num(d.pp);$('dlg').querySelectorAll('[data-pp]').forEach(x=>x.classList.toggle('on',x===b));return pickList()}
 if(d.tr){const [o,n]=d.tr.split(':').map(num),q=S.squad,oe=S.els.get(o),ne=S.els.get(n);if(!oe||!ne||inSquad(n))return;
  q.xi=q.xi.map(x=>x===o?n:x);q.bench=q.bench.map(x=>x===o?n:x);if(q.c===o)q.c=n;if(q.v===o)q.v=n;q.bank=Math.max(0,(q.bank||0)+oe.now_cost-ne.now_cost);
  if(q.entry){q.entry=null;q.entryName=(q.entryName||'').replace(/ \(edited\)$/,'')+' (edited)'}save();render();toast(`Transfer made: ${oe.web_name} out, ${ne.web_name} in.`);return}
 if(d.lg)return leagueTeamDlg(d.lg);
 if(d.copy){const keep=S.squad.leagues,myId=S.squad.me;importEntry(d.copy,S.gw).then(()=>{if(keep&&keep.length)S.squad.leagues=keep;if(myId)S.squad.me=myId;save();close();render();window.scrollTo({top:0,behavior:'smooth'})}).catch(x=>toast(x.message));return}
 if(d.a==='close')return close();if(d.a==='pick')return pickDlg();if(d.a==='imp')return impDlg();
 if(d.a==='clear'){S.squad={xi:[],bench:[],c:null,v:null,entry:null,entryName:''};save();render();return pickList()}
 if(d.p)return playerDlg(num(d.p))});
document.addEventListener('keydown',e=>{if(e.key==='Escape')close()});
$('pick').onclick=pickDlg;$('imp').onclick=()=>impDlg();$('refresh').onclick=()=>{refresh(true);if(S.lg.id)loadLeague(S.lg.id,true)};
$('lgf').onsubmit=e=>{e.preventDefault();const id=$('lgid').value.trim()||$('lgsel').value;$('lgid').value='';S.lg.data=null;loadLeague(id,true)};
$('bank').onchange=e=>{const v=parseFloat(e.target.value);S.squad.bank=isNaN(v)?0:Math.max(0,Math.round(v*10));save();renderSugg()};
$('lgsel').onchange=e=>{S.lg.data=null;loadLeague(e.target.value,true)};
$('vPitch').onclick=()=>{S.view='pitch';$('vPitch').classList.add('on');$('vList').classList.remove('on');renderTeam()};
$('vList').onclick=()=>{S.view='list';$('vList').classList.add('on');$('vPitch').classList.remove('on');renderTeam()};
$('prev').onclick=()=>goto(S.gw-1);$('next').onclick=()=>goto(S.gw+1);

function liveFromPicks(p){const pk=[...(p.picks||[])].sort((a,b)=>a.position-b.position);const chip=p.active_chip;
 const mult=new Map(pk.map(x=>[x.element,x.multiplier]));let subs=[];
 const cap=pk.find(x=>x.is_captain),vice=pk.find(x=>x.is_vice_captain);let capId=cap?.element;
 if(chip!=='bboost'){subs=autoSubs(pk.slice(0,11).map(x=>x.element),pk.slice(11).map(x=>x.element)).subs;subs.forEach(([o,i])=>{mult.set(i,1);mult.set(o,0)})}
 if(cap&&vice){const out=mult.get(cap.element)===0||(!played(cap.element)&&doneP(cap.element));
  if(out&&mult.get(vice.element)>0&&played(vice.element)){if(mult.get(cap.element))mult.set(cap.element,1);mult.set(vice.element,cap.multiplier);capId=vice.element}}
 let pts=0;mult.forEach((m,id)=>pts+=ptsOf(id)*m);
 const hit=p.entry_history?.event_transfers_cost||0;
 const left=[...mult].filter(([id,m])=>m>0&&!doneP(id)&&!played(id)).length;
 return {gw:pts-hit,hit,chip,cap:capId,left,mult,subs}}
function nextFx(team){const out=[];for(const f of S.future){if(f.event<=S.cur||f.event>S.cur+3)continue;
  if(f.team_h===team)out.push({ev:f.event,o:f.team_a,h:1,d:f.team_h_difficulty});else if(f.team_a===team)out.push({ev:f.event,o:f.team_h,h:0,d:f.team_a_difficulty})}
 return out.sort((a,b)=>a.ev-b.ev)}
function fdrHtml(team){const l=nextFx(team);return l.length?`<span class="fdr">${l.map(x=>`<i class="f${x.d}">${esc(S.teams.get(x.o)?.short_name)} ${x.h?'H':'A'}</i>`).join('')}</span>`:''}
function rating(e){const form=parseFloat(e.form)||0,ppg=parseFloat(e.points_per_game)||0,ep=parseFloat(e.ep_next);
 let r=isNaN(ep)?form*.6+ppg*.4:ep*.5+form*.3+ppg*.2;
 const l=nextFx(e.team);const fd=l.length?l.reduce((a,x)=>a+x.d,0)/l.length:3;r*=1+(3-fd)*.12;
 if(e.status!=='a')r*=(e.chance_of_playing_next_round??0)/100;return Math.max(0,r)}
function reasons(e){const w=[],form=parseFloat(e.form)||0,ppg=parseFloat(e.points_per_game)||0;const l=nextFx(e.team);const fd=l.length?l.reduce((a,x)=>a+x.d,0)/l.length:3;
 if(e.status!=='a')w.push((e.chance_of_playing_next_round!=null?e.chance_of_playing_next_round+'% to play · ':'')+(e.news||'Unavailable'));
 if(form<2.5)w.push('Poor form ('+form.toFixed(1)+' pts/game lately)');else if(form<ppg-1.5)w.push('Form dropping off');
 if(fd>=3.6)w.push('Tough fixtures');if(!w.length)w.push('Weakest in your squad');return w}
function suggestions(){const q=S.squad,all=[...q.xi,...q.bench].filter(id=>S.els.has(id));if(!all.length)return [];
 const club={};all.forEach(id=>{const t=S.els.get(id).team;club[t]=(club[t]||0)+1});const bank=q.bank||0;
 const outs=all.map(id=>S.els.get(id)).map(e=>({e,r:rating(e)})).sort((a,b)=>a.r-b.r).slice(0,6);const res=[];
 for(const o of outs){const budget=o.e.now_cost+bank;
  const c=[...S.els.values()].filter(x=>x.element_type===o.e.element_type&&!all.includes(x.id)&&x.now_cost<=budget&&x.status==='a'&&((club[x.team]||0)-(x.team===o.e.team?1:0))<3)
   .map(x=>({e:x,r:rating(x)})).filter(x=>x.r>o.r+.3).sort((a,b)=>b.r-a.r).slice(0,3);
  if(c.length)res.push({o,c,gain:c[0].r-o.r})}
 return res.sort((a,b)=>b.gain-a.gain)}
function renderSugg(){const q=S.squad,bi=$('bank');if(document.activeElement!==bi)bi.value=((q.bank||0)/10).toFixed(1);
 const box=$('sugg');if(!q.xi.length&&!q.bench.length){box.innerHTML='<p class="note">Pick or import your team to get transfer suggestions.</p>';return}
 const L=suggestions();
 if(!L.length){box.innerHTML='<p class="note">No clear upgrades within your budget right now. Your squad looks solid.</p>';return}
 const price=e=>'£'+(e.now_cost/10).toFixed(1)+'m';
 box.innerHTML=L.map((g,i)=>`<div class="sg"><div class="out"><div class="lbl"><span class="rk">${i+1}</span>Sell</div><button class="card" style="width:auto;flex-direction:row;gap:10px;text-align:left" data-p="${g.o.e.id}"><span style="width:40px;display:block">${shirt(g.o.e)}</span><span><b>${esc(g.o.e.web_name)}</b><small style="display:block;color:var(--mut)">${esc(POS[g.o.e.element_type])} · ${esc(S.teams.get(g.o.e.team)?.short_name)} · ${price(g.o.e)} · form ${esc(g.o.e.form)}</small></span></button>${fdrHtml(g.o.e.team)}<div class="why">${reasons(g.o.e).map(r=>`<span>${esc(r)}</span>`).join('')}</div></div>
  <div><div class="lbl">Buy instead (best first)</div>${g.c.map(x=>`<div class="cand"><div class="pl click" data-p="${x.e.id}" style="cursor:pointer">${shirt(x.e)}<div>${esc(x.e.web_name)}<small>${esc(S.teams.get(x.e.team)?.short_name)} · ${price(x.e)} · form ${esc(x.e.form)}</small>${fdrHtml(x.e.team)}</div></div><div class="gain">+${(x.r-g.o.r).toFixed(1)}<small style="display:block;color:var(--mut);font-weight:500;font-size:11px">est. pts/GW</small></div><button class="add" data-tr="${g.o.e.id}:${x.e.id}">Transfer</button></div>`).join('')}</div></div>`).join('')+
  '<p class="note">Ranked by how much each swap should gain per gameweek, from FPL’s expected points, recent form, points per game, the next 3 fixtures (green = easy, red = hard) and injury news. Prices use current prices; your real selling price may be a little lower.</p>'}
async function pool(items,n,fn){let i=0;await Promise.all(Array.from({length:Math.min(n,items.length)},async()=>{while(i<items.length)await fn(items[i++])}))}
async function loadLeague(id,fresh){if(!/^\d+$/.test(String(id||'')))return;S.lg.busy=true;S.lg.err='';renderLeague();
 try{if(fresh||!S.lg.data||String(S.lg.data.league.id)!==String(id))S.lg.data=await api(`leagues-classic/${id}/standings/?page_standings=1`);
  S.lg.id=String(id);lset(S.lg.id);const gw=S.gw;
  await pool(S.lg.data.standings.results,6,async r=>{const k=r.entry+':'+gw;if(!S.lg.picks.has(k)){try{S.lg.picks.set(k,await api(`entry/${r.entry}/event/${gw}/picks/`))}catch(e){S.lg.picks.set(k,null)}}})}
 catch(x){S.lg.err=x.message}
 S.lg.busy=false;renderLeague()}
function renderLeague(){const sel=$('lgsel'),L=S.squad.leagues||[];
 sel.innerHTML=(L.length?L.map(l=>`<option value="${esc(l.id)}"${String(l.id)===S.lg.id?' selected':''}>${esc(l.name)}</option>`).join(''):'<option value="">Import your FPL team to list your leagues</option>');
 sel.disabled=!L.length;
 const b=$('lgbody');const d=S.lg.data;
 if(S.lg.err){b.innerHTML=`<div class="err">${esc(S.lg.err)}</div>`;return}
 if(!d){b.innerHTML=`<p class="note">${S.lg.busy?'Loading league…':'Pick one of your leagues, or type a league ID. It’s the number in the address of the league page: fantasy.premierleague.com/leagues/<b>123456</b>/standings/c'}</p>`;return}
 const cur=S.gw===S.cur;
 const rows=d.standings.results.map(r=>{const p=S.lg.picks.get(r.entry+':'+S.gw);const lv=p?liveFromPicks(p):null;return {r,lv,tot:cur&&lv?r.total-r.event_total+lv.gw:null}});
 rows.sort((a,b)=>cur?((b.tot??-1e9)-(a.tot??-1e9)):((b.lv?.gw??-1e9)-(a.lv?.gw??-1e9)));
 const chipN={bboost:'Bench Boost','3xc':'Triple Captain',freehit:'Free Hit',wildcard:'Wildcard',manager:'Assistant Manager'};
 b.innerHTML=`<div style="font-weight:700;margin-bottom:8px">${esc(d.league.name)}${S.lg.busy?' <span class="note">updating…</span>':''}</div><div class="scroll"><table><thead><tr><th class="n">#</th><th>Team</th><th class="n">GW${S.gw}</th>${cur?'<th class="n">Total</th>':''}<th class="n hide-s">Captain</th><th class="n hide-s">To play</th></tr></thead><tbody>${rows.map((x,i)=>{const r=x.r,lv=x.lv;
  const mv=cur?r.rank-(i+1):0;const arrow=!cur?'':mv>0?`<span class="up1">▲${mv}</span>`:mv<0?`<span class="dn1">▼${-mv}</span>`:'<span class="same">–</span>';
  const cap=lv&&lv.cap?S.els.get(lv.cap):null;
  return `<tr class="click${String(r.entry)===String(S.squad.me||S.squad.entry)?' me':''}" data-lg="${r.entry}"><td class="n">${i+1} ${arrow}</td><td>${esc(r.entry_name)}${lv&&lv.chip?`<span class="tag">${esc(chipN[lv.chip]||lv.chip)}</span>`:''}<small style="display:block;color:var(--mut);font-size:12px">${esc(r.player_name)}</small></td><td class="n"><b>${lv?lv.gw:'–'}</b>${lv&&lv.hit?` <small class="dn1">(−${lv.hit})</small>`:''}</td>${cur?`<td class="n">${x.tot??r.total}</td>`:''}<td class="n hide-s">${cap?esc(cap.web_name):'–'}</td><td class="n hide-s">${lv?lv.left:'–'}</td></tr>`}).join('')}</tbody></table></div>
 <p class="note">${cur?'Live table: official total before this gameweek + live points (captain, chips and transfer hits included). Arrows compare with the official rank. ':''}Automatic substitutions are made once a starter’s match is over and a bench player has played.${d.standings.has_next?' Showing the top 50.':''}</p>`}
function leagueTeamDlg(entry){const r=S.lg.data.standings.results.find(x=>String(x.entry)===String(entry));const p=S.lg.picks.get(entry+':'+S.gw);if(!r)return;
 if(!p)return open(`<div class="hd"><h3>${esc(r.entry_name)}</h3><button class="x" data-a="close" aria-label="Close">✕</button></div><p class="note">No team found for this gameweek.</p>`);
 const lv=liveFromPicks(p);const pk=[...p.picks].sort((a,b)=>a.position-b.position);
 open(`<div class="hd"><div><h3>${esc(r.entry_name)}</h3><div class="note" style="margin:0">${esc(r.player_name)} · GW${S.gw}: ${lv.gw} pts${lv.hit?` (−${lv.hit} hit)`:''}</div></div><button class="x" data-a="close" aria-label="Close">✕</button></div>
 <table><tbody>${pk.map(x=>{const el=S.els.get(x.element);if(!el)return '';const c=S.calc.get(x.element);const m=lv.mult.get(x.element)||0;const pts=(c?.total||0);const si=lv.subs.some(z=>z[1]===x.element),so=lv.subs.some(z=>z[0]===x.element);
  return `<tr class="click" data-p="${el.id}" style="${m===0?'opacity:.55':''}"><td><div class="pl">${shirt(el)}<div>${esc(el.web_name)}${x.element===lv.cap?' (C)':x.is_vice_captain?' (V)':''}<small>${esc(POS[el.element_type])} · ${esc(S.teams.get(el.team)?.short_name)}${si?' · auto-sub in':so?' · subbed off':m===0?' · bench':''} · ${esc(oppText(el))}</small></div></div></td><td class="n">${c?.minutes||0}'</td><td class="n"><b>${m>1?pts*m:pts}</b>${m>1?` <small>(×${m})</small>`:''}</td></tr>`}).join('')}</tbody></table>
 <div class="btns"><button data-copy="${esc(entry)}">Load as my team</button></div>`)}
async function refresh(manual){try{const [live,fx]=await Promise.all([api(`event/${S.gw}/live/`),api(`fixtures/?event=${S.gw}`)]);S.live=live;S.fx=fx;msg('');
  $('upd').textContent=(DEMO?'Demo data · ':'')+'Updated '+new Date().toLocaleTimeString([], {hour:'2-digit',minute:'2-digit',second:'2-digit'});render()}
 catch(x){msg(x.message);$('upd').textContent='Update failed'}}
async function goto(gw){if(gw<1||gw>38)return;S.gw=gw;$('upd').textContent='Loading…';if(S.lg.id)loadLeague(S.lg.id);
 if(S.squad.entry&&gw<=S.cur){try{await importEntry(S.squad.entry,gw)}catch(x){}}
 await refresh()}
async function init(){try{const b=await api('bootstrap-static/');S.events=b.events;b.teams.forEach(t=>S.teams.set(t.id,t));b.elements.forEach(e=>S.els.set(e.id,e));
  const cur=b.events.find(e=>e.is_current)||b.events.find(e=>e.is_next)||b.events[0];S.cur=cur.id;
  const valid=id=>S.els.has(id);S.squad.xi=S.squad.xi.filter(valid);S.squad.bench=S.squad.bench.filter(valid);
  try{S.future=await api('fixtures/?future=1')}catch(x){S.future=[]}
  await goto(S.cur);
  setInterval(()=>{if(S.gw===S.cur&&!document.hidden)refresh()},60000)}
 catch(x){msg('Could not load FPL data: '+x.message+'. Make sure you started the app with “python fpl_live.py” and opened http://localhost:'+location.port+'.');$('upd').textContent='Offline'}}
init();
}
</script></body></html>'''


def main():
    srv, port = None, PORT
    for port in range(PORT, PORT + 20):  # if the old version still holds the port, use the next free one
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
            break
        except OSError:
            continue
    if not srv:
        raise SystemExit("No free port found between %d and %d." % (PORT, PORT + 19))
    url = f"http://localhost:{port}"
    print(f"FPL Live is running at {url}{'  (DEMO data)' if DEMO else ''}")
    print("Keep this window open while you use the app. Close it (or press Ctrl+C) to stop.")
    if "--no-browser" not in sys.argv:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # keep the window open so the error can be read
        import traceback
        traceback.print_exc()
        input("\nSomething went wrong (details above). Press Enter to close...")
