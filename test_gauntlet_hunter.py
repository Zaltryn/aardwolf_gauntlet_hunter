"""Offline tests for gauntlet_hunter.xml.

Runs the plugin's real Lua code (extracted from the XML) under Lua 5.1 via lupa,
against the maze simulator in test_sim.lua. Run: python test_gauntlet_hunter.py
"""
import pathlib
import re
import sys

from lupa.lua51 import LuaRuntime

HERE = pathlib.Path(__file__).parent
xml = (HERE / "gauntlet_hunter.xml").read_text(encoding="utf-8")
plugin_code = re.search(r"<script>\s*<!\[CDATA\[(.*?)\]\]>\s*</script>", xml, re.S).group(1)
sim_code = (HERE / "test_sim.lua").read_text(encoding="utf-8")

lua = LuaRuntime(unpack_returned_tuples=True)
# outside_hunt() runs one 'ghunt' command and reports its messages and moves. It lives in
# the simulator's chunk so it can reach flush_timers and NOTES.
OUTSIDE_HELPER = """
function outside_hunt(kw)
  NOTES = {}
  SIM.walks = 0
  OnHuntAlias(nil, "ghunt " .. kw, {kw}, {})
  flush_timers()
  return {notes = table.concat(NOTES, "\\n"), walks = SIM.walks, hunting = HUNT.hunting}
end
"""
lua.execute(sim_code + OUTSIDE_HELPER)  # host mocks must exist before the plugin loads
lua.execute(plugin_code)
G = lua.globals()


def set_kw(kw):
    G.HUNT["target"] = kw
    G.HUNT["keywords"] = lua.table_from([kw])
run_trial = G.run_trial

N_TRIALS = 300
ROOMS = 30
MAX_STEPS = 2000
failures = []


def fail(msg):
    failures.append(msg)


def set_scan(enabled, style="aardwolf"):
    G.SCAN_ENABLED = enabled
    G.SIM["scan_style"] = style


def check_common(tag, seed, r):
    if r["hunting"]:
        fail(f"{tag} seed={seed}: still hunting at end")
    if r["steps"] >= MAX_STEPS:
        fail(f"{tag} seed={seed}: hit step limit")
    if r["found"] and not r["pos_is_mob"]:
        fail(f"{tag} seed={seed}: reported FOUND but player is not in the mob's room")


# 0. Parser against the real scan output the user pasted (scan_sample.txt).
sample_lines = (HERE / "scan_sample.txt").read_text(encoding="utf-8").splitlines()
expected_hits = {
    "serradwen": [("e", 2)],
    "petunia": [("e", 3)],
    "cephrael": [("e", 1)],
    "inix": [("w", 1)],
    "trixi": [("d", 1)],
    "khadaji": [("d", 1)],
    "bones": [("d", 1)],
    "pigmao": [("here", 0)],   # "Right here": the target is in this room
    "belexus": [("here", 0)],
    "door": [],       # "You see a door" is not a mob line
    "wyrm": [],
}
set_kw("wyrm")
hits, headings = G.ParseScan(lua.table_from(sample_lines))
if headings != 6:
    fail(f"parser: expected 6 recognised headings in the sample, got {headings}")
for kw, want in expected_hits.items():
    set_kw(kw)
    hits, _ = G.ParseScan(lua.table_from(sample_lines))
    got = [(hits[i]["dir"], int(hits[i]["dist"])) for i in range(1, len(hits) + 1)]
    if got != want:
        fail(f"parser: keyword {kw!r} gave {got}, expected {want}")
set_kw("wyrm")

# 0b. Parser against the real "mapper thisroom" output (mapper_sample.txt).
mapper_lines = (HERE / "mapper_sample.txt").read_text(encoding="utf-8").splitlines()
info = G.ParseMapper(lua.table_from(mapper_lines))
if info is None:
    fail("mapper parser: no answer parsed from mapper_sample.txt")
else:
    if info["id"] != "31699":
        fail(f"mapper parser: id {info['id']!r}, expected '31699'")
    if info["area"] != "gauntlet":
        fail(f"mapper parser: area {info['area']!r}, expected 'gauntlet'")
    if info["name"] != "The Gauntlet":
        fail(f"mapper parser: name {info['name']!r}")
    exits = {d: info["exits"][d] for d in ("n", "e", "s", "w")}
    if exits != {"n": "-1", "e": "-1", "s": "-1", "w": "-1"}:
        fail(f"mapper parser: exits {exits} (expected all -1; the 'Exit locks' 0s must be ignored)")

