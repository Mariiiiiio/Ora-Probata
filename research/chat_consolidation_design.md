# Automatic chat consolidation: synthesized design

## Problem

When a stock's chat reaches a set volume, it consolidates itself into a research note. The conversations the note absorbed move to `data/ai_chat/old/`, the note names those files, and the next conversation starts from the note plus fresh 系統資料. Three things make this hard:
- **State lives in three places today.** `sessions.json` holds the session, `<T>.jsonl` the text, and the in-memory `_GEN` the current conversation number. 新對話 archives are linked to nothing.
- **Turns can block cleanup.** A turn's generator may hang at a `yield` after the browser leaves, so no required work can wait behind one.
- **The move must be crash-safe and idempotent.** It must never lose or double-cite a file.

## Usage (caller's view)

```python
# app.py: chat_api / chat_reset / chat_stop unchanged. Consolidation happens inside chat.stream().
@app.get("/api/chat/history")
def chat_history(t: str):
    t = norm(t)
    return {"t": t, **chat.view(t), "busy": chat.busy(t), "available": bool(chat.claude_bin())}
    # view = {messages, note, turns, volume, limit, files: [{name, state, started, ended, turns, seeded}]}

@app.get("/api/chat/file")                      # read-only, by the exact name a note cites: "old/MU-20261106-142725.jsonl"
def chat_file(name: str):
    rows = chat.read(name)
    if rows is None:
        raise HTTPException(404, "找不到這段對話")
    return {"name": name, "messages": rows}
```

```js
// renderChat: the note card heads the log; 舊對話 opens the stock's files; badge from h.turns, tooltip `未統整 v/limit 輪`
// chatSend: ev.type === "note" -> the log becomes noteCard + this message + the live reply; done.due -> a hint line
// any [data-file] chip -> openChatFile(name) in a read-only dialog (a seeded file shows its own note: lineage is clickable)
```

```python
# test_app.py: the fake claude gains a --json-schema branch that reads stdin and logs it
CH_.CONSOLIDATE_AT = 3
for q in ("一", "二", "三"): ev = list(CH_.stream("ZC", q, lambda: "CTX", "tz"))
assert ev[-1] == {"type": "done", "turns": 3, "due": True}
ev = list(CH_.stream("ZC", "四", lambda: "CTX-NEW", "tz"))     # consolidates first, then answers in the new file
assert [e["type"] for e in ev[:2]] == ["status", "note"] and ev[-1] == {"type": "done", "turns": 1}
```

## Shape

**The folder is the state** (base: candidate 1). The layout:
```
data/ai_chat/MU.jsonl                       active   (row 0 may be the note it began from)
data/ai_chat/MU-20261106-142725.jsonl       closed   set aside by 新對話, not yet consolidated (today's archives already are)
data/ai_chat/old/MU-20261106-141558.jsonl   old      consolidated: cited by exactly one note
```
- **Naming.** `Name` is the only code that knows the naming scheme. The stamp sits at the end, so `BRK-B` parses whole. A basename is fixed when the file closes, and after that only its folder changes. A note can therefore cite `old/<basename>` before the move, and the citation stays true.
- **Derived state.** `sessions.json` retires. Everything comes from one `_scan` of the stock's files, per single source of truth:
  - the session is the last successful reply's `session`
  - turns are the active file's successful replies
  - volume is the successful replies in live files, meaning closed files no note cites, plus the active file
  - lineage is a source file's row 0
- **Trigger.** Volume ≥ `CONSOLIDATE_AT = 10` answered turns, summed over the unconsolidated files, because "these windows" is plural. The check runs at the start of the next `stream()`, under that stock's turn lock and a `_GATE` slot, and before the user row is logged:
  - The triggering message is answered in the new conversation.
  - There are no threads and no new lock state.
  - Nothing that must happen waits behind a `yield`.
- **Order, with no `yield` in between:**
  - `_settle` moves files that some note already cites.
  - `_scan`, then the note call. Nothing has been written yet.
  - Under `_SLOCK`, with a guard that `_GEN` and the live set are unchanged:
    - (a) `_close_locked`, the same close path 新對話 uses
    - (b) `_write_note`: the new active file holding just the note row, via tmp file, fsync and `os.replace`. **This is the commit.**
    - (c) `_move_to_old` each source. It is idempotent and never overwrites.
  - Recovery:
    - A crash before (b) costs one repeated note call.
    - A crash after (b) leaves "stray" files. They are excluded from the volume, `_settle` moves them, and `read()` finds a file in either folder meanwhile.
- **The note.** One sessionless, tool-less `--json-schema` call. `NOTE_FIELDS` is the one list that drives the schema, the validation and the Markdown:
  - 結論
  - 已確認的數字與事實 (each with its source file)
  - 看法與理由 (each with its source file)
  - 待追蹤
  - 參考來源

  The note-level `sources` list is written by our code, never by the model.
- **Seed prompt.** `【系統資料】` fresh + `【前次討論的研究筆記】（統整自 …；數字以當時為準，衝突時以系統資料為準）` + note + extra + question.
- **新對話** is `reset`, the one close path: an instant rename with no Claude call. The closed file counts toward the next consolidation.
- **Interface depth.** The public surface is `stream`, `reset`, `stop`, `busy`, `view`, `read` and `claude_bin`. It hides naming, recovery, the two-phase commit, the note schema and the thresholds.

