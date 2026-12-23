-- Offline stand-in for MUSHclient and Aardwolf, used only by test_gauntlet_hunter.py.
-- Defines the host functions the plugin calls, plus a random Gauntlet maze.

local DIRS = {"n", "e", "s", "w", "u", "d"}
local OPP = {n = "s", s = "n", e = "w", w = "e", u = "d", d = "u"}
local SCAN_HEAD = {n = "North", e = "East", s = "South", w = "West", u = "Up", d = "Down"}

SIM = {exits = {}, zone = {}, desc = {}, pos = nil, mob = nil, start = nil, ids = {},
       walks = 0, scans = 0, scan_style = "aardwolf", no_gmcp = false,
       mapper_on = false, noisy = false, look_hides_mob = false, unscannable = false, cmd_extra = "", mapdb = {}}
NOTES = {}
BUF = {}        -- the output window: every line shown, in order
TIMERS = {}
sendto = {script = 12}

-- Output window, as MUSHclient provides it: 0-based line numbers, and the oldest
-- lines are dropped once the window holds BUF_MAX lines.
BUF_MAX = 200
local function push(line)
  table.insert(BUF, line)
  if #BUF > BUF_MAX then table.remove(BUF, 1) end
end

function GetLinesInBufferCount()
  return #BUF
end

function GetLineInfo(i, info)
  if info == 1 then return BUF[i + 1] end
  return nil
end

function Note(s)
  table.insert(NOTES, s)
  push(s)
end

function DoAfterSpecial(secs, code, to)
  table.insert(TIMERS, code)
end

function gmcp(path)
  if SIM.no_gmcp then return nil end   -- as if the GMCP handler is not loaded
  if path == "room.info.num" then return tostring(SIM.pos) end
  if path == "room.info.zone" then return SIM.zone[SIM.pos] end
  if path == "room.info.name" then return "The Gauntlet" end
  error("unknown gmcp path " .. tostring(path))
end

-- Text from the MUD: goes to the triggers and to the output window.
local function say(line)
  OnHuntLine(nil, line, {}, {})
  push(line)
end

-- Extra mobs in a room, only when SIM.cluster is on. Chosen from the id so the test can
-- predict them: "giant skeleton" and "pile of bones" always share rooms, the wraith is alone.
SIM.cluster = false
local function cluster_mobs(id)
  local h = 0
  for i = 1, #id do h = h + id:byte(i) end
  local out = {}
  if h % 3 == 0 then
    table.insert(out, "the giant skeleton")
    table.insert(out, "a pile of bones")
  end
  if h % 5 == 0 then table.insert(out, "the wraith") end
  return out
end