# 1. Reversible maze, scan on: must be complete (finds the mob iff reachable).
set_scan(True)
missed = false_found = correct = 0
for seed in range(1, N_TRIALS + 1):
    set_scan(True)
    r = run_trial(seed, ROOMS, True, False)
    check_common("bidir", seed, r)
    if r["found"] == r["expect"]:
        correct += 1
    elif r["expect"]:
        missed += 1
        fail(f"bidir seed={seed}: mob reachable but not found ({r['last']})")
    else:
        false_found += 1
        fail(f"bidir seed={seed}: found an unreachable mob ({r['last']})")

# 2. One-way maze, scan on: may get stranded, but never a false FOUND.
found_n = stranded = unreachable = 0
for seed in range(1, N_TRIALS + 1):
    set_scan(True)
    r = run_trial(seed, ROOMS, False, False)
    check_common("oneway", seed, r)
    if r["found"]:
        found_n += 1
    elif r["expect"]:
        stranded += 1
    else:
        unreachable += 1

# 3. Maze re-randomized with the old map kept, scan on: never a wrong FOUND.
stale_found = stale_reach = 0
for seed in range(1, 201):
    set_scan(True)
    r = run_trial(seed, ROOMS, True, True)
    check_common("remaze", seed, r)
    if r["expect"]:
        stale_reach += 1
        if r["found"]:
            stale_found += 1

# 4. Speed: same mazes, scan on vs walk-only. Both must be correct.
def batch(scan_on, seeds):
    walks, scans, found_ok = [], [], 0
    for seed in seeds:
        set_scan(scan_on)
        r = run_trial(seed, ROOMS, True, False)
        check_common(f"speed(scan={scan_on})", seed, r)
        if r["found"] == r["expect"]:
            found_ok += 1
        walks.append(r["walks"])
        scans.append(r["scans"])
    return sum(walks) / len(walks), sum(scans) / len(scans), found_ok


seeds = range(1, N_TRIALS + 1)
walk_avg_off, _, ok_off = batch(False, seeds)
walk_avg_on, scan_avg_on, ok_on = batch(True, seeds)
if ok_on != N_TRIALS or ok_off != N_TRIALS:
    fail(f"speed batch: correct on={ok_on}, off={ok_off}, expected {N_TRIALS}")
if walk_avg_on > walk_avg_off:
    fail(f"scan made walking worse on average: {walk_avg_on:.1f} vs {walk_avg_off:.1f}")

# 5. Fallback: scan output not recognised. Must notice once, then walk normally and stay correct.
fallback_ok = fallback_noted = fallback_scanned = 0
for seed in range(1, N_TRIALS + 1):
    set_scan(True, style="none")
    r = run_trial(seed, ROOMS, True, False)
    check_common("fallback", seed, r)
    if r["found"] == r["expect"]:
        fallback_ok += 1
    if r["scans"] > 0:
        fallback_scanned += 1
        if "not recognized" not in r["notes"]:
            fail(f"fallback seed={seed}: scanned but no 'not recognized' note")
    if "not recognized" in r["notes"]:
        fallback_noted += 1
if fallback_ok != N_TRIALS:
    fail(f"fallback: only {fallback_ok}/{N_TRIALS} correct")
if fallback_noted != fallback_scanned:
    fail(f"fallback: note shown {fallback_noted} times but scanned in {fallback_scanned} trials")

# 6. No GMCP and no mapper: text mode must stop with a message, never search or report FOUND.
def check_text_mode_stops(tag, noisy):
    G.SIM["no_gmcp"] = True
    G.SIM["mapper_on"] = False
    G.SIM["noisy"] = noisy
    stopped = 0
    for seed in range(1, N_TRIALS + 1):
        set_scan(True)
        r = run_trial(seed, ROOMS, True, False)
        if r["found"]:
            fail(f"{tag} seed={seed}: reported FOUND without a mapper answer")
        if r["hunting"]:
            fail(f"{tag} seed={seed}: still hunting")
        if r["walks"] != 0:
            fail(f"{tag} seed={seed}: walked {r['walks']} times without a mapper answer")
        if "the hunt is stopped" in r["notes"]:
            stopped += 1
        else:
            fail(f"{tag} seed={seed}: no stop message")
    G.SIM["no_gmcp"] = False
    G.SIM["noisy"] = False
    return stopped


