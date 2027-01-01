# Pipeline app

Pipeline's desktop app: the screens of docs/design-ui.md, "Screens" (the top bar, the Asset screen or light table, the Set
screen) in the "Dither" look, inside a Tauri 2 shell (docs/decisions.md D15), plus the UI kit's lab pages.
macOS first; nothing here needs the Windows PC.

## Layout

| Path | What it holds |
|---|---|
| `src/screens/` | The app screens: `App.tsx` (the top bar on every screen, the running make, `pipeline show` requests, Needs you, the routes), `AssetScreen.tsx` (the light table), `SetScreen.tsx` (Pieces, Lineup and Sheets), `logic.ts` (routes, the step line's words, which two versions show, Needs you, check lines; covered by `screens.test.ts`). Built only from the kit parts. |
| `src/api/` | The versions contract with the core (D16 to D20): `contract.ts` (types mirrored from `core/src/versions.rs`, `sets.rs`, `show.rs`, `make.rs`), `client.ts` (the commands and the three events over Tauri or the dev bridge), `samples.ts` (made-up data for lab pages only); `backend.ts` and `types.ts`, the asset-state commands the lab's 3D pages use. |
| `src/kit/` | The parts. Each folder has the component, its CSS and a plain `.ts` file with the logic the tests cover. `tokens.css` holds the Dither tokens. |
| `src/lab/` | The lab: one page per part, at `#/<part>`. |
| `core/` | Rust crate `pipeline-app-core`: every command the app serves, with no Tauri types (settings, flow mapping and make-asset arguments, asset state, files, the runner, versions, the note agent, the make gate, sets, `pipeline show`, the model registry, licence accepts, model installs and the model gate of docs/generator.md, this Mac's hardware against what the steps need, D32). `src/bin/bridge.rs` is the dev bridge. |
| `src-tauri/` | The Tauri 2 shell: one `#[tauri::command]` per core command, the `run-event`, `version-event`, `show`, `present`, `model-event` and `line-event` events, the folder picker, `open_files` (a version's game files in Finder; the dev bridge only says where they are). |
| `scripts/` | `shot.ts` (one headless shot once the page is ready), `shots.sh` (every lab page), `a11y.ts` (keyboard pass), `prove-screens.ts` (the screens end to end on a copy of an asset), `prove-start.ts` (the first Make from new settings: it starts its own bridge and stand-in make-asset), `prove-set.ts` (the game files line and the set screen, also with thirty pieces), `prove-walk.ts` (the whole app once as a new person), `stand-in.ts` (the pretend Mac and make-asset of `prove-walk.ts` and `prove-making.ts`), `prove-making.ts` (the same way: the long wait, failures and Try again, makes in line, the app killed and opened again), `prove-heights.ts` (real heights: the asset screen, the game files by the real exporter, the Lineup; it starts its own bridge on a copy of a set), `prove-agreements.ts` (the agreements screen end to end on scratch settings and a scratch checkout copy), `prove-hardware.ts` (the agreements screen's line about this Mac at 1200x760 too, the hardware banner, Settings' This Mac and the lines over Download on this Mac and on made-up Macs, D32; it starts its own bridges)., `prove-edit.ts` (an AI's edit on the light table, D38: the session row by edit-event and after a reload, Stop, the saved version's mark and the rigged game files line; against a bridge and Vite already running on scratch settings), `prove-inside.ts` (Skin / Half / Inside on the light table and in a presentation, D77; it starts its own bridge on a copy of an asset), `prove-present.ts` (a presentation, D58: open sessions, versions and files, at chosen moments of the clip; it starts its own bridge). |

## Screens and routes

- `#/asset?asset=<folder>&before=N&now=M`: the light table. Without `now` the newest version is the now; without
  `before`, the one before it. Clicking a version row sets the before.
- `#/set?set=<folder>`: the set (every piece as a picture, the lineup, the drawings, the style line)
  and the Sheets tab.
- `#/present?id=<id>`: what an agent presents (D58). Back leads to where the person was.
- An empty hash opens the last asset, or its set when the asset is gone (`last_place`); there is no home screen between
  (D16). With nothing to open it shows the start screen: the Make field in the middle of the window (D30). Any other
  hash is the kit lab in development (`bun run dev`); a built app leaves the lab out and opens the last asset.

The Make field (on the start screen and in the top bar, one state in `App.tsx`) sends words or a file path to
`start_make_from_file`. `src/api/files.ts` gives the path: in the window the Mac's own picker (the dialog plugin) and
Tauri's drag-and-drop event. With `dragDropEnabled` on (the default), Tauri 2 takes every file drop before the page, so the
page's own drop events never fire in the window, wherever the file lands; the app listens to Tauri's event and treats
the whole window as the target. In a browser a File has no path: its bytes go to the dev bridge (`POST /api/upload`),
which writes them under `picked/` beside the scratch settings and answers a path; a folder's path is typed into a prompt.
What only the real window can prove: the Mac's picker opening, and a drop from Finder reaching the field. Unsent notes
are kept per asset in memory (`src/screens/notes.ts`). A make, Stop, Accept, its Undo, Go back, the note and its pins go to
`make_version`, `stop_make`, `accept_version`, `unaccept_version`, `go_back_to_version`. The screens listen to `version-event` and run events and read the core again; nothing is
cached across a change, because the first make moves an old `out/` to `takes/1/`. While the decision bar is being
typed in (focus in it and words in the note) the app calls `set_typing(true)`, so `pipeline show` requests wait on
the line under the top bar; one that does not wait opens at once and is dismissed.

## Stage runs (core only)

The M13 Workbench screen that used these is gone (D16); the core still has `run` / `plan_run` / `cancel_run` for a
stage's range of `bin/make-asset`'s fifteen steps, and they are refused while a make runs, or when a step in the range
needs a model that is not accepted and installed (the model gate below):

| Stage | make-asset run(s) |
|---|---|
| Concept | `--start-at concept --stop-after concept` (only does something when the asset has a `generator`) |
| Generate | `--start-at generate --stop-after source` (generate only with a `generator`; source checks every source) |
| Reduce | `--start-at reduce --stop-after unwrap` (with `--set faces=N` when the budget slider moved) |
| Bake | `--start-at unspill --stop-after parts`, then `--start-at bake --stop-after bake` (reduce and unwrap are not re-run). With delight on this loads the Marigold model. |
| Judge | `--start-at inspect --stop-after inspect` (inspect prints its checks; the judge pictures from `stages/judge/hens.py` are shown if `render/` has them, not made) |
| Export | `--start-at master --stop-after verify` |

make-asset runs as a child process group: every output line streams out as a run event, the `+ command` lines it prints
give the progress, and Stop sends SIGTERM to the whole group (then SIGKILL), so sculta and Python children stop too.
One run at a time. When a run ends the asset folder is read again.

## Versions (docs/decisions.md D16 to D20)

Every make writes a new version inside the asset's own folder; nothing overwrites an earlier one. The app says
"Version N"; on disk it is `takes/<n>/`:

```
<set>/set.json                 {"name", "brief"}: the set's style brief, plain text (D18)
<set>/<asset>/settings.json    the asset's own settings (what a first make starts from)
<set>/<asset>/height.json      the asset's real height, shared by all its versions (D31): {metres, by, said_by, words, at, kind}
<set>/<asset>/takes/<n>/       Version n
    version.json               see below
    settings.json              the settings copy this version ran with (the agent's changes are only here)
    run.log                    every line make-asset printed
    agent-prompt.txt, agent-answer.txt   what the note agent was told and said (versions made from a note)
    <stem>.glb, maps/, export/<stem>/ ...   what `bin/make-asset --out takes/<n>` writes (the old out/ tree)
```

A make runs `bin/make-asset <asset> --out takes/<n> --settings takes/<n>/settings.json` (every step). A new version's
settings start from the newest version that has a settings copy (or the version given as `from`), else the asset's
settings.json.

**An asset made before versions** (a single `out/`) is read in place as Version 1 (`dir` "out", `legacy` true). The
first new make (or Accept on it) moves `out/` to `takes/1/` with a version.json and a copy of the asset's settings.json,
so from then on every version lives in `takes/`. The old stage runs (`run`, `plan_run`, the Workbench of M13) still
write into `out/`; they are refused while a make runs.

`version.json`: `{ n, made, state, why: {kind: first|note|redo, text, by}, note, pins: [{light_deg, turn_deg, label}],
settings_change: [{path, from, to, reason}], accepted, checks: {ok, warn, fail} | null, engine_files_at }` plus
`message` (one plain line: why it waits, failed or stopped), `agent` (the name of the agent that read the note),
`from` (the version whose settings it started from), `started`, and `went_back_to` (only on a version made by going
back: the version it is a copy of). Times are ISO 8601 in UTC. `state` is
`waiting_for_agent`, `running`, `done`, `failed` or `stopped`. `checks` counts the `ok` / `warn` / `FAIL` lines of
make-asset's checkers (inspect.py on the three GLBs, check_master.py, verify.py) in the whole run.

**Going back adds a version** (D25). `go_back_to_version` copies `takes/<n>/` whole (clones on APFS, so the work files
take no extra space) into the next number, and never changes or removes a version. The copy's version.json has its own
`made` time, `from` and `went_back_to` = n, `accepted` false, the original's checks and engine files time, and no note,
pins or settings changes; `agent-prompt.txt` and `agent-answer.txt` stay with the original. Its reports in `maps/` name
the copy's own files; `concept/`, `generate/`, `work/` and run.log are copied to the byte, so a later make reuses them.
The copy is made in `takes/.copy-*` and renamed into place once whole; a failed one is removed.

**One make at a time**, anywhere in the app, and the others wait in line (D30; `core/src/line.rs`, `submit` and `pump` in
`service.rs`). `make_version`, `start_make_from_file` and `try_again` start at once when nothing runs and nothing waits;
else they answer with a place in the line (`waits`, an id). What could not start anyway (no such version, a model not
ready) is refused at the press. The rules:

- A waiting make is only a request. No asset folder, no version folder and no number exist until it starts, so removing it
  undoes nothing. A dropped file is copied to `line/<id>/` beside the settings, so it may be moved meanwhile.
- When a make ends, done, failed, stopped or waiting for an agent, the next one starts. Stop ends only the one running.
- One that cannot start when its turn comes is `held` with its `problem`; the one after it goes.
- The same asset may wait more than once: each starts from the version it was asked on (`from`) and gets the next number when
  it starts. The very same request for a version twice is one, whether the first waits or is being made ("the newest" without
  a number is not: it means the one being made).
- The line is kept in `line.json`. After a restart everything in it is `held`: nothing starts until `start_waiting`. A new
  make pressed then starts at once and does not set the others going.

**Four drawings to pick from** (D74; `core/src/draws.rs`). `start_make_from_file` with `pick` runs make-asset with `--draw
K:SEED,...`: `stages/concept/run.py --sheets` loads the model once and writes each drawing whole into
`takes/<n>/drawings/<k>/concept/`. The version is then `waiting_for_pick` and the gate is open. `pick_drawing` puts the build in
line; when it starts, the drawing is copied to `takes/<n>/concept/`, its seed goes into the version's settings, and
make-asset runs with `--as-drawn`, which never draws. After a build that was stopped, failed or was cut off, `pick_drawing` and
`draw_more` work again: the next run first moves what that build made into `takes/<n>/drawings/<k>/`, and a later build of drawing k
reuses it from there (`--reuse-from`), with a new `shape_seed` when its 3D shape had come out unusable. How far each drawing is, is read from its folder and never kept twice, so
after a crash what was finished can be picked.

**Nothing runs two at once, also across a restart.** make-asset runs in its own process group, so it would outlive the
app. On quit the app stops the group and waits for it; the version reads "The app closed while this version was being made".
An app that was killed cannot: the run holds a lock (`make.lock`) for as long as any of it lives, so no other can start,
and `make.json` names it; the next start of the app stops what is left of exactly that run first. A run is over only when
every process of its group is gone (killed after 3 seconds), so a slow one never meets the next make. While another copy of
the app makes something on the same settings, a make here waits in line and starts by itself.

**A version.json that cannot be written** (a full disk) is kept in memory (`Maker::update`), read in place of the file and
written again at the next look at any version, and when the app quits. Until then Accept and Go back refuse that version. If
the app is gone before there is room, the file still says `running` and reads as closed by the app.

**One bar** (`core/src/progress.rs`): `making().done` is how far the whole make is, 0 to 1, and never goes down. Each step
weighs about the minutes it took in the fifteen makes kept from 2026-12-13 to 2026-12-16 (drawing 5, building 30, taking
the light out 12, everything else 2 together). Steps the settings turn off, and steps make-asset says it reused, leave it.

**When a version did not finish**, `core/src/trouble.rs` says why in one sentence and what Try again does, from what the
folder holds (`message`, run.log), so older versions read the same way. The same seed and settings draw and build the same
thing, and a finished drawing and mesh are reused, so:

| What happened | Try again |
|---|---|
| a flat card, a sheet through the middle, an unusable drawing, a cut, unwrap, bake or check that failed, on a mesh this version built | a new version with a new seed: a new drawing and shape |
| a missing end, a part missing or a big hole, on a mesh this version built or one reused from a version that finished before these were looked for | a new version with the same `seed` and a new `shape_seed`: the same drawing, a new 3D shape. Its why says "Made again: same drawing, new 3D shape". From the person's own picture (`concept` 0) a new seed, which is only a new 3D shape there |
| anything else in the first row, on a mesh reused from a version that finished, or on a dropped model | none: it would fail the same way; the hint says to change something |
| no disk space, a missing tool or file, a process ended from outside, models not ready, anything unknown | a new version with the same settings |
| the note's reader timed out or gave an unusable answer, or Stop came before it answered | a new version, the note read again |
| nobody here reads notes | the same version: its note is read into it |
| stopped, or the app closed | a new version with the same settings; it reuses the drawing if that was finished |

**A note becomes the next version through an agent** (D20). `make_version` with a note writes the version as
`waiting_for_agent`, then runs the note agent: a shell command from the settings (`note_agent`), with the prompt on
stdin (the note, the pins, the last version's own settings.json and its merged settings, and stages/flow.json with its
notes) and the answer on stdout. The answer must hold one JSON object `{"settings_change": [{"path", "to", "reason"}],
"message"}` (a bare list works too; the JSON may sit in prose or a fence). Each change is checked: the setting exists
in flow.json, is not `stem` or a `_note`, keeps its kind of value (`"source"` and null may become anything), has a
reason, and comes once; `from` is filled in from the settings. One bad entry refuses the answer. Good changes go
into this version's settings copy only, the state turns to `running` and the flow starts.

| Agent outcome | Version |
|---|---|
| good changes | `running`, then `done` / `failed` / `stopped` from the run |
| no changes (the agent explains in `message`) | `failed`, with the agent's message; with another texture size picked, the version is made at that size |
| no JSON, or a change refused | `failed`, "<agent>'s answer could not be used: ..." |
| no answer within `note_agent_timeout_s` (default 300) | `failed`, "<agent> did not answer within N s" |
| command not found (exit 127) | `waiting_for_agent`, "Waiting for an agent to read your note: <agent> was not found" |
| no agent set up (`note_agent` "off", or unset and no `claude` found) | `waiting_for_agent`, "...: no agent is set up" |
| Stop | `stopped` |

A version waiting for an agent does not hold the make gate. Unset, `note_agent` is the local Claude Code CLI found on
PATH or in `~/.local/bin`, `~/.claude/local`, `~/.bun/bin`, `/opt/homebrew/bin`, `/usr/local/bin`, run as
`claude -p --output-format text --no-session-persistence --tools ''` (no tools: everything is in the prompt) in the
version's folder. The tests use stub agent scripts and never call it.

**Real heights** (D31; `core/src/height.rs`). A generated model is about a metre long whatever it is of, so each asset has a
real height: metres from its lowest point to its highest. It is in `height.json`, apart from the settings and the versions, so
going back, a note's agent and an older app never touch it.

- *The guess.* `list_set` (for every piece with no height) and a new asset's first make ask the note agent in the background,
  one question for all that wait, at most two minutes. Each answer must be a plain number from 0.01 to 150, or null for "cannot
  tell", which is written down too. With no agent, or no usable answer, a short built-in list is used when the words are
  exactly a thing in it; else the height stays unknown and is asked again after the next start or with another agent. A guess is
  written only where there is no file, so it never replaces the person's value. The same question asks what kind of thing each
  is (animal, character, vehicle, building, plant or prop; D34), kept as `kind` beside the guess; make-asset reads it when the
  asset's setting `kind` is null, and a height the person sets keeps it.
- *The game files.* make-asset reads `height.json` at its export steps. A height set or guessed later is written by
  `stages/export/rewrite.py` (no model runs): into a copy of the export folder, measured, then swapped in one step, under a lock
  on the version's folder. The version being made waits for its make; the others do not, because a make writes only in its own
  folder. `list_versions` says in `files` how tall each version's files stand, read from their manifests; files with no height
  in theirs stand as tall as the master.
- *Which versions.* `set_height` writes the accepted version's files and the newest finished one's. Accept and Go back write
  theirs. A guess for an asset begun since the app started does the same; for an older one it writes `height.json` and nothing
  else. Any other version keeps its size and says so until `write_files` is asked.

`list_set` over the bridge asks the settings' `note_agent` too, and an unset one is the real Claude Code: give scratch settings
`"note_agent": "off"` or a stub, and never point them at somebody's own sets.

**`pipeline show`** (D19): `pipeline show <asset folder> [--before N] [--now M] [--by NAME]` (the app binary's
`show` subcommand). `--now` defaults to the newest version, `--before` to the one before it, `--by` to "An agent".
The Tauri single-instance plugin hands a second launch's arguments to the running app (a Unix socket in /tmp named
from the bundle identifier, so a build with the same identifier reaches the same app) and the second launch exits; with
no app running, the launch becomes the app and reads its own arguments. The request comes forward (window shown and
focused, `show` event with `held: false`) unless the UI has said the note field is being typed in (`set_typing`):
then it waits (`held: true`) for the line under the top bar, "<by> wants to show you <name>, Version <before> against <now> ·
Show me". Requests stay in `pending_show()` until `dismiss_show(id)`, so a window that opens after the request still
finds it; a newer request for the same asset replaces the older one. Build agents never run `pipeline show` against
Stephen's own app: test it through the dev bridge (`POST /api/show`) and the unit tests.

**`present`** (D58): an agent puts models in front of the person with `POST /api/present`; its help (`GET /api/present`) has the
arguments. The copies are in `presented/<id>/` beside the settings (`present.json` and one .glb per model), the newest 20. A
session's model is written by `stages/edit/pack.py --glb`. Like `show`, build agents never send it to Stephen's own app.

**Presentations that explain themselves** (D79, `core/src/explain.rs`, `explain_run.rs`): `present` also takes `say`, `ask` and `marks` per item and an
opening `heat`. The core runs `stages/edit/explain.py` in the background, one presentation at a time and niced; it writes
`<item>-measure.json` and the heat files beside the models, and the core stops it when the app closes. An app that stopped in the middle goes on
with it when the presentation is read again. A measuring that failed is not tried again until the app starts again or its checkout or Python is set to
something else. `present.json` also keeps the marks, what was said, and the log of what the person did.

- An agent's loop: `present`, `measure_presentation`, `change_presentation` (what the numbers say), `mark_presentation`, `look_presentation`, `wait_presentation`, `say_presentation`, then
  `present` with `replace` for the next round. The recipe is in `GET /api/recipes`; each one's help says the rest.
- The person's side is `person_mark`, `person_say`, `person_change` and `person_answer`: the window's `invoke`, and the dev bridge for the
  browser. The app window's listener refuses them, and no agent may sign as "You".
- `replace` keeps the earlier round, read only; the screen sends what was begun there to the newest (`src/screens/rounds.ts`). The person's marks that are not done go along to an item of the same name; one whose item is gone becomes a line of
  talk.
- A mark's `heat` is the map it is about. Its numbers may be past the scale's end: those are in `<item>-<side>.<clip>.heat.npz` beside the heat file, read by explain.py only, never served.
- Limits (marks, spots, lengths, the log) are in `explain.json`.

### Commands (Tauri `invoke` and the dev bridge `POST /api/<name>`, same names and argument names)

| Command | Arguments | Returns |
|---|---|---|
| `list_versions` | `asset` | `Version[]`, oldest first: version.json + `dir` (`takes/<n>` or `out`) + `legacy` + `model` (`{rel, bytes, modified, outline}`: the model it shows, the finished one or else the reduced cut, and its outermost points to frame it by; null when it has none) + `inside` (`{rel, bytes, modified, front}`: the file with its inside parts and the way the model faces, D77; null when it was saved without) + `drawing` (its sheet) and `source` (a dropped model), relative to the asset folder, + `trouble` (`{say, hint, again, get_claude, details}`, null when nothing is wrong) + `files` (`{height, state, problem, details}`: how tall its game files stand in metres, and `right`, `old`, `writing` or `failed` against the asset's height; null when it has none or is not finished) + `sheets` (the drawings to pick from, D74: number, seed, how each stands, its picture, what its checks found, and `tried` when a build of it did not finish; empty on any other version). A version left `running` by an app that closed mid-make reads as `stopped`. |
| `read_version` | `asset`, `n` | the same + `outputs`: an AssetState read from the version's folder with its own settings (model, reports, maps, steps, export) |
| `make_version` | `asset`, `note` (string or null), `pins` (array, may be omitted), `from` (number or null, optional), `by` (who asks; default "you", written to `why.by`), `changes` (`[{path, to, reason}]`, optional: an agent's own settings changes; the note agent is skipped and each `from` is the merged value the base version ran with), `size` (optional: the texture size the person picked, one of `texture-size.json`'s; recorded in `settings_change`, and it wins over `changes` and the note agent, D28), `instead` (optional, true: in place of this asset's version being made now, which is stopped; it goes to the front of the line) | `{n, asset, waits}`: the new version's number at once, or its id in the line; then events. Refused before any folder when the settings need a model that is not ready ("Accept the model licences in Settings first: DINOv3, BiRefNet") or the size is not in the list |
| `stop_make` | none | null; error "No make is running". The next in line starts |
| `making` | none | null, or `{asset, name, n, phase: agent|run, run, step, started, steps, note, done, long, detail, stopping}`: the steps its settings run, whether a note is read first, how far the whole make is (0 to 1), whether it draws or builds in 3D, `draws` when it only draws pictures to pick from (D74), and the running step's last `detail` event (null when it has said nothing), and whether it was told to stop and has not ended yet |
| `try_again` | `asset`, `n` | as `make_version`: a version that did not finish made again the way its `trouble.again` says; refused when that is null |
| `waiting_makes` | none | the line, in order: `[{id, asset, name, note, from, again, reads, draws, pick, size, by, since, held, problem}]`; `asset` is null for a new one |
| `remove_waiting` | `id` | null |
| `start_waiting` | `id` (or null: all that are held) | null |
| `accept_version` | `asset`, `n` | the version (only a `done` one can be accepted; `unaccept_version` undoes it) |
| `unaccept_version` | `asset`, `n` | the version, no longer accepted; `list_set` falls back to the version accepted before it, or none. Refused when it is not accepted |
| `go_back_to_version` | `asset`, `n` | the new version, a copy of Version n (only a `done` one; refused while this asset is being made or a stage run is going) |
| `set_brief` | `set` (folder), `text` | `{name, brief}` |
| `list_set` | `set` (folder) | the pieces: `[{asset, name, stem, accepted, accepted_model, latest, state, making, making_step, waiting, to_judge, to_pick, failed, height, picture}]`; `to_pick` is `{n, drawings}` for the newest version whose drawings wait for a pick, also under a newer version (D74): how many of them can be built; `height` is `read_height`'s answer (pieces with none are guessed in the background, each with a `height-event`); `picture` is the version its card shows and that model (`{n, rel, bytes, modified, outline}`), or null; `state` is the newest version's, `accepted_model` is relative to the piece's folder; `waiting` lists every version waiting for an agent, `to_judge` the newest finished version newer than the accepted one and than any version made by going back, which Stephen chose himself (Needs you lists both, not only the newest version); `failed` is `{n, say, closed}` for a newest version that failed or that the app closed on |
| `read_height` | `asset` | `{metres, by, said_by, asking}`: the asset's real height (null: not known), `you`, `guess` or null, who guessed, and whether a guess is on its way |
| `set_height` | `asset`, `metres` (a number, 0.01 to 1000) | as `read_height`: the person's own value, saved at once, whatever runs. The used versions' game files follow in the background (watch `files` in `list_versions`) |
| `write_files` | `asset`, `n` (a finished version) | `{height, state, problem, details, note}` once that version's game files stand at the asset's height (a version with none yet gets them now, at the height or else the model's own size); a few seconds, or at once when they do. An error says why, and the old files are still there. `note`: files it can have and has not yet (a rigged version from before D67 has none for s&box); this call writes them |
| `read_set` | `set` (folder) | `{name, path, brief}` |
| `create_set` | `name` (optional; default "My set") | `{name, path, brief}`: a new, empty set in the sets folder (below). Never writes into a folder that is there: the next free name is taken ("My set 2") |
| `list_sets` | none | `[{name, path}]`: the sets this app knows that are still there, the one opened last first |
| `open_set` | `path` (a set's folder, or an asset's folder in one) | `{name, path, brief, asset}`; `asset` is the piece picked, else null. Writes nothing in it; a folder with no assets is refused in words |
| `last_place` | none | `{asset, set}`: the last asset if its folder is still there, else the last set; both null when nothing is open |
| `start_make_from_file` | `path` (a file path, or the words typed), `set` (optional; default the open asset's set, and with nothing open a new first set, made only once the make can start), `size` (optional; the new asset's texture size, default 512, refused when not in `texture-size.json`), `pick` (optional, true: draw four and wait for `pick_drawing`, D74; refused for a model file) | `{ok, message, asset, n, waits, needs}` (while a make runs: `waits`, and `asset` and `n` null): a `.glb` becomes `<set>/<name>/` (copied in as source.glb, shape = paint = it, no photo, unspill off) and its Version 1 starts (`needs` may be `["marigold-iid"]`: delight stays off, never blocking); a `.png`/`.jpg`/`.jpeg`/`.webp` or words: when every needed model is accepted and installed and trellis.cpp (and the Concept Python) are set up, a new asset with `generator: "trellis2"`, the picture copied in as `reference.<ext>`, a random `seed`, `metallic` 0, `ground` true, `unspill` 0, and its Version 1 starts; otherwise `{ok: false, message, needs}` and nothing is created; another picture type: "Save it as PNG or JPEG first"; a path on this Mac with no file there: "No such file: ...", a folder: "That is a folder: ...", and neither is ever read as words. A full disk or a folder Pipeline may not write in is an error in plain words (`trouble::in_words`) |
| `pick_drawing` | `asset`, `n`, `k` (the drawing's number) | as `make_version`: Version n is built from drawing k with nothing drawn again, when its turn comes; drawings still being made are stopped, and until the build starts another pick replaces this one. After a build that was stopped or failed, the same one again or another. Refused for a drawing that is not finished or has no usable front view, while the version is being built, and once it is finished |
| `draw_more` | `asset`, `n` | as `make_version`: four more drawings for Version n, beside the ones it has. Refused while it is made, and while a pick of it waits in line |
| `stop_picking` | `asset`, `n` | null: Version n waits for no pick any more (`stopped`); its drawings stay, and one can still be picked |
| `list_models` | none | `ModelView[]`: `{id, name, for, steps, licence: {name, url, text, sha256}, size_bytes, accepted, accept_valid, state, done_bytes, message, found_at}`; `state` is `missing`, `checking`, `downloading`, `ready`, `failed` or `cancelled` |
| `read_licence` | `id` | `{id, name, url, text, sha256}`; refused when the bundled text does not hash to the registry's value |
| `licences_due` | none | `{models: [{id, name, for, licence: {name, url, sha256}}], again}`: the licences not validly accepted; while there is one the app shows only the agreements screen (D29). `again`: something was accepted before |
| `accept_licences` | `licences` (`[{id, sha256}]`, exactly what the screen listed) | `[{model, licence_sha256, accepted_at}]`, all or nothing; starts no download, only a check of files already on this Mac; the dev bridge serves it only with `--allow-accept`, and refuses that flag on the real app settings |
| `install_models` | `ids` | null; refused unless every id has a valid accept. Finds the files on this Mac by sha256 (`models_dir`, `model_search`, the Hugging Face cache), else downloads them; progress as `model-event` |
| `read_hardware` | none | `{facts: {chip (apple_silicon, intel or unknown), chip_name, memory (bytes), macos, models_disk: {path, free}, sets_disk: {path, free}}, warnings: [{kind (chip, macos, memory, models_disk or sets_disk), say, fails}], rows: [{label, value, say, warn}], models: [{id, say: []}], models_need, key, dismissed, measured}`: this Mac read on the Mac (sysctl, statvfs) and judged against what was measured (`core/src/hardware.rs`, D32). `warnings` worst first, empty when the Mac should be fine; `rows` for Settings; `models` the lines over a model's Download. It never blocks anything |
| `dismiss_hardware` | `key` (from `read_hardware`) | as `read_hardware`, with `dismissed` true while the facts behind `key` stay the same; kept in `hardware-dismissed.json` beside the settings |
| `open_files` | `asset`, `n`, `engine` (optional: `sbox`, `unreal` or `roblox`; none: all of them) | `{folder, opened}`; the window opens that folder of the version's game files in Finder, the bridge opens nothing and says `opened: false` |
| `open_licence_page` | `id` | null; opens the licence's source page in the browser (app window only, not served by the bridge) |
| `open_claude_page` | none | null; opens the page Claude Code is got from in the browser (app window only) |
| `cancel_install` | `id` | null; a download stops between chunks and keeps its `.part` for a later resume |
| `pending_show` | none | `ShowRequest[]`: `{id (string), asset, name, before, now, by, at, held}` |
| `dismiss_show` | `id` (string) | null |
| `pending_presentations` | none | presentations not opened yet: `[{id, title, by, at, held, replaces, items: [{name, before, now, clip}]}]`, `before` and `now` each `{file, what, clips}` |
| `read_presentation` | `id` | one of them, also after it was opened |
| `dismiss_presentation` | `id` | null; it waits no more, its models stay |
| `list_presentations` | none | every one kept, newest first, a thread of rounds as one line: `[{id, title, by, at, items, round, rounds, waiting, marks, open_marks, unheard}]` |
| `read_measured` | `id` | `Measured[]`, one for each item, at once; starts the measuring when nothing was measured. Ask again on `presentation-event` with `what: "measured"` |
| `person_mark` | `id`, `item` (from 1), `side`, `spots`, `clip`, `at`, `view`, `text` (may be empty) | the new mark |
| `person_say` | `id`, `text`, `mark` (optional: a reply under it) | what was said |
| `person_change` | `id`, `mark`, `text`, `done`, `remove` | the mark, or null when it was removed. Text and removing: their own only |
| `person_answer` | `id`, `item` (null: the presentation's own question), `pick`, `text` (neither: takes the answer back) | the question with its answer |
| `set_typing` | `typing` (bool) | null |
| `read_file` | `rel`, `asset` (optional: a file in another asset folder, for the lineup), `presentation` (optional: an id; `rel` is one of its models) | bytes (bridge: `GET /api/file?rel=R&asset=DIR` or `&presentation=ID`) |

Events: `run-event` (as before, each now with `n`: the version its run makes, null for a stage run),
`version-event` (`{asset, name, n, state, message}` whenever a version.json changes), `show` (a ShowRequest), `present` (a presentation),
`presentation-event` (`{id, rev, what}` with `what` one of `talk`, `listening` or `measured`: read it again, D79),
`line-event` (the line as `waiting_makes` gives it, on every change),
`height-event` (`{asset, name, height}` when a height, or the size of an asset's game files, may have changed) and
`model-event` (`{model, state, file, done_bytes, total_bytes, message}`, at most every 250 ms per model and on every
state change). A run event with `kind: "detail"` (`{run, n, step, done, what, image, overall, part, started, usual, note}`) carries a step's own
`@progress` line (docs/generator.md 7.8). The
dev bridge's `GET /api/events` gives `{seq, channel, event}` with `channel` the Tauri event name; it sends only run
events unless asked with `&channels=all` (or a comma list), as the lab's run-log page expects; the screens ask for `channels=all`.

### Every command over HTTP (D33)

Any AI on this Mac drives the app with plain `curl`: nothing to install. The app window listens on `127.0.0.1` while it is
open, at port 7417 or the next free one, and writes `{url, pid, started}` to `server.json` beside its settings (removed
when it quits); `pipeline api` prints that URL (exit 1 when the app is not open). The dev bridge serves the same commands
on its `--port`. Both come from one command table, `core/src/api.rs` (`http.rs` serves it):

- `GET /api`: every command in one line, the event channels, and what there are recipes for. `GET /api/<name>`: one command's arguments
  as JSON Schema, what it returns, an example, whether it changes a model, its long help and refusals. `GET /api/recipes`: the order of
  calls for "open a mouth", "find a hinge", "rig a four-legged animal", "add a clip", "save and show", "show the person before and now".
- `POST /api/<name>` with a JSON object. A refusal is status 400 `{"error", "valid"}`: a wrong type, a value outside its
  list or range, a missing or **unknown** argument, an unknown name; `valid` lists what would have been accepted. A refused
  call changes nothing. A null for an optional argument is the same as leaving it out. A body that is not JSON is refused.
- Loopback only, no CORS headers, 403 for a Host or Origin that is not loopback (as the bridge always did).
- The window does not serve `accept_licences` or `save_settings` over HTTP (the person's own click; the bridge serves
  them for development, `accept_licences` only with `--allow-accept`), nor anything that opens a page or Finder.

**Edit sessions** (`core/src/edit.rs`; the worker protocol is [docs/edit-worker.md](../docs/edit-worker.md)).
`edit_open {asset, from, by}` opens a finished version of an asset in a set the app knows (refused while the asset is
being made) and starts the Python edit worker on a copy of its master in `<asset>/edits/<id>/`. Every command that changes
the model is snapshotted (`snaps/<k>/`), so `undo`, `checkpoint {tag}` and `rollback {tag}` restore a copy, and a worker
that crashes loses nothing: the next call starts a new one on the newest snapshot. Every call and answer goes to `edit.json`.
A session left open when the app closed is listed by `edit_list` and goes on at the next call. `edit_close` drops it.
`edit_save {session, why, by}` builds the next version in `takes/.edit-<id>/` (the worker's compacted `master.glb` and
`asset.json` in `export/<stem>/`, the same master as `<stem>.glb`, the opened version's `settings.json` and `concept/`,
`edit.json`, `edit/` with every picture the session drew), runs `check_master.py` on it (any FAIL refuses the save and
keeps the session; an edit has no triangle budget, D41: the answer gives `triangles` and `triangles_from` as
information, and the triangles row gives the two counts with no limit, D46), then takes the next number and renames it
into place. `undo` and `rollback` answer `{changed, summary}` like every editing command.
`version.json` says `why: {kind: "edit", text, by, from}`. Its game files are then written in the background, as a
made version's are (D52): `files.state` is `writing`, then `right`, or `failed` with the reason (the save stands; `write_files`
tries again, and is also what gives an edit saved before this its first files). A rigged version's Unreal and Roblox files
are one animated `.glb` each, with its bones and every clip; its s&box files one `.fbx` with the same (D67: checked with
other readers, never opened in s&box). A rigged version saved before that has none for s&box: `files.note` says so, and
`write_files` writes them. Events: `edit-event` `{asset, name, session, from, by, state (open, changed, looked, saved, closed), last, picture, n}`.

<!-- commands table: made from app/core/src/api.rs; PIPELINE_WRITE_README=1 cargo test -p pipeline-app-core readme rewrites it -->
| Command | Group | Arguments (required in bold) | Served | Summary |
|---|---|---|---|---|
| `list_sets` | Sets | none | everywhere | The sets this app knows, the one opened last first |
| `list_set` | Sets | **`set`** | everywhere | A set's pieces: each asset with its newest, accepted and shown versions |
| `read_set` | Sets | **`set`** | everywhere | A set's name, folder and style brief |
| `set_brief` | Sets | **`set`**, **`text`** | everywhere | Write a set's style brief |
| `create_set` | Sets | `name` | everywhere | A new, empty set in the sets folder |
| `open_set` | Sets | **`path`** | everywhere | Open a set (or an asset in one) so the app knows it |
| `last_place` | Sets | none | everywhere | The last asset, else the last set |
| `list_versions` | Versions | **`asset`** | everywhere | An asset's versions, oldest first, with the model and drawing each shows |
| `read_version` | Versions | **`asset`**, **`n`** | everywhere | One version with what its folder holds |
| `accept_version` | Versions | **`asset`**, **`n`** | everywhere | Accept a finished version: it stands in the set |
| `unaccept_version` | Versions | **`asset`**, **`n`** | everywhere | Take an accept back |
| `go_back_to_version` | Versions | **`asset`**, **`n`** | everywhere | Go back to a finished version: a new version that is a copy of it |
| `make_version` | Make | **`asset`**, `by`, `changes`, `from`, `instead`, `note`, `pins`, `size` | everywhere | Make the next version, from a note (read by the note agent) or an agent's own settings changes |
| `stop_make` | Make | none | everywhere | Stop the make that runs |
| `making` | Make | none | everywhere | The make going on now, or null |
| `try_again` | Make | **`asset`**, **`n`** | everywhere | Make a version that did not finish again, the way its trouble says |
| `waiting_makes` | Make | none | everywhere | The makes waiting in line |
| `remove_waiting` | Make | **`id`** | everywhere | Take a make out of the line |
| `start_waiting` | Make | `id` | everywhere | Start a held make (or all of them) |
| `start_make_from_file` | Make | **`path`**, `pick`, `set`, `size` | everywhere | A new asset from a model file, a picture or words, and its Version 1 |
| `pick_drawing` | Make | **`asset`**, **`k`**, **`n`** | everywhere | Build a version from one of its drawings, exactly as it was drawn |
| `draw_more` | Make | **`asset`**, **`n`** | everywhere | Draw four more drawings to pick from, beside the ones a version has |
| `stop_picking` | Make | **`asset`**, **`n`** | everywhere | Stop waiting for a pick; the drawings stay and one can still be picked |
| `read_height` | Height | **`asset`** | everywhere | An asset's real height (D31) |
| `set_height` | Height | **`asset`**, **`metres`** | everywhere | Set an asset's real height; its used game files follow |
| `write_files` | Height | **`asset`**, **`n`** | everywhere | Have a finished version's game files at the asset's height |
| `open_files` | Height | **`asset`**, `engine`, **`n`** | everywhere | Where a version's game files are (the window's button also opens Finder) |
| `show` | App | `args`, `asset`, `before`, `by`, `cwd`, `now` | everywhere | Ask to show the person two versions side by side (waits while they type a note) |
| `pending_show` | App | none | everywhere | Show requests not yet dismissed |
| `dismiss_show` | App | **`id`** | everywhere | Dismiss a show request |
| `present` | App | `ask`, `by`, `compare`, `heat`, **`items`**, `replace`, **`title`** | everywhere | Put models in front of the person: before and now side by side, playing their clip together (waits while they type a note) |
| `pending_presentations` | App | none | everywhere | Presentations the person has not opened yet |
| `read_presentation` | App | **`id`** | everywhere | One presentation; its models are GET /api/file?presentation=<id>&rel=<file> |
| `dismiss_presentation` | App | **`id`** | everywhere | A presentation was opened, or is not wanted now: it no longer waits |
| `list_presentations` | Presentations | none | everywhere | The presentations still kept, the newest first; a thread of rounds is one, by its newest |
| `read_measured` | Presentations | **`id`** | everywhere | Everything measured of a presentation's items, with the heat files' names |
| `measure_presentation` | Presentations | `clip`, `curves`, **`id`**, `item`, `seconds` | everywhere | What changed, in numbers: stretch, moved, twitch and folded, before and now, with the worst places |
| `mark_presentation` | Presentations | `add`, `by`, `change`, **`id`**, `remove` | everywhere | Paint marks on the models with words, change or remove your own: the person sees them at once |
| `say_presentation` | Presentations | `by`, `done`, **`id`**, `mark`, **`text`** | everywhere | Say something in a presentation: under a mark, or in general |
| `change_presentation` | Presentations | `ask`, `by`, `compare`, `heat`, **`id`**, `items` | everywhere | Set or change an item's line, a question, or the heat map it opens with, while the person looks at it |
| `wait_presentation` | Presentations | `after`, **`id`**, `seconds` | everywhere | Wait until the person says something: new marks, replies, answers |
| `look_presentation` | Presentations | `at`, `clip`, `compare`, `heat`, **`id`**, `item`, `mark`, `marks`, `sides`, `size`, `view`, `worst` | everywhere | A picture of an item as the person sees it: before and now side by side, with the heat and the paint |
| `person_mark` | Presentations | `at`, `clip`, `heat`, **`id`**, **`item`**, **`side`**, **`spots`**, `text`, `view` | dev bridge only | The person's own mark, painted with the brush |
| `person_say` | Presentations | **`id`**, `mark`, **`text`** | dev bridge only | The person's own words: under a mark, or in general |
| `person_change` | Presentations | `done`, **`id`**, **`mark`**, `remove`, `text` | dev bridge only | The person ticks a mark off, or changes or removes one of their own |
| `person_answer` | Presentations | **`id`**, `item`, `pick`, `text` | dev bridge only | The person's answer to an item's ask, or to the presentation's |
| `set_typing` | App | **`typing`** | everywhere | The note field is being typed in (what an agent shows waits) |
| `read_file` | App | `asset`, `presentation`, **`rel`** | GET route | A file inside an asset folder, as bytes |
| `get_settings` | Settings | none | everywhere | The app settings |
| `save_settings` | Settings | **`settings`** | dev bridge only | Write the app settings |
| `open_asset` | Stage runs | **`path`** | everywhere | Open an asset folder for the stage runs |
| `asset_state` | Stage runs | none | everywhere | What the open asset folder holds |
| `list_files` | Stage runs | `sub` | everywhere | Files in the open asset folder |
| `plan_run` | Stage runs | **`request`** | everywhere | The make-asset lines a stage run would run |
| `run` | Stage runs | **`request`** | everywhere | Run make-asset steps on the open asset (writes its out/) |
| `cancel_run` | Stage runs | **`run`** | everywhere | Stop a stage run |
| `running` | Stage runs | none | everywhere | The stage run going on, or null |
| `list_models` | Models | none | everywhere | The models, their licences and whether they are here |
| `read_licence` | Models | **`id`** | everywhere | A model's licence text |
| `licences_due` | Models | none | everywhere | The licences not validly accepted |
| `accept_licences` | Models | **`licences`** | dev bridge only | Accept licences (the person's own click; the dev bridge only with --allow-accept) |
| `install_models` | Models | **`ids`** | everywhere | Find or download accepted models |
| `cancel_install` | Models | **`id`** | everywhere | Stop a download between chunks |
| `read_hardware` | Models | none | everywhere | This Mac against what the steps need (D32) |
| `dismiss_hardware` | Models | **`key`** | everywhere | Close the hardware banner |
| `open_licence_page` | Models | **`id`** | app window only (invoke) | Open a licence's source page in the browser |
| `open_claude_page` | Models | none | app window only (invoke) | Open the page Claude Code is got from |
| `edit_open` | Session | **`asset`**, `by`, **`from`** | everywhere | Open an edit session on a finished version; nothing is saved until edit_save |
| `edit_list` | Session | none | everywhere | The open edit sessions, also those left open when the app closed |
| `undo` | Session | **`session`** | everywhere | Take back the last change |
| `checkpoint` | Session | **`session`**, **`tag`** | everywhere | Name this point, to roll back to |
| `rollback` | Session | **`session`**, **`tag`** | everywhere | Go back to a checkpoint; the changes after it are gone |
| `edit_close` | Session | `asset`, **`session`** | everywhere | Close a session without saving; its folder is removed |
| `edit_save` | Session | `by`, `inside`, **`session`**, **`why`** | everywhere | Save the session as the asset's next version (Version N+1), beside the one it was opened from |
| `look` | Look | `clip`, `colour_by`, `highlight`, **`session`**, `sheet`, `show`, `size`, `ticks`, `time`, `views`, `wire` | everywhere | Pictures of the model in the PSX look, textured, nearest texels |
| `measure` | Inspect | `a`, `b`, **`session`**, **`what`** | everywhere | Bounds, height, or the distance between two points, in metres |
| `slice` | Inspect | **`axis`**, `bins`, **`session`**, `within` | everywhere | Triangle counts in bands along an axis, with gaps flagged: how a lip line or a hinge is found |
| `paint_at` | Inspect | `box`, `point`, `select`, **`session`** | everywhere | The paint at a point, box or selection, and the darkest spot there |
| `select` | Select | **`name`**, **`session`**, **`where`** | everywhere | Name a set of triangles by place; later commands use the name (changes the model) |
| `selections` | Select | **`session`** | everywhere | The named selections |
| `paint` | Paint | `clip`, **`colour`**, **`select`**, **`session`** | everywhere | Give a selection one new colour (any RGB); nothing else on the model changes (changes the model) |
| `recolour` | Paint | `clip`, **`colour`**, **`select`**, **`session`**, `strength` | everywhere | Move a selection's paint toward a colour, keeping its drawn shading, grain and speckle (changes the model) |
| `metal` | Paint | `bare`, `clip`, `colour`, `on`, `roughness`, **`select`**, **`session`** | everywhere | Say a selection is metal, all of it or only where its bare metal shows, or that it is not (changes the model) |
| `weather` | Paint | **`amount`**, `clip`, **`kind`**, `on`, `seed`, **`select`**, **`session`** | everywhere | Age a selection: rust, chipped edges, grime in the hollows or dust on the tops, in patches that follow the shape (changes the model) |
| `pick` | Paint | **`at`**, **`session`**, `size`, **`view`** | everywhere | What lies under one pixel of a view: triangle, point, normal, colour, selections |
| `cut` | Mesh | `between`, `cap`, `gap`, `plane`, **`session`** | everywhere | Cut a selection free (or along a plane) in place; split faces keep their UVs, caps take a painted texel (changes the model) |
| `transform` | Mesh | `falloff`, `move`, `pivot`, `rotate`, `scale`, **`select`**, **`session`** | everywhere | Move, turn or scale a selection, with an optional soft falloff into its neighbours (changes the model) |
| `smooth` | Mesh | `amount`, **`select`**, **`session`** | everywhere | Even out a selection: bumps, ledges and spikes settle into the surface round them (changes the model) |
| `thicken` | Mesh | **`depth`**, `direction`, `paint`, **`select`**, **`session`**, `side` | everywhere | Give a thin part depth along its normals (or one way), closing its rim (changes the model) |
| `extrude` | Mesh | `along`, `distance`, `paint`, **`select`**, **`session`** | everywhere | Push a selection out (or in) with new side faces round it (changes the model) |
| `inset` | Mesh | **`by`**, `depth`, **`select`**, **`session`** | everywhere | Set a selection's border in by a distance, making a ring of faces (and push it in or out) (changes the model) |
| `delete` | Mesh | **`select`**, **`session`** | everywhere | Remove a selection's triangles; the summary's holes say what is left open (changes the model) |
| `add` | Mesh | **`at`**, `inner`, `join`, `name`, `paint`, `rot`, `segments`, **`session`**, **`shape`**, **`size`** | everywhere | Add a new part: a box, cylinder, cone, sphere or tube, painted from the model's own texels (changes the model) |
| `subdivide` | Mesh | `cuts`, **`select`**, **`session`** | everywhere | Split a selection's triangles into smaller ones (finer to edit), shape and paint unchanged (changes the model) |
| `weld` | Mesh | `select`, **`session`**, **`tol`** | everywhere | Join spots closer than a distance into one (changes the model) |
| `symmetrize` | Mesh | `at`, `axis`, `from`, **`session`** | everywhere | Make one side a mirror of the other (changes the model) |
| `fill` | Mesh | `all`, `hole`, `name`, `near`, `paint`, **`session`** | everywhere | Close an opening (a hole from the summary's holes) (changes the model) |
| `reduce` | Mesh | `select`, **`session`**, **`to`** | everywhere | Fewer triangles, keeping the paint and the outline (a tool to choose, never forced) (changes the model) |
| `rig_auto` | Rig | `kind`, **`session`** | everywhere | A skeleton for the model's kind (four-legged animals in Slice 1) (changes the model) |
| `bone_add` | Rig | **`head`**, **`name`**, `parent`, **`session`**, **`tail`** | everywhere | Add a bone (changes the model) |
| `bone_set` | Rig | `head`, **`name`**, `parent`, **`session`**, `tail` | everywhere | Move or re-parent a bone (changes the model) |
| `skin_auto` | Rig | **`session`** | everywhere | Weight every corner to the skeleton (changes the model) |
| `weights` | Rig | `blend`, **`bone`**, **`select`**, **`session`**, **`value`** | everywhere | Set a bone's weight on a selection (changes the model) |
| `inside_make` | Rig | `maker`, **`session`** | everywhere | Put parts inside the skin (what shows when a game opens the model up), on its own bones (changes the model) |
| `inside_remove` | Rig | `region`, **`session`** | everywhere | Take the inside parts out: all, or one region's (changes the model) |
| `stiff` | Rig | `ball`, `joints`, **`session`**, `swing` | everywhere | Cut a model into solid parts that turn on its bones' joints and do not bend: robots, golems, machines (changes the model) |
| `joint_sweep` | Rig | `joints`, `most`, **`session`** | everywhere | Turn every joint of a stiff model through its travel: where parts hit or a gap opens, and the usable range |
| `clip` | Animate | `fps`, `loop`, **`name`**, **`seconds`**, **`session`** | everywhere | Add a clip (the clips already there are kept) (changes the model) |
| `keys` | Animate | **`bone`**, **`channel`**, **`clip`**, **`keys`**, **`session`** | everywhere | Key one channel of one bone in a clip (changes the model) |
| `walk` | Animate | `back_bend`, `name`, **`session`** | everywhere | Make a walk for a four-legged animal, or a slow heavy one for a two-legged figure, from its own legs and real size (changes the model) |
| `trot` | Animate | `name`, **`session`** | everywhere | Make a trot for a four-legged animal from its own legs and real size: diagonal pairs, with a moment in the air (changes the model) |
| `make_move` | Animate | **`move`**, `name`, **`session`** | everywhere | Give a four-legged animal a ready-made move: gallop, jump, lunge or headbutt, kick, flinch, death, idle or eat (changes the model) |
| `frames` | Animate | **`clip`**, `count`, **`session`**, `view` | everywhere | One sheet of the posed, textured model through a clip |
| `check_motion` | Animate | **`clip`**, **`session`** | everywhere | Tearing, stretch, single triangles gone flat or wide, foot slide, a trot's beat, what a ready-made move is held to, loop ends (that they meet, and at one speed) and joint ranges, each ok, warn or fail |
<!-- end of the commands table -->

## Where sets live (D30)

A set is a folder of asset folders, anywhere on the Mac. New sets are made in **`Pipeline sets` in the person's home
folder** (`~/Pipeline sets/My set`), so they are easy to find in Finder. Not in Documents: macOS asks before an app may
write there, and iCloud may copy Documents off the Mac, where one set can be many gigabytes. The app remembers the sets it opened in
`sets.json` beside its settings file (paths only, newest first); `list_sets` adds the last asset's set and what is in
`Pipeline sets`. The core never works the home folder out itself: the window passes it in
(`Service::with_sets_home`); the dev bridge and the tests make sets in `sets/` beside their own settings file.

## Settings

Tool locations live in the app settings file, never in code: `~/Library/Application Support/dev.pipeline.app/settings.json`
for the app, or the file given to the dev bridge. Every field is optional:

```json
{
  "pipeline": "/path/to/pipeline checkout (bin/make-asset, stages/flow.json); empty = the checkout the app was built from",
  "py": "/path/to/python with requirements.txt (PY)",
  "sculta": "/path/to/sculta (SCULTA)",
  "marigold_py": "/path/to/python with requirements-marigold.txt (MARIGOLD_PY)",
  "marigold_models": "/path/to/marigold weights: an older setting, one more folder to look in; never passed on as it is",
  "pipeline_mikk": "/path/to/libmikktspace (PIPELINE_MIKK)",
  "last_asset": "the asset folder opened last",
  "note_agent": "shell command for the note agent (prompt on stdin, JSON on stdout); unset = claude -p; \"off\" = none",
  "note_agent_name": "the agent's name in the app (default Claude Code)",
  "note_agent_timeout_s": 300,
  "delight_dropped": "true or false; unset = on when marigold_py is set and marigold-iid is accepted and installed (D21)",
  "models_dir": "where model downloads go; empty = models/ beside the settings file",
  "model_search": ["folders to look in for model files already on this Mac, before downloading"],
  "trellis_cli": "/path/to/trellis-cli (TRELLIS_CLI); empty = target/trellis-cpp/build/trellis-cli in the checkout",
  "concept_py": "/path/to/python with requirements-concept.txt (CONCEPT_PY); empty = target/concept-venv/bin/python",
  "model_lock": "optional lock file every model process waits on (PIPELINE_MODEL_LOCK)"
}
```

## Models and licences (docs/generator.md sections 3 to 5)

`stages/models.json` lists every model Pipeline can use, its licence text (bundled in `licences/`, pinned by sha256)
and its files (pinned by size and sha256; `tools/models/pin.py` prints a Hugging Face repo's list). Beside the settings
file the core keeps `licences-accepted.json` (written only by `accept_licences`, never by `save_settings`) and
`models-installed.json` (written only by the installer). Before a make, a stage run or an install, the core works out
which models the merged settings need (`generator: "trellis2"`: TRELLIS.2, DINOv3, BiRefNet, plus a Qwen drawer with
`concept` on; `delight` above 0: Marigold) and refuses unless each has a valid accept and a ready install. A file that
changed size or time since it was hashed is hashed again before anything uses it. Downloads go through `.part` files
with HTTP ranges (resumed after a cut or a cancel), never send a token, and must match the registry's sha256; the
DINOv3 licence is copied beside `dinov3.gguf`. `PIPELINE_HF_BASE` points downloads at a local server, for tests only.
The environment make-asset gets: `TRELLIS_CLI`, `TRELLIS_MODELS`, `CONCEPT_PY`, `QWEN_IMAGE`, `QWEN_IMAGE_LORA`,
`QWEN_EDIT`, `QWEN_EDIT_LORA`, `PIPELINE_Q8`, `MARIGOLD_MODELS` (from the install record; the old setting is only a
place to look) and `PIPELINE_MODEL_LOCK`; a make passes `--reuse-from` the base version's folder.

Settings other than the models have no screen yet; edit the file, then restart the app (or the dev bridge): the settings are read once at start.

## Build the app (no window)

```sh
cd app
bun install
CARGO_TARGET_DIR=$PWD/../target bunx tauri build --debug --no-bundle   # builds dist/ then target/debug/pipeline
```

`bunx tauri dev` and launching the built app open a window; do that only on a machine where that is wanted.

## Run in a browser (development, headless shots)

The dev bridge serves the same Rust commands over HTTP on loopback; Vite proxies `/api` to it.

```sh
CARGO_TARGET_DIR=$PWD/../target cargo build -p pipeline-app-core --bin pipeline-bridge
../target/debug/pipeline-bridge --port 5288 --settings /tmp/pipeline-settings.json --asset /path/to/asset-folder &
PIPELINE_BRIDGE=5288 bun run dev -- --port 5287 &          # pick free ports; then http://localhost:5287/
bun scripts/shot.ts "http://localhost:5287/#/asset?asset=%2Fpath%2Fto%2Fasset-folder" shots/asset.png --wait ".twv[data-ready]"
```

On new scratch settings every route shows the agreements screen first, so the bridge needs `--allow-accept` and one Accept
all (or a `licences-accepted.json` from an earlier scratch run) before `shot.ts` or `prove-screens.ts` can see the app.
`--pretend-hardware MAC` makes `read_hardware` answer for a made-up Mac (`m1-16`, `m3-pro-36`, `m-64`, `m-128`, `intel`,
`low-disk`, `old-macos`, `many`, or JSON such as `{"memory_gb": 24}`), for shots and tests; like `--allow-accept` it is refused
on the real app settings, and the app window has no such switch. The made-up Mac's models count as found when they are in
the Hugging Face cache, so give the bridge an empty `HF_HOME` to see what a Mac with nothing installed is told.
`--allow-accept` serves `accept_licences` for tests and proofs on a scratch settings folder; the bridge refuses to start
with it on the real app settings, so only Stephen's own click in the app ever writes a real accept record.

Work on a `cp -R` copy of an asset folder (symlinks stay links): a make writes `takes/<n>/` into it and the first one
moves its `out/`. The bridge never opens a window: its `open_files` only says where the game files are.

Lab pages: `#/dither`, `#/stage-picker`, `#/budget-slider`, `#/image-compare`, `#/map-chips`, `#/pixel-loader`,
`#/viewport-toolbar`, `#/buttons`, `#/readouts`, `#/set-rail`, `#/run-log`, `#/light-rows`, `#/psx-viewport`, and the
Light Table parts: `#/twin-view`, `#/view-controls`, `#/versions-column`, `#/decision-bar`, `#/start-make`, `#/top-bar`, `#/message-line`, `#/change-line`, `#/step-line`,
`#/lineup`, `#/soft-scroll`, `#/light-table` (all of them together), and `#/this-mac` (the hardware banner, This Mac and the lines over Download, D32). The models on the twin view, lineup, versions column
and light table pages are built in code (`src/lab/sampleMeshes.ts`: a lamp, a crate, a barrel), so those pages look the
same with or without a bridge. Only `#/psx-viewport` reads the bridge's open asset.

## Checks

```sh
bun run typecheck                                     # TypeScript
bun test src                                          # UI logic: screens, kit parts, run log, viewport
CARGO_TARGET_DIR=$PWD/../target cargo test --workspace   # Rust: state, arguments, runner with a fake make-asset
CARGO_TARGET_DIR=$PWD/../target cargo clippy --workspace --all-targets
bun run a11y http://localhost:5287                    # keyboard pass over the lab (dev server up, no bridge needed)
bun run shots http://localhost:5287                   # lab screenshots into app/shots/ (git-ignored)
bun scripts/prove-start.ts ../target/debug/pipeline-bridge MODEL.glb NEW_SCRATCH_DIR shots/start 5487   # the first Make, no model runs
bun scripts/prove-making.ts ../target/debug/pipeline-bridge COPY/of/asset/takes/N NEW_SCRATCH_DIR shots/making 5490   # no model runs
bun scripts/prove-walk.ts ../target/debug/pipeline-bridge COPY/of/asset/takes/N NEW_SCRATCH_DIR shots/walk 5490   # no model runs
# edits (D36 to D38): every edit command through a bridge on scratch settings, then the bark replay saves the next version
$PY ../stages/edit/tests/bridge_check.py --url http://127.0.0.1:PORT --asset COPY/of/set/dog --replay --out shots/edit
bun scripts/prove-edit.ts http://127.0.0.1:VITE_PORT http://127.0.0.1:PORT COPY/of/set/dog shots/edit
bun scripts/prove-present.ts ../target/debug/pipeline-bridge NEW_SCRATCH_DIR shots/present 5490 --py PYTHON --model "Name=MASTER_GLB,BEFORE_MODEL_DIR,NOW_MODEL_DIR"   # three or more; no model runs
bun scripts/prove-heights.ts ../target/debug/pipeline-bridge A/SET NEW_SCRATCH_DIR shots/heights 5490 --py PYTHON --heights 0.45,1.25,1.2,1.9,0.9   # only reads the set; no model runs; --ask asks the real Claude Code once
bun scripts/prove-hardware.ts ../target/debug/pipeline-bridge NEW_SCRATCH_DIR shots/hardware 5490   # this Mac and made-up Macs; no model runs
bun scripts/prove-set.ts http://localhost:5287 COPY/of/a/set shots/set --many COPY/of/a/set/of/thirty
bun scripts/prove-screens.ts http://localhost:5287 /path/to/COPY/of/asset shots/screens open|make|judge|back|thumbs|compare|set|size|hold
                                                      # the screens end to end, headless; `make` runs the whole flow
                                                      # (with delight on it loads Marigold: one heavy job at a time)
```
