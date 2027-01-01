# The edit worker protocol (D33, Slices 1, 3 and 4)

How the app's core (Rust, `app/core/src/edit.rs`) talks to the Python edit worker (`stages/edit/worker.py`). The core
owns the HTTP side, the command table, argument checks, sessions, snapshots, undo, the log and saving a version. The
worker owns the model while a session is open: mesh, UVs, all four texture maps, named selections, skeleton, weights
and clips. This file is the contract between the two; where the code disagrees with it, one of them is a bug.

Version 1 of the protocol. A change that breaks it raises `protocol` and changes this file in the same commit.

## 1. One process per open session

- The core starts the worker when a session opens (`edit_open`) or when a call reaches a session whose worker is not
  running (after a crash, or a session left open by an app that closed):

  ```
  <py> -u <pipeline>/stages/edit/worker.py --session <asset>/edits/<id>
  ```

  `<py>` is the settings' `py` (the app's Python, `Settings::python`), `<pipeline>` the settings' checkout. The working
  folder is the checkout. The environment is the app's tool environment plus `PYTHONUNBUFFERED=1`. No model is loaded
  and nothing is downloaded: numpy on the CPU only.
- **stdout carries protocol lines only.** Each line is one JSON object, UTF-8, ending in `\n`, with no newline inside it.
  Anything the worker wants to say for a person goes to **stderr**; the core appends stderr to
  `edits/<id>/worker.log` and quotes its last lines when the worker dies.
- **One request at a time.** The core sends a request and waits for its answer before sending the next. The worker never
  writes a line that is not the answer to the request in hand, except the hello.
- **The hello.** The worker's first stdout line, before reading anything:

  ```json
  {"hello": "pipeline-edit-worker", "protocol": 1, "commands": ["open", "load", "save", "summary", "look", "..."]}
  ```

  `commands` lists every request `cmd` it serves. The core refuses a table command whose `cmd` is missing from it with
  "<name> is not built yet" (status 400) and does not send it. A hello with another `protocol`, or none within 30 s,
  stops the worker and refuses the call.
- **Quitting.** The core sends `{"id": N, "cmd": "quit", "args": {}}` (the worker answers `{"id": N, "ok": true,
  "result": null}` and exits 0) or closes stdin (the worker exits 0 at end of input). A worker still there 3 s later is
  killed.

## 2. Requests and answers

Request (core to worker):

```json
{"id": 12, "cmd": "select", "args": {"name": "lower_jaw", "where": {"box": {"min": [0, 0.1, 0.2], "max": [0.05, 0.2, 0.3]}}}}
```

- `id` counts up from 1 for each worker process. `cmd` is the command name. `args` is what the caller sent, **already
  checked by the core against the command's schema** (types, required fields, enums, ranges; unknown fields refused, also
  inside a nested `where` of `and`, `or` and `not`), with `session` removed and null values left out. The worker checks what only it can know: bone, clip and selection names, whether a point is inside
  the model, whether a cut leaves the model in one piece, and so on.

A success:

```json
{"id": 12, "ok": true, "changed": true, "result": {"name": "lower_jaw", "triangles": 212, "bounds": {"min": [...], "max": [...]},
  "pictures": [{"name": "highlight", "rel": "edits/dog-1a2b3c/pictures/0012-highlight.png"}],
  "summary": {"triangles": 1106, "...": "...", "selections": ["lower_jaw"], "changed": "selected lower_jaw: 212 triangles"}}}
```

- **Every answer with `changed: true` carries the summary (section 6) as `result.summary`.** The core keeps the newest
  one for `edit_list` and the app's row, and takes `summary.changed` as the line that says what this call did.

A refusal:

```json
{"id": 12, "ok": false, "error": "no bone named jaw2", "valid": ["root", "spine_1", "neck_1", "head", "jaw"]}
```

- `changed` is true only when the command changed the model (mesh, UVs, paint, selections, skeleton, weights or clips).
  Selections count as the model: a later undo must also take back a `select`.
- `error` is one plain sentence that says what to do. `valid` lists the names or values that would have been accepted
  (bones, selections, clips, eases, views, channels); `[]` when there is no list to give. **An unknown name is always
  refused, never ignored.**
- **A refusal changes nothing.** The worker checks everything before it changes anything. The core also puts back the
  last snapshot and sends `load` after any refusal of a command that may change the model, so a half-done change can
  never stay.
- A Python exception is answered as a refusal (`"error": "<cmd> failed: <exception in one line>", "valid": []`) with the
  traceback on stderr; the worker keeps running.

## 3. The session folder