text_stopped = check_text_mode_stops("text", False)
noisy_stopped = check_text_mode_stops("noisy", True)

# 7. No GMCP, but the mapper answers: room ids and area come from the mapper.
#    Identity is exact now, so the search should be as complete as the GMCP run.
G.SIM["no_gmcp"] = True
G.SIM["mapper_on"] = True
mp_found = mp_reach = mp_wrong = mp_stuck = 0
mp_walks = []
for seed in range(1, N_TRIALS + 1):
    set_scan(True)
    r = run_trial(seed, ROOMS, True, False)
    if r["found"] and not r["pos_is_mob"]:
        mp_wrong += 1
        fail(f"mapper seed={seed}: reported FOUND but the player is not in the mob's room")
    if r["hunting"]:
        fail(f"mapper seed={seed}: still hunting at end")
    if r["steps"] >= MAX_STEPS:
        mp_stuck += 1
    if "mapper gave no answer" in r["notes"]:
        fail(f"mapper seed={seed}: mapper answer not read")
    if r["expect"]:
        mp_reach += 1
        if r["found"]:
            mp_found += 1
        else:
            fail(f"mapper seed={seed}: mob reachable but not found ({r['last']})")
    mp_walks.append(r["walks"])
G.SIM["mapper_on"] = False
G.SIM["no_gmcp"] = False

# 9. The mapper must be called as a client command. Sent to the MUD it gets "Unknown command".
G.SIM["no_gmcp"] = True
G.SIM["mapper_on"] = True
set_scan(True)
r = run_trial(7, ROOMS, True, False)
if "mapper gave no answer" in r["notes"]:
    fail("mapper: the mapper answer was not read (is 'mapper thisroom' sent with Execute?)")
G.SIM["mapper_on"] = False
G.SIM["no_gmcp"] = False

# 10. Second hunt on the same map, no reset: a mob placed in a room the first hunt
#     already searched must still be found (rooms are re-checked for each new hunt).
sec_ok = sec_reach = sec_wrong = 0
for seed in range(1, N_TRIALS + 1):
    set_scan(True)
    r = G.run_moved(seed, ROOMS, True)
    if r["found"] and not r["pos_is_mob"]:
        sec_wrong += 1
        fail(f"second hunt seed={seed}: reported FOUND but the player is not in the mob's room")
    if r["expect"]:
        sec_reach += 1
        if r["found"]:
            sec_ok += 1
if sec_ok != sec_reach:
    fail(f"second hunt on the same map missed {sec_reach - sec_ok} of {sec_reach} reachable mobs")

# 11. The look does not show the mob, but the scan's "Right here" does: must stop on the scan.
G.SIM["look_hides_mob"] = True
here_ok = here_reach = 0
for seed in range(1, N_TRIALS + 1):
    set_scan(True)
    r = run_trial(seed, ROOMS, True, False)
    if r["found"] and not r["pos_is_mob"]:
        fail(f"scan-here seed={seed}: reported FOUND but the player is not in the mob's room")
    if r["expect"]:
        here_reach += 1
        if r["found"]:
            here_ok += 1
        else:
            fail(f"scan-here seed={seed}: mob reachable, the look hid it, but the scan did not find it")
G.SIM["look_hides_mob"] = False

# 12. Mobs that only show when you are in the room: "ghunt noscan" must find them by
#     checking each room, and must not scan at all.
G.SIM["unscannable"] = True
G.SIM["cmd_extra"] = "noscan "
ns_ok = ns_reach = ns_wrong = ns_scans = 0
for seed in range(1, N_TRIALS + 1):
    set_scan(True)
    r = run_trial(seed, ROOMS, True, False)
    if r["found"] and not r["pos_is_mob"]:
        ns_wrong += 1
        fail(f"noscan seed={seed}: reported FOUND but the player is not in the mob's room")
    ns_scans += r["scans"]
    if r["expect"]:
        ns_reach += 1
        if r["found"]:
            ns_ok += 1
        else:
            fail(f"noscan seed={seed}: mob reachable and shown in the room, but not found ({r['last']})")
G.SIM["unscannable"] = False
G.SIM["cmd_extra"] = ""
if ns_scans != 0:
    fail(f"noscan still sent {ns_scans} scans")