## Synthesis decision

- **Base:** candidate 1 (folder-as-state). It won fit and cost (5 vs 2) and interface depth (5 vs 4), and tied on crash safety and provenance. Its tests are deterministic, with no thread timing. It matches how the user describes the feature ("移到舊對話資料夾", "從哪幾個檔案來的"). Cross-judge: skipped, because no non-Claude model is available in Claude Code. The base was picked against the rubric alone.
- **Grafted from candidate 2:**
  1. **Note material on stdin**, as `=== 檔案：old/… ===` blocks, which removes the argv size limit (C1's open question 9). Verified on 2.1.318: stdin is read together with `-p`.
  2. **Per-finding citations.** Each fact or view carries a `source` constrained to an `enum` of the input files. Verified: Claude Code enforces the enum and attributed correctly. This is item-level provenance on top of C1's file list.
  3. **Usage on each reply:** `ctx`, the token size of the turn's last API call, recorded so the threshold can be tuned on measurements. It replaces C1's summed `tokens`.
  4. **`done.due: True`**, only when the next message will consolidate, adapted from C2's `done.consolidating`. The UI warns before the 20–40 s wait, and today's `done` assertions still hold.
- **Rejected from candidate 2:**
  - the SQLite ledger, background worker threads, UI polling, `.md` exports and migration code. They are more machinery than one stock's few small files justify.
  - seeding 新對話 from the latest note by default. It stays an open question.

## Tradeoffs accepted

- We accept a lossy source: final answers and tool labels, not fetched pages. In exchange, the cited files are exactly what was read, nothing outside the repo is needed, and it works on the Mac mini.
- We accept a 20–40 s wait once every ~10 turns, with a status line and an advance hint. In exchange, there are no threads, queues or "consolidating" state.
- We accept re-reading a stock's few small files per turn and view. In exchange, there is no index that can drift.
- We accept that after a lost Claude session ("No conversation found"), the file keeps counting turns while Claude restarts fresh with the data and note.

## Alternatives considered

- **Ledger as state (candidate 2).** Deep and well-constrained, but it exposes more surface (9 functions, 3 tables, startup `recover()`) and hides complexity this data size doesn't have.
- **`--resume --fork-session` writes the note.** It absorbs one session only, today's archives have no session, and it ties provenance to `~/.claude/projects`.
- **Consolidate in the background after `done`.** It needs threads, a consolidating state and a queue policy, plus the pre-turn check anyway.
- **Move first, then write the note.** A crash in between leaves files in `old/` that no note cites.

## Open questions and risks

- Is 10 answered turns the right volume? A token measure would be one line in `Scan.volume` once `ctx` data exists.
- Should 新對話 seed the next conversation with the latest note? Default: no, a blank slate as today.
- Should old conversations stay read-only? Rows keep `session`, so a "continue" via `--resume <id> --fork-session` can be added later.
- Should the note be editable? Default: no. Is a 30-minute cooldown after a failed note call right? Leave `--autocompact` at its default? It never fires at this volume.
- **Risk:** a client that disconnects during the 20–40 s note call still gets its consolidation committed, and its message is logged with no reply. The next `view` shows it.

## Next implementation step

Replace `sessions.json` and `history()` in `chat.py` with `Name`, `_rows`, `_scan`, `view` and `read`, and keep today's "chat ok" tests green. Then add the note call, `_consolidate`, the UI, and the new tests.

## Implemented (2026-11-07)

Built against this design in `chat.py`, with small changes to `app.py` (`/api/chat/history` returns `chat.view`; new `/api/chat/file`) and `web/app.js` / `style.css` (note card, 舊對話 list and viewer, `note` event, advance hint).

Deviations, both small:
- The active file's final name is planned before the note call. Graft 2 (per-finding citations) needs it in the material and the enum. The commit guard checks that the name is still free.
- One extra test covers 新對話 when no file is active, so only `_GEN` can catch it.

Verification:
- **`test_app.py` "chat ok"**, using the fake claude, covers:
  - the threshold and `done.due`
  - the move to old/, byte for byte
  - sources in the file list, the enum and stdin
  - the fresh-data seed prompt
  - lineage
  - a crash before the commit (one extra call) and after it (no second note; `_settle` finishes the move)
  - a failed note, plus cooldown
  - 新對話 during the note call, with and without an active file
  - dashed tickers and path validation
  - torn lines, and two resets in one second
- **Mutations.** Removing any one of these safeguards fails the tests: the `_GEN` guard, stray exclusion, `_settle`, the source enum, stamp collision avoidance.
- **One real consolidation** on a copy of the four MU conversations. It took 41.8 s. Every fact and view cited the correct file, links were kept, the two stopped questions were listed as unanswered, all four files moved, and the new conversation opened with the note.
- **Browser.** Checked the 舊對話 list and viewer on real files, plus the note card, the log swap and the advance hint with a mocked stream, at desktop and phone widths.