local function emit_room(id)
  local inside = SIM.zone[id] == "The Gauntlet"
  local parts = {}
  for _, d in ipairs(DIRS) do
    if SIM.exits[id][d] then table.insert(parts, d) end
  end
  local exit_text = "[ Exits: " .. (#parts > 0 and table.concat(parts, " ") or "none") .. " ]"
  if SIM.noisy then
    -- Layout from the live log: tags, a map drawing, then the exits, then items and mobs.
    -- (Brief output, so no room description.)
    if math.random() < 0.5 then say("│       │") end
    say("{rname}(*) " .. (inside and "The Gauntlet" or "Pre-Battle Room") .. ((id % 2 == 0) and " (G)" or ""))
    say("")
    say("{exits}" .. exit_text)
    if math.random() < 0.4 then say("A small item lies here.") end
  else
    say(inside and "(*) The Gauntlet" or "Pre-Battle Room")
    say(SIM.desc[id] or "A dusty chamber.")
    say(exit_text)
  end
  if SIM.mob == id and not SIM.look_hides_mob then say("A wyrm is standing here.") end
  if SIM.cluster then
    -- Room-description lines, as the real game shows mobs that a scan does not list.
    for _, nm in ipairs(cluster_mobs(tostring(id))) do
      local verb = (nm == "the wraith") and "hovers in the air" or "lies on the floor"
      say(nm:gsub("^%l", string.upper) .. " " .. verb .. " here.")
    end
  end
  say("<100hp 100mn 100mv>")
end

-- Scan in the same layout as the real output: a heading per direction that has a
-- mob, "2 East from here you see:" for distance two, and "     - name" mob lines.
local function emit_scan(pos)
  if SIM.scan_style == "none" then
    return say("You scan around but notice nothing you recognise.")
  end
  say("Right here you see:")
  if SIM.mob == pos and not SIM.unscannable then say("     - A wyrm") end
  if SIM.cluster and not SIM.unscannable then
    for _, nm in ipairs(cluster_mobs(tostring(pos))) do say("     - " .. nm) end
  end
  if SIM.unscannable then say("<100hp 100mn 100mv>") return end
  for _, d in ipairs(DIRS) do
    if d ~= "u" and d ~= "d" then
      local cur = pos
      for k = 1, 3 do
        local nxt = SIM.exits[cur][d]
        if not nxt then break end
        cur = nxt
        if SIM.mob == cur then
          local prefix = (k > 1) and (k .. " ") or ""
          say(prefix .. SCAN_HEAD[d] .. " from here you see:")
          say("     - A wyrm")
        end
      end
    end
  end
  say("<100hp 100mn 100mv>")
end

-- The mapper's "mapper thisroom" answer. It is local to the client, so it is written
-- to the output window only and does not reach the triggers.
local function emit_mapper()
  if not SIM.mapper_on then return end
  local function out(s) push(s) end
  local known = SIM.mapdb[SIM.pos] or {}
  local inside = SIM.zone[SIM.pos] == "The Gauntlet"
  out("Details about this room:")
  out("+---------------------------+")
  out("Name: " .. (inside and "The Gauntlet" or "Pre-Battle Room"))
  out("ID: " .. SIM.pos)
  out("Area: " .. (inside and "gauntlet" or "prebattle"))
  out("Terrain: inside")
  out("Info: maze")
  out("Notes: ")
  out("Flags: norecall")
  out("Exits: ")
  for _, d in ipairs(DIRS) do
    if SIM.exits[SIM.pos][d] then out('"' .. d .. '"="' .. tostring(known[d] or -1) .. '"') end
  end
  out("Exit locks: ")
  for _, d in ipairs(DIRS) do
    if SIM.exits[SIM.pos][d] then out('"' .. d .. '"="0"') end
  end
  out("Ignore exits mismatch: false")
end

function Send(cmd)
  -- Sent to the MUD, so the server answers. "mapper" is not a server command.
  if cmd == "mapper thisroom" then
    return say("Unknown command. Please check the helpfiles.")
  end
  if cmd == "look" then
    return emit_room(SIM.pos)
  end
  if cmd == "scan" then
    SIM.scans = SIM.scans + 1
    return emit_scan(SIM.pos)
  end
  SIM.walks = SIM.walks + 1
  local dest = SIM.exits[SIM.pos][cmd]
  if dest then
    say("You walk " .. cmd .. ".")
    SIM.mapdb[SIM.pos] = SIM.mapdb[SIM.pos] or {}
    SIM.mapdb[SIM.pos][cmd] = dest     -- the mapper learns each exit we walk
    SIM.pos = dest
    emit_room(dest)
  else
    say("Alas, you cannot go that way.")
  end
end

-- Runs a command as if typed: client commands (the mapper) are handled here,
-- everything else goes to the MUD through Send.
function Execute(cmd)
  if cmd == "mapper thisroom" then
    return emit_mapper()
  end
  return Send(cmd)
end

-- Builds a random maze of n Gauntlet rooms. bidir=true makes every exit reversible.
-- bidir=false makes exits one-way, so the player can get stranded.
function SIM.build(n, bidir)
  SIM.exits, SIM.zone, SIM.desc, SIM.ids = {}, {}, {}, {}
  SIM.mapdb = {}   -- a new maze: the mapper forgets what it learned
  for i = 1, n do SIM.ids[i] = 1000 + i end
  for _, id in ipairs(SIM.ids) do
    SIM.exits[id] = {}
    SIM.zone[id] = "The Gauntlet"
    SIM.desc[id] = (math.random() < 0.25) and "A wyrm-shaped carving stands here." or "A dusty chamber."
  end
  for _ = 1, n * 6 do
    local a = SIM.ids[math.random(n)]
    local b = SIM.ids[math.random(n)]
    local d = DIRS[math.random(#DIRS)]
    if a ~= b and SIM.exits[a][d] == nil then
      if bidir then
        if SIM.exits[b][OPP[d]] == nil then
          SIM.exits[a][d] = b
          SIM.exits[b][OPP[d]] = a
        end
      else
        SIM.exits[a][d] = b
      end
    end
  end
  -- Two outside rooms, each reachable by one bidirectional exit (a zone-leaving trap).
  for k = 1, 2 do
    local out = 2000 + k
    local a = SIM.ids[math.random(n)]
    local d = DIRS[math.random(#DIRS)]
    if SIM.exits[a][d] == nil then
      SIM.exits[out] = {[OPP[d]] = a}
      SIM.exits[a][d] = out
      SIM.zone[out] = "Pre-Battle Room"
      SIM.desc[out] = "A quiet antechamber."
    end
  end
  SIM.start = SIM.ids[1]
end

-- Rooms the plugin may legitimately reach from start: same zone, via exits only.
local function reachable_set(start)
  local seen, q, head = {[start] = true}, {start}, 1
  while head <= #q do
    local r = q[head]
    head = head + 1
    for _, d in ipairs(DIRS) do
      local nx = SIM.exits[r][d]
      if nx and not seen[nx] and SIM.zone[nx] == "The Gauntlet" then
        seen[nx] = true
        table.insert(q, nx)
      end
    end
  end
  return seen
end

local function flush_timers()
  local guard = 0
  while #TIMERS > 0 do
    local code = table.remove(TIMERS, 1)
    assert(loadstring(code))()
    guard = guard + 1
    if guard > 100000 then error("timer loop did not end") end
  end
end

local function hunt_once(keyword)
  NOTES = {}
  local arg = (SIM.cmd_extra or "") .. keyword
  OnHuntAlias(nil, "ghunt " .. arg, {arg}, {})
  flush_timers()
  local found = false
  for _, s in ipairs(NOTES) do
    if s:find("FOUND", 1, true) then found = true end
  end
  return {
    found = found,
    hunting = HUNT.hunting,
    steps = HUNT.steps,
    last = NOTES[#NOTES] or "",
    notes = table.concat(NOTES, "\n"),
  }
end

-- One scenario. remaze=true: hunt once, rebuild the maze, then hunt again with the old map.
-- Walk and scan counts are for the final hunt only.
function run_trial(seed, n, bidir, remaze)
  math.randomseed(seed)
  SIM.build(n, bidir)
  SIM.pos = SIM.start
  HUNT.rooms = {}
  if math.random() < 0.1 then
    SIM.mob = SIM.start
  else
    SIM.mob = SIM.ids[math.random(2, #SIM.ids)]
  end
  if remaze then
    hunt_once("wyrm")
    SIM.build(n, bidir)
    SIM.pos = SIM.start
    if math.random() < 0.5 then SIM.mob = SIM.ids[math.random(2, #SIM.ids)] end
  end
  local expect = reachable_set(SIM.start)[SIM.mob] == true
  SIM.walks, SIM.scans = 0, 0
  local r = hunt_once("wyrm")
  r.pos_is_mob = (SIM.pos == SIM.mob)
  r.expect = expect
  r.walks = SIM.walks
  r.scans = SIM.scans
  return r
end

-- A full search for a mob that is not there ("ghost"), then a search for "wyrm" on the
-- same map, with the wyrm placed anywhere. The player stays where the first search ended.
function run_moved(seed, n, bidir)
  math.randomseed(seed)
  SIM.build(n, bidir)
  SIM.pos = SIM.start
  HUNT.rooms = {}
  SIM.mob = nil
  hunt_once("ghost")
  SIM.mob = SIM.ids[math.random(1, #SIM.ids)]
  local expect = reachable_set(SIM.pos)[SIM.mob] == true
  SIM.walks, SIM.scans = 0, 0
  local r = hunt_once("wyrm")
  r.pos_is_mob = (SIM.pos == SIM.mob)
  r.expect = expect
  r.walks = SIM.walks
  return r
end
