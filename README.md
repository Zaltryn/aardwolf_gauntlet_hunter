# Gauntlet Hunter

A MUSHclient plugin for Aardwolf that hunts a mob through The Gauntlet maze. It walks the maze room by room, checks each room for the name, and stops when it finds the mob. It also keeps a map of the rooms it has visited.

## Install

1. Download `gauntlet_hunter.xml` from this repository.
2. In MUSHclient, open **File → Plugins → Add** and choose the file.
3. Aardwolf's mapper plugin must be working. The plugin uses `mapper thisroom` to identify rooms when GMCP isn't loaded.

## Commands

| Command | What it does |
|---|---|
| `ghunt <name>` | Hunt for a mob whose line contains `<name>`, scanning each room |
| `ghunt any <a>, <b>` | Hunt for any of several names |
| `ghunt noscan <name>` | Hunt without scanning, for mobs that only show in the room |
| `ghunt stop` | Stop the hunt; the map is kept |
| `ghunt status` | Show whether a hunt is running and how many rooms are mapped |
| `ghunt map` | List the mapped rooms |
| `ghunt image` | Write `ghunt_map.svg` to the plugin folder: rooms against the mobs seen in them |
| `ghunt reset` | Forget the map |
| `ghunt debug` | Check the GMCP and mapper reads step by step |

The plugin only starts from inside the Gauntlet. Outside it, it refuses and moves nothing.

## Documentation

`ghunt_help.txt` has the full reference: messages, settings, how the search works, troubleshooting, and limits.

## Testing

`test_gauntlet_hunter.py` runs the plugin's Lua against a maze simulator. It needs Python with the `lupa` package:

```
python test_gauntlet_hunter.py
```

## Notes

- The map and mob data live in memory. They are lost when MUSHclient restarts or the plugin is reloaded.
- If something goes wrong, run `ghunt debug` and send the output along with any scan or room text that looked wrong.