# 13. "ghunt any a, b": a mob matching either name counts, in the scan or in the room.
any_ok = any_reach = any_wrong = 0
for seed in range(1, N_TRIALS + 1):
    G.SIM["cmd_extra"] = "any ghost, "
    set_scan(True)
    r = run_trial(seed, ROOMS, True, False)
    if r["found"] and not r["pos_is_mob"]:
        any_wrong += 1
        fail(f"any seed={seed}: reported FOUND but the player is not in the mob's room")
    if r["expect"]:
        any_reach += 1
        if r["found"]:
            any_ok += 1
        else:
            fail(f"any seed={seed}: mob reachable but 'any ghost, wyrm' did not find it")
G.SIM["cmd_extra"] = ""

anyr_ok = anyr_reach = 0
for seed in range(1, N_TRIALS + 1):
    G.SIM["unscannable"] = True
    G.SIM["cmd_extra"] = "noscan any ghost, "
    set_scan(True)
    r = run_trial(seed, ROOMS, True, False)
    if r["found"] and not r["pos_is_mob"]:
        any_wrong += 1
        fail(f"any-noscan seed={seed}: reported FOUND but the player is not in the mob's room")
    if r["expect"]:
        anyr_reach += 1
        if r["found"]:
            anyr_ok += 1
        else:
            fail(f"any-noscan seed={seed}: mob reachable but not found")
G.SIM["unscannable"] = False
G.SIM["cmd_extra"] = ""

# 14. 'ghunt image': each scanned room records the mobs listed under "Right here", and the
#     SVG written from that data has one row per recorded room and the right pair counts.
import os
import tempfile
G.OnHuntAlias(None, None, lua.table_from(["reset"]), None)
G.SIM["cluster"] = True
set_scan(True)
r = run_trial(21, ROOMS, True, False)
check_common("image", 21, r)


def expected_for(rid):
    want = set()
    mob = G.SIM["mob"]   # a number in the simulator, while room ids are strings here
    if mob is not None and str(mob) == str(rid):
        want.add("wyrm")
    h = sum(str(rid).encode())   # same hash as cluster_mobs in test_sim.lua
    if h % 3 == 0:
        want |= {"giant skeleton", "pile of bones"}
    if h % 5 == 0:
        want.add("wraith")
    return want


recorded = both = 0
for rid, room in G.HUNT["rooms"].items():
    if room["mobs"] is None and room["floor"] is None:
        continue
    recorded += 1
    want = expected_for(rid)
    for field in ("mobs", "floor"):   # scan list, and room-description list
        if room[field] is None:
            continue
        got = {v for _, v in room[field].items()}
        if got != want:
            fail(f"image room {rid} ({field}): recorded {sorted(got)}, expected {sorted(want)}")
    if {"giant skeleton", "pile of bones"} <= want:
        both += 1
if recorded == 0:
    fail("image: no room recorded any mob data")

svg_dir = tempfile.mkdtemp()
G.IMAGE_PATH = os.path.join(svg_dir, "ghunt_map_test.svg")
G.OnHuntAlias(None, None, lua.table_from(["image"]), None)
if not os.path.exists(G.IMAGE_PATH):
    fail("image: no SVG written")
else:
    svg = open(G.IMAGE_PATH, encoding="utf-8").read()
    if not svg.startswith("<svg"):
        fail("image: file does not start with <svg")
    if svg.count(">room ") != recorded:
        fail(f"image: {svg.count('>room ')} room rows, expected {recorded}")
    if both >= 2 and f"giant skeleton + pile of bones: {both} rooms" not in svg:
        fail(f"image: pair line with {both} shared rooms is missing")
G.SIM["cluster"] = False

# 15. Floor mobs only: a noscan hunt never scans, so every mob must come from the room
#     description. Each visited room must list exactly the mobs placed there.
G.SIM["cluster"] = True
G.SIM["unscannable"] = True
G.SIM["cmd_extra"] = "noscan "
G.OnHuntAlias(None, None, lua.table_from(["reset"]), None)
r = run_trial(22, ROOMS, True, False)
G.SIM["unscannable"] = False
G.SIM["cmd_extra"] = ""
G.SIM["cluster"] = False
check_common("floor", 22, r)
floor_n = 0
for rid, room in G.HUNT["rooms"].items():
    if room["floor"] is None:
        continue
    floor_n += 1
    got = {v for _, v in room["floor"].items()}
    want = expected_for(rid)
    if got != want:
        fail(f"floor room {rid}: recorded {sorted(got)}, expected {sorted(want)}")
    if room["mobs"] is not None:
        fail(f"floor room {rid}: has scan data although noscan never scans")