```
<asset>/edits/<id>/
    session.json        core: {id, asset, from, stem, by, opened, history, tags, seq}
    edit.json           core: the log, one entry per call (section 5)
    model/              worker: the live model, everything needed to go on (format the worker's own)
    model/tex/<map>.png worker: each map a paint changed (D49), lossless; state.json maps_changed lists them
    model/inside.*      worker: the inside parts (D61), .npz, .png and .json; there only while the model has any
    snaps/<k>/          core: a copy of model/ after change k (k = 0 is the model as opened)
    pictures/           worker: every PNG a call drew
    worker.log          core: the worker's stderr
```

- **`model/` is the whole state.** Before it answers a request with `changed: true`, the worker writes everything it
  holds to `model/`: a later worker started with `load` must carry on exactly where this one stopped. Requests answered
  with `changed: false` never write in `model/`.
- **The maps.** Until a paint, the maps are read from the opened file (`model/source.glb`). A command that writes
  texels (`paint`, `recolour`, `metal`, `weather`) writes each changed map to `model/tex/<map>.png` and lists it in `state.json`
  `maps_changed`; `load` reads exactly the maps that list names from `tex/` over the opened file's, never by which
  files happen to be there. So a snapshot, undo, rollback and a new worker carry the paint, and a snapshot from
  before any paint (an empty list) gives the opened maps.
- **Snapshots are the core's.** After each `changed: true` answer the core copies `model/` to `snaps/<k>/` (clones on
  APFS). `undo` and `rollback` copy a snapshot back over `model/` and send `load`. A worker that dies loses nothing: the
  core puts the newest snapshot back and starts a new worker with `load`.
- **Pictures** go in `pictures/`, named `<id as 4 digits>-<what>.png`, so a later call never overwrites an earlier
  picture. In answers they are listed as `pictures: [{name, rel}]`, `rel` relative to the asset folder; the core adds
  `url` (`/api/file?asset=<asset>&rel=<rel>`) to each before it answers the caller.
- The worker writes nothing outside `edits/<id>/`, except `save`'s `dir`.

## 4. The worker's own requests

The core sends these; callers never see them by these names.

| cmd | args | result |
|---|---|---|
| `open` | `master` (absolute path of the version's `export/<stem>/master.glb`, else `<stem>.glb`), `asset_json` (its asset.json or null), `stem`, `kind` (D34, or null), `height_m` (the asset's real height, D31, or null), `budget` (the kind's triangle budget), `faces` (the setting, or null), `settings` (the version's merged settings) | the summary (section 6). The worker resolves the kind as make-asset does (`stages/common/kinds.py`: the setting, the guess kept with the height, the asset's own words, else prop) and answers it with `kind_from`. It keeps the budget (`faces` when it is a number, else the kind's) with the model but does not answer it: an edit has no triangle budget (D41). The core keeps the worker's kind; its own budget is only the floor of check_master's limit at save. Reads the GLB with every map and extra, writes `model/`. A model it cannot hold is refused in words ("this model has 2 meshes; only one is supported") |
| `load` | none | the summary, read back from `model/` |
| `summary` | none | the summary |
| `save` | `dir` (absolute, an empty folder the core made: the new version's `export/<stem>/`), `inside` (true: keep the inside parts, D61) | `{files: ["master.glb", "asset.json"], rigged, clips: [names], summary}`. Writes `dir/master.glb` **compacted** (no unused corners or bytes, so `check_master`'s `no_dense` and `no_extra_bytes` pass), with the material and all four maps kept, plus the skin and clips when there are any; and `dir/asset.json`: the opened asset.json (or, with none, what `stages/export/master/master.py` writes) with these fields brought up to date, named as master.py names them: `master.bytes` and `master.sha256` (of the new file; `master.from` = `{path, bytes, sha256}` of the opened master, `master.changes` = `[]`, `master.proof` = null), `size_m {x, y, z}` (rounded to 4 places, as check_master compares them), `bounds_m {min, max}`, `mesh {meshes, primitives, triangles, vertices, attributes}`, `rig` = `{skins, joints (a count), clips: [names]}` when skinned else null, `static` = not skinned, `collider` (worked out again as master.py does), `engines` = `{}`. Everything else (material, delit, textures, bake) is kept as it was. Each image a changed map is drawn from (`maps_changed`) is written again from the session's pixels as PNG in the image's own mode; every other image keeps its bytes exactly; asset.json's `master.maps_changed` lists the maps written again and `master.unchanged` names what is not. It never runs check_master itself: the core does, and the core also copies `dir/master.glb` to the new version's `<stem>.glb`, the model the app shows |
| `quit` | none | null |