if floor_n == 0:
    fail("floor: no room recorded room-description mobs")
if r["scans"] != 0:
    fail(f"floor: noscan hunt sent {r['scans']} scans")

# 16. Safeguard: 'ghunt' started outside the Gauntlet must refuse and move nothing.
#     GMCP names the zone up front; the mapper names it on the start look. Both are checked.
def outside_check(tag, no_gmcp):
    G.SIM["no_gmcp"] = no_gmcp
    G.SIM["mapper_on"] = no_gmcp
    tried = refused = 0
    for seed in range(1, 101):
        G.SIM["build"](ROOMS, True)
        outside = [k for k, z in G.SIM["zone"].items() if z != "The Gauntlet"]
        if not outside:
            continue
        G.SIM["pos"] = outside[seed % len(outside)]
        G.SIM["mob"] = G.SIM["start"]
        G.OnHuntAlias(None, None, lua.table_from(["reset"]), None)
        r = G.outside_hunt("wyrm")
        tried += 1
        if r["walks"] != 0:
            fail(f"{tag} seed={seed}: moved {r['walks']} times from outside the Gauntlet")
        if r["hunting"]:
            fail(f"{tag} seed={seed}: still hunting from outside the Gauntlet")
        if "FOUND" in r["notes"]:
            fail(f"{tag} seed={seed}: reported FOUND from outside the Gauntlet")
        if "not in the Gauntlet" in r["notes"]:
            refused += 1
        else:
            fail(f"{tag} seed={seed}: no refusal message ({r['notes']!r})")
    G.SIM["no_gmcp"] = False
    G.SIM["mapper_on"] = False
    return tried, refused


outside_gmcp = outside_check("outside gmcp", False)
outside_map = outside_check("outside mapper", True)
if outside_gmcp[0] == 0 or outside_map[0] == 0:
    fail("outside: the simulator produced no rooms outside the Gauntlet to test from")

print(f"outside start   : refused {outside_gmcp[1]}/{outside_gmcp[0]} (GMCP), "
      f"{outside_map[1]}/{outside_map[0]} (mapper), no moves in either")
print(f"ghunt image     : {recorded} rooms with mob data, {both} with both skeleton and bones")
print(f"floor mobs      : {floor_n} rooms from room descriptions alone (noscan), no scans")
print(f"second hunt, same map: {sec_ok}/{sec_reach} reachable mobs found, wrong FOUND={sec_wrong}")
print(f"noscan, unscannable mob: {ns_ok}/{ns_reach} found, {ns_scans} scans, wrong FOUND={ns_wrong}")
print(f"any a, b      : scan {any_ok}/{any_reach}, room only {anyr_ok}/{anyr_reach}, wrong FOUND={any_wrong}")
print(f"look hides mob: scan finds it {here_ok}/{here_reach} times")
print(f"noisy text mode : stopped with a message in {noisy_stopped}/{N_TRIALS} trials")
print(f"parser sample   : {len(expected_hits)} keyword checks, {headings} headings recognised")
print(f"reversible maze : {correct}/{N_TRIALS} correct, missed={missed}, false_found={false_found}")
print(f"one-way maze    : found={found_n}, stranded={stranded}, mob unreachable={unreachable} (of {N_TRIALS})")
print(f"stale map (200) : found {stale_found} of {stale_reach} reachable mobs")
print(f"walk-only       : {walk_avg_off:.1f} walks per hunt on average")
print(f"with scan       : {walk_avg_on:.1f} walks per hunt, {scan_avg_on:.1f} scans per hunt")
print(f"fallback        : {fallback_ok}/{N_TRIALS} correct, note shown in {fallback_noted}")
print(f"text mode       : stopped with a message in {text_stopped}/{N_TRIALS} trials, no walks, no FOUND")
print(f"no GMCP (mapper): {mp_found}/{mp_reach} reachable mobs found, wrong FOUND={mp_wrong}, hit step limit={mp_stuck}, "
      f"{sum(mp_walks)/len(mp_walks):.1f} walks per hunt")
if mp_found != mp_reach:
    fail(f"mapper mode missed {mp_reach - mp_found} reachable mobs")

if failures:
    print(f"\n{len(failures)} FAILURE(S):")
    for f in failures[:30]:
        print("  -", f)
    sys.exit(1)
print("\nALL CHECKS PASSED")