With `inside` true, `save` also writes `dir/with_inside.glb` (the same skin, skeleton and clips, then one mesh a region and
material) and lists it in `files` and in asset.json's `inside`; it is refused when there are no inside parts or they are out
of date. The result has `inside`, `kept` or `left out`, only when the session has inside parts, and when kept `cuts`: `{places: [names], left_out: [{name, why}]}`
(D64, below).

### How the core saves (for reference; the worker does not do this)

1. Refused while the asset is being made, and when the session has no change.
2. Makes `takes/.edit-<id>/` holding `export/<stem>/` (the worker's `save` writes there), `settings.json` and
   `concept/` cloned from the opened version (so the version shows its drawing, and a later make from it reuses the
   drawing), `edit.json`, and `edit/` with every picture the session drew (its `pictures/`; a rigged version cannot be
   opened again to draw more). The answer's `pictures` gives `{kept, folder}`.
3. Runs `<py> -B stages/export/master/check_master.py <master.glb> --size <size> --max-tris <limit> --json`, with the
   version's texture size and, as the limit, the larger of the kind's budget and the model's triangles, so the count is
   never a failure; an edit has no triangle budget and no row says anything about one (D41). check_master's own
   `triangles` row ("N triangles, limit M") is rewritten to the two counts with no limit ("1254 triangles; 1106 when
   the session opened (information: an edit has no triangle budget)", D46). The answer gives `triangles` and
   `triangles_from` as information. Any `FAIL` row refuses the save, quoting the rows, and the session
   stays open.
4. Writes `version.json` (`why: {kind: "edit", text, by, from}`, state `done`, `checks` counted from the rows) and
   renames the folder to `takes/<N+1>/`, N+1 taken at that moment.

## 5. The log (`edit.json`)

The core writes it, never the worker:

```json
{"session": "e5f1", "asset": "dog", "from": 2, "by": "Claude Code", "opened": "2026-12-18T15:58:00Z",
 "calls": [{"seq": 1, "at": "...", "name": "select", "args": {...}, "ok": true, "changed": true, "answer": {...}},
           {"seq": 2, "at": "...", "name": "keys", "args": {...}, "ok": false, "error": "...", "valid": [...]}]}
```

`undo`, `checkpoint`, `rollback` and `edit_save` are logged too. On save the log is copied to `takes/<N+1>/edit.json`.

## 6. The summary

Every command that changes the model answers its own result plus `summary`, and so do `undo` (`{changed, summary}`) and
`rollback` (`{tag, changed, summary}`, D46); `edit_open` answers `{session, asset, from, summary}`. All lengths are metres in the model's own glTF axes (y up, the ground at its lowest point).

```json
{"triangles": 1106, "triangles_from": 1106, "kind": "animal",
 "bounds": {"min": [-0.14, 0.0, -0.31], "max": [0.14, 0.62, 0.33]}, "height_m": 0.62,
 "pieces": 1, "open_edges": 0, "holes": [],
 "maps": ["baseColor", "metallicRoughness", "normal", "occlusion"],
 "skinned": false, "joints": [], "clips": [],
 "selections": ["lower_jaw"], "front": "+z",
 "changed": "cut lower_jaw free; 0 open edges"}
```

`triangles_from` is the count the session opened with. Both counts are information, never a limit: an edit has no
triangle budget (D41, the owner: "there should be no budget limits"), so the summary no longer gives the kind's. `holes`
lists the openings when `open_edges` is above 0, `front` is the way the model faces (asset.json's `axes.front` when it
says `-z`, `+x` or `-x`, else `+z`; the named views turn with it, so `front` shows the face and `right` its right side, D46), `{hole, edges, centre, across}`, the longest first; `fill` takes
`hole` by that number. A session opened before `triangles_from` was kept reads it from the opened file.

`maps` is unchanged by a paint: the same four maps, at the same size.

`inside` is there only when the model has inside parts (D61): `{parts, regions, materials, triangles, maker, out_of_date}`.
`out_of_date` is null, or says which of the joints, the skin weights and the skin's shape changed since they were made.

`changed` is one plain line for this command (null for `open`, `load` and `summary`); the app shows it on the open
session's row (D33, plan section 5). `open`, `load` and `summary` answer the summary itself as `result`; every request
answered with `changed: true` puts it at `result.summary`.

## 7. The commands the worker serves (Slices 1, 3 and 4)

The arguments are the table's (`GET /api/<name>`), which is the source of truth for names, types and defaults. In short:

| cmd | changes | args (besides `session`) | result |
|---|---|---|---|
| `look` | no | `views` (front, back, left, right, top, three_quarter, turned to the summary's `front`; or `{from, at}` cameras in the model's own axes), `size`, `highlight` (a selection), `colour_by` (`paint`, `part`, `bone`, `weight:<bone>`), `ticks` (labelled in the model's own coordinates, also along a negative axis), `wire` (the visible triangles' edges), `sheet` (every view in one picture), `clip`+`time` (a pose) | `pictures`, one per view (or one sheet), textured in the PSX look with nearest texels; each `{name, rel, path}`, `path` the absolute file |
| `measure` | no | `what` (`bounds`, `height`, `distance`), `a`, `b` (points, for distance) | metres |
| `slice` | no | `axis`, `bins`, `within` (`{min, max}`) | `bands: [{from, to, triangles, gap}]` |
| `paint_at` | no | one of `point`, `box`, `select` | `{colour, brightness, darkest: {point, colour}}` |
| `select` | yes | `name`, `where` (`box`, `sphere`, `plane {point, normal, side}`, `piece`, `selection`, `next_to` (a selection and every triangle with a corner on one of its spots: a cut part's rim along the cut), `paint {colour, within}` (a triangle's paint, the mean of 28 points over its texture, within `within`, default 90, of the colour; paint_at on a part gives its mean), `lasso {view, points, size, through}`, `pick {view, at, size}`, `linked {from, within}` (Slice 4, D50), `and`, `or`, `not`) | `{name, triangles, bounds, pictures}`; with a lasso or pick, `pictures[1]` is that view with the polygon or point and the selection |
| `selections` | no | none | `[{name, triangles}]` |
| `cut` | yes | `between` (`[selection, "rest"]`) or `plane`, `cap` (`{paint: "darkest" or [r, g, b], inside}`), `gap` | `{triangles_added, open_edges, caps: [names]}` |
| `rig_auto` | yes | `kind` | `{joints: [{name, parent, head, tail}]}`, or a refusal naming why ("four-legged animals only in Slice 1") |
| `bone_add`, `bone_set` | yes | `name`, `parent`, `head`, `tail` | the bone |
| `skin_auto` | yes | none | `{corners_weighted, largest_jump, leg_tops, thin}`; `thin` is `{turned, split}`: before the muscle, long thin triangles below the head get their long edge laid the other way where the shape and the paint hardly move, or a corner on it where they would (two triangles more, never past the 4,000 the muscle is made for), because a sliver can fold flat while its edges keep their length (`slivers.py`, D80); `leg_tops.used` is how the skin round the tops of a four-legged animal's legs was made: `muscle` (over a soft body its own walk and trot move, D60; the outer skin of the upper fore leg goes with the leg and the flank, chest and breast round it give way, D62; no edge is left to take all the stretch, and the lower legs are fitted too, D78; triangles still badly squashed or stretched are then mended a few spots at a time, D80; up to 2,500 triangles a few moments of the bigger moves are fitted to as well, and the neck, tail and ears where those tear them, D85; at last all weights move together so that fewer triangles are crushed or drawn out in those moves, D87), `tied` (the plain rule) or `heat` (as every other part), and `why` when it is not `muscle`; `leg_tops.before` and `leg_tops.muscle` give `ruined`, how many triangles anywhere on the body are ever under 0.35 or over 2 times their rest width in the walk and the trot, and `narrowest` and `widest`. `leg_tops.moves_before` and `leg_tops.moves` give the same for the bigger moves, or `leg_tops.without_moves` says why they were left out. `leg_tops.eased` tells of that last step, after which the numbers above are measured again: `ruined_before` and `ruined` (walk and trot, moves, fixed poses), and when it was no better, `left_out` with the reasons in `tried`; the skin is then the one before it. The muscle takes three to four minutes of processor time on 1,100 triangles; above 4,000 it is left out |
| `weights` | yes | `bone`, `select`, `value`, `blend` | `{spots_set, corners_changed, across_cut, largest_jump}` |
| `stiff` | yes | `joints` (`[bone or {bone, at, normal, swing, ball}]`, default every bone but the body's), `swing` (degrees, default 5), `ball` (default 1) | `{parts: [{bone, triangles}], joints: [{bone, turns_on, at, moved, width, ends}], left_out: [{bone, why}], bones_with_no_part, texels, density, free_after, pictures}`; cuts the model into closed parts, each on one bone at full weight, and moves each bone's head to the middle of its cut (D70). Selections named after the bones, and `joint_ends` |
| `joint_sweep` | no | `joints`, `most` (degrees, default 120) | `{joints: [{joint, width, crack_at_rest, "rx+": {clear, usable, stops, sinks, opens}, "rx-" ...}], step, most, touch_m, note}`; any model whose corners each hang on one bone (D70) |
| `inside_make` | yes | `maker` (`anatomy`) | `{parts, regions, materials, triangles, maker, left_out: [{name, why}], slimmed: [names], shows: [{name, of_body_length}], eyes: "found" or "not found", fitted_to: [clips], moments, bones_that_give: [{bone, of_body_length}]}`; replaces the inside parts there were (D61) |
| `inside_remove` | yes | `region` | `{removed, left}`; without `region`, all of them |
| `clip` | yes | `name`, `seconds`, `fps`, `loop` | the clip; clips already there are kept |
| `keys` | yes | `clip`, `bone`, `channel` (`rx`, `ry`, `rz`, `x`, `y`, `z`), `keys: [[time, value, ease]]`, eases `linear`, `in`, `out`, `inout`, `hold`, `step`, `back`, `spring` | the keys |
| `walk` | yes | `name` (default `Walk`), `back_bend` (degrees, 0 to 15; default 7 for paws, 3 for hooves) | `{clip, speed_at_real_height_m_per_s, stride_m, stride_over_hip, stride_cut, period_s, back_bend_degrees, duty, crouch_share_of_hip, max_reach, notes, plan, real_height_m}`; `notes` names a paw that cannot reach the ground or a stride cut to a shuffle; a looping walk in place for a four-legged rig from `rig_auto`, remade when the name is taken (D55). On two legs (`thigh_`, `shin_`, `foot_`, each `_l` and `_r`): `{clip, speed_at_real_height_m_per_s, stride_m, leg_m, sinks_m, real_height_m, notes}`, no `back_bend` (D70) |
| `trot` | yes | `name` (default `Jog`) | `{clip, speed_at_real_height_m_per_s, hip_height_m, period_s, stride_m, stride_over_hip, stride_cut, froude, back_bend_degrees, duty, rise_share_of_hip, crouch_share_of_hip, short_share_of_hip, max_reach, notes, plan, real_height_m}`; a looping trot in place for a four-legged rig from `rig_auto` (D81, D83), beside the walk, remade when the name is taken. `clip.speed_m_per_s` and the lengths are in the file's metres; `speed_at_real_height_m_per_s` is null when the real height is not known. Both gaits start as the left hind foot lands: a game plays them at the same share of the cycle and fades from one to the other (D81). Refused on two legs |
| `make_move` | yes | `move` (`run`, `jump`, `attack`, `attack_2`, `hurt`, `death`, `idle`, `eat`), `name` (default the move's, as `Run`) | `{clip, speed_at_real_height_m_per_s, change_up_at_real_height_m_per_s, change_down_at_real_height_m_per_s, hip_height_m, seconds, notes, moves, plan, real_height_m}`; one ready-made move (`moves.py`, D84) for a four-legged rig from `rig_auto`, remade when the name is taken. `moves` lists what this animal has: `run` is a gallop, `attack` a lunge with paws and a headbutt with hooves, `attack_2` a kick, which paws have not, `hurt` a flinch (D86); asking for one it has not is refused with that list. In all of them, the walk and the trot the tail is turned out of the way of the hind legs (D88); a kick and a death still touch. Refused on two legs |
| `frames` | no | `clip`, `count`, `view` | `pictures`: one sheet of the posed, textured model |
| `check_motion` | no | `clip` | `{rows: [{check, value, status: ok/warn/fail, text}]}`. For a loop, `loop` fails when its ends do not meet, and `loop_speed` warns when they meet but a bone changes speed suddenly there (D67). For a stiff model, `parts` warns when parts go into each other further than a joint's use (D70). For a skinned model `triangles` warns when even one triangle is squashed under 0.35 of its rest width or stretched over 2 times it, whatever its edges do, and names the bone and the time (D80). For a clip made by `trot` there are three more, all warnings (D83): `in_air` (no foot is down for at least 4% of the cycle, the body rises by at least 3.5% of hip height and is highest in the air), `pairs` (the two feet of a diagonal pair are down without each other for at most 12% of it) and `landing` (each fore foot comes down with its wrist within 15 degrees of straight); and its fore feet may fold to 107 degrees from rest, not 100, before `range_` warns. A clip made by `make_move` is held to what that move is (D84), see below |

Rotations are degrees; times are seconds.

A clip from `walk` or `trot` also says when a game should change gait (D84), in the session, the answer's `clip` and the saved clip's extras: `change_up_m_per_s`, the speed from which the next faster gait
is played, and `change_down_m_per_s`, the speed below which the next slower one is. Both are in the file's metres, as `speed_m_per_s` is. A walk has only the first, a gallop only the second. An animal
with paws goes over to its gallop sooner for its size than one with hooves. The answers also give both for the animal's real height (`change_up_at_real_height_m_per_s` and so on).
A clip from `make_move` says which it is (`move`), and a run when its left hind foot lands (`left_hind_lands_s`): a walk and a trot start there, so a game that goes over from a trot starts the gallop at that time
plus the share of the trot's cycle already played. The exports for the engines write all of these in their `manifest.json`, beside each clip's name and loop, and the `.glb` ones in the clip's extras too, with the
speeds multiplied as the model is: metres a second at the exported height. An FBX holds none of it.

What `check_motion` asks of a clip from `make_move`; a fault in these is a warning:

| move | asked | allowed |
|---|---|---|
| run | `in_air`: no foot down for at least 4% of it; it loops | each foot down for only 12% of it; a leg may snap up at the loop's join as much as any leg does elsewhere |
| jump | `in_air`: off the ground in one go for at least 20% of it; `ends`: ends as it starts; `starts_from` the run | each foot down for only 5% |
| attack, attack_2 | `ends`; `starts_from` the idle | feet lift, but slide no more than others |
| hurt | `ends`; `starts_from` the idle; the feet stay down | |
| death | `lies`: the trunk is on the ground, its middle under 60% of how high it stands; `rests`: body and legs all but still at the end; `starts_from` the idle | does not loop; the body on the ground; the feet leave it (but a slide before the trunk is down is told) |
| idle, eat | what every standing loop is asked | in eat the muzzle at the ground |

`starts_from` is how far the clip's first moment is from the first of the clip it plays out of, and says so when the session has none. The bones may turn further than in other clips (`MOVES` in `check.py`).

`look` also takes `show` (D61): `skin` (default), `inside` (the inside parts alone), `half` (the skin of the model's right
side, the inside parts showing on its left) or `cut` (the limbs drawn off along their cuts, D64), posed by `clip` and `time` as the skin is. Without `colour_by` or `highlight`.

### Inside parts (`inside.py`, D61)

A maker is a function `(model, args) -> (parts, picture, told)` in `MAKERS`; `told` is what else its answer says. Each part is `{name, region, material, V, F, UV, W}`:
`V` (n, 3) metres at rest in the model's axes, `F` (m, 3) wound outward, `UV` (n, 2) on the one shared `picture` ((h, w, 3)
uint8), `W` (n, bones) over the session's bones in their order, at most four a corner, summing to 1. `region` groups what a
game drops together. `material` is a word; `MATERIALS` gives how each (flesh, tendon, bone, horn, metal, wood) takes light. `put` checks all
of it and refuses by the part's name. A new maker also goes in the `inside_make` row of the core's table (`maker`'s values).

**`anatomy`** (`inside_anatomy.py`), the only maker: the muscle, tendon and bone of a four-legged animal from `rig_auto`, with
the bones and skin weights done and at most 4,000 triangles of skin. Its regions are `front_l_upper`, `front_l_lower` and so on
for each leg, `body`, `neck`, `head`, `tail`. It is fitted to the session's clips and the skeleton's own walk and trot (`fitted_to`),
at most 120 `moments` of them in all, most at even steps and one in eight where the joints are turned furthest from those (D87), fewer on a skin of over 2,000 triangles; with more clips than moments some clips are not looked at, and
`fitted_to` leaves them out. A part that does not fit is tried five more ways, thinner and laid round the bones. `LOOKS` caps the whole work: a clip that
nothing can follow ends in a longer `left_out`, not in a run past the core's wait. Make the clips first: a new clip does not make the parts
out of date, but they were not fitted to it. `left_out` has every part with no room under this skin; `slimmed` those that
went in thinner; `shows` those that stay though they come out of the skin a little in some moment (at most 0.004 of the body's length, `BEARABLE`:
better than a hole all the time); `eyes` whether the skull was slid along the head to eyes painted on both sides; `bones_that_give` the leg bones whose bone parts bend with the skin, and how far, as a share of the body's length.

The parts are rows in `inside_table.py`, one table a body plan (`digitigrade`, `unguligrade`), written as places along and round
lines of the body and shares of the way to the skin, never lengths. A row has a shape (`strap`, `shell` or `rod`), a material and a
tile of the picture (`LOOKS` in `inside_look.py`). A table of metal or wood goes through the same code (`tests/test_anatomy.py`), so
a robot on four legs is a new table. A body of another shape needs new lines in `Body` too.

**Cuts** (`wounds.py`, D64) are worked out from the skin, the skeleton and the parts at each save that keeps the parts, and for `show: cut`; the
session stores nothing of them. `make(model)` gives `{meshes, picture, places, left_out}`; each mesh has a `kind` (`skin_piece`, `cap`, `inside`) and
the `piece` it belongs to (`body`, `front_l_middle`, `front_l_end`, `neck_end` ...). In `asset.json`, `inside.meshes` lists them all and
`inside.cuts` is `{places: [{name, limb, bone, along, bends, shows, at, normal, loose, caps: {body, limb}}], left_out, how}`: `loose` names the
pieces that come off, `shows` the share of each material on the face, `bends` how far the cap goes out of flat in the clips. A model with no
legs from `rig_auto` has none, and its `with_inside.glb` is as D61 made it.

`pack.py --glb <model folder> <out.glb> ... [--show skin,half,...]` writes what `present` shows, one word a model.

### Slice 3: shape edits that keep the paint (`shape.py`, D41 to D43)

Every one changes the model and answers its own result plus the summary; its `changed` line ends with the triangle count
now and when opened. None writes a texel: the maps stay byte for byte. New faces take texture points as D42 says; on a
skinned model new corners take weights as D42 says, and every spot's corners end with one set of weights.

| cmd | args (besides `session`) | result |
|---|---|---|
| `transform` | `select`, `move`, `rotate` (degrees, x then y then z), `scale` (number or [x, y, z]), `pivot` (default the selection's bounds middle), `falloff {radius (metres along the surface), curve: smooth, sharp, linear}` | `{spots_moved, spots_whole, spots_partly, corners_moved, pivot, largest_stretch, most_squash, turned_over}`; a fold is refused naming the smallest falloff radius it measured to fold nothing (in `valid`, as JSON), D46 |
| `smooth` | `select`, `amount` (above 0 to 1, default 1) | `{spots_moved, largest_move, faces_turned_past_90, largest_stretch, most_squash}`; the selection's border and open edges stay (D54) |
| `thicken` | `select`, `depth`, `side` (out, in, both: open sheets only), `direction`, `paint` | `{walls, back, sheet, rim, back_selection, open_edges, triangles_added}`; selections `<select>_rim`, `<select>_back` |
| `extrude` | `select`, `distance` or `along`, `paint` | `{walls, sides, open_edges, triangles_added}`; selection `<select>_sides` |
| `inset` | `select`, `by`, `depth` | `{walls, ring, triangles_added}`; selection `<select>_ring` |
| `delete` | `select` | `{triangles_removed, open_edges, holes, selections_gone}` |
| `add` | `shape` (box, cyl, cone, sphere, tube), `at`, `size`, `rot`, `paint` (surface, darkest, [r, g, b]), `name`, `segments`, `inner`, `join` | `{name, triangles_added, bounds, paint, pieces, weights, pictures}`; with `join` also `{joined, split, triangles_removed, pieces_before, open_edges, across_seams}` |
| `subdivide` | `select`, `cuts` (1 to 8) | `{triangles_added, split, neighbours_split, open_edges}` |
| `weld` | `tol`, `select` | `{spots_merged, triangles_dropped, widest_gap_closed, open_edges, open_edges_before}` |
| `symmetrize` | `axis`, `from` (+ or -), `at` | `{kept_side, triangles_removed, triangles_mirrored, corners_on_plane, open_edges, bones_mirrored}` |
| `fill` | one of `hole`, `near`, `all`; `paint`, `name` | `{holes_filled, triangles_added, open_edges, selection}` |
| `reduce` | `to`, `select` | `{triangles_before, triangles, reached, stopped, outline_change_m {largest, mean}}` |

Paint words for new side faces and fills: `neighbours` (default), `darkest`, `[r, g, b]`; for `add`: `surface`
(default), `darkest`, `[r, g, b]`. A colour with no texel within 90 (sum of R, G, B differences) is refused, as `cut`
refuses it.

**`add` with `join`** (D45) is the one shape command that calls the sculta fork (`stages/edit/join.py`). The worker
writes a GLB of positions and triangles only for the pieces of the model the part reaches (a piece wholly elsewhere
stays exactly as it is), and one for the part, and runs `sculta eval --strict` with `model = load(...) | add(part)`.
It reads back the union's positions and nothing else: the material and all four maps stay the session's own, and
the skin never passes through sculta. A union triangle whose corners are an old triangle's is that triangle, kept
whole (normals, texture points, tangents, weights, selections). One lying on the old surface is a piece of the old
triangle under its middle: each corner takes the texture point and weights where it lies (on the middle's triangle
when it is there, else on the flat old triangle it is on); where those disagree about the paint (a texture seam
between two flat old triangles sculta made one triangle across), the corner takes the middle triangle's paint
carried on past its edge, and `across_seams` counts such triangles. Every other triangle is the part's outside: one
texel, as `add` picks it, the weights of the nearest point of the old surface, and the part's selection. The binary
is `SCULTA` (the Settings field) else `target/release/sculta`; none is a refusal naming `bin/build-sculta`. sculta's
own refusals come back in its words: a model edge shared by more than two triangles (the hinge a `cut` leaves, D37)
or pieces that overlap (a cut part lying in place) cannot be joined, so join parts before a cut.

### Slice 4: new colours (`paint.py`, `lasso.py`, D49 to D51)

`paint` and `recolour` change the model and write the maps they change to `model/tex/` (section 3). Neither changes
anything outside the selection: a selected triangle sharing a texel with an unselected one first gets its own copy of
every texel it reads, in all four maps, in free texture space with one texel of padding (turned a quarter turn only when
it fits no other way, the normal map's vectors turned with it); its texture points move and its shared corners get
copies. Colours snap to the bake's `color_bits`. A texture with no room refuses the whole command, changing nothing.
With `clip` (D51: `box`, `sphere`, `plane` and their `and`, `or`, `not`) only the texels whose own point on the surface
lies inside are coloured, and only the selected triangles holding one are touched or moved; padding follows its nearest
footprint texel. `recolour` makes its colour (a, b) step again until the part's mean lands on the goal when texels out of
gamut lose chroma; `clipped` is the share of texels that were out of gamut or past black or white.

| cmd | changes | args (besides `session`) | result |
|---|---|---|---|
| `paint` | yes | `select`, `colour`, `clip` (optional, D51) | `{triangles, texels_painted, colour (snapped), colour_asked, moved: {triangles, texels, turned}, in_place: {triangles}, free_before, free_after, grid_bits, clip: {triangles_touched} (with clip), pictures}` (pictures: the selection's three zoomed tiles before, top row, and after) |
| `recolour` | yes | `select`, `colour`, `strength` (0 to 1, default 1; 0 refused: nothing to do), `clip` (optional, D51) | `{triangles, texels, mean_before, mean_after, colour, strength, detail_kept: {lightness_corr, lightness_spread_ratio}, clipped, moved, in_place, grid_bits, pictures}` |
| `metal` | yes | `select`, `on` (default true), `roughness` (0 to 1; 0.4 when metal and left out), `colour` (moves only the metal texels, as `recolour`), `clip`, `bare` {`colour`, `within`} (only texels painted near a colour) (D65) | `{triangles, texels, metal, roughness, metal_parts, metal_share, moved, in_place, pictures}` |
| `weather` (`weather.py`, D66) | yes | `select`, `kind` (`rust`, `chips`, `grime`, `dust`), `amount` (above 0, at most 1), `seed` (default 0), `on` (optional: `{metal: true}`, only texels that are metal (D65), or `{colour, within}`, only texels whose paint, averaged with those round them, is within the sum of differences, default 90), `clip` (optional, D51) | `{kind, amount, seed, triangles, texels_worn, worn, could, roughness (null when the map could not be written), moved, in_place, free_after, clip, pictures}`. Writes base colour and roughness, and takes metal (D65) away under rust, grime and dust; the border triangles get their own texels as in `paint` |
| `pick` | no | `view` (a named view or `{from, at}`), `at` ([x, y] pixels), `size` (default 512) | `{triangle, view, at, point, normal, colour, piece, selections, depth_m}`, or `{triangle: null, view, at}` over the background |

## 8. When things go wrong

| What | The core |
|---|---|
| The worker exits or its stdout closes mid-request | refuses the call ("the edit worker stopped: <last stderr line>; the session is as it was after the last change"), puts the newest snapshot back, starts a new worker with `load` at the next call |
| No answer within the command's time (`look`, `frames`, `select`, `pick` 120 s; `open`, `save`, `load`, `subdivide`, `paint`, `recolour`, `metal`, `weather` 180 s; `reduce` 600 s; `inside_make` 900 s; `skin_auto` 1,200 s; others 60 s) | kills the worker, then as above |
| A line that is not JSON, or an answer with another `id` | as above, "the edit worker answered something that is not the protocol" |
| A refusal | answers 400 `{error, valid}` to the caller and puts the snapshot back (section 2) |
