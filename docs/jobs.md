# Jobs, schedules and the Aufgaben page

Everything Dossra does in the background (reading a source, indexing new files, checking norm pages, cleaning up)
is a **job**: a row in the `job` table that a worker picks up. The queue is ported from Vigildex
(`core/jobs.py`, `core/joblog.py`, `modules/scheduler`) without tenants, row-level security or NATS. Admins see
and steer it on **System → Aufgaben** (`/admin/aufgaben`).

Code: `backend/src/dossra/core/jobs.py` (queue, worker), `core/joblog.py` (log, steps, progress),
`core/scheduler.py` (schedules), `api/admin_jobs.py` (the page's API), `web/src/pages/admin/TasksPage.tsx`,
`JobPanel.tsx` (side panel and the pieces shared with the job page), `JobPage.tsx`, `ScheduleTab.tsx`, `tasks.ts`.

## Life of a job

```
enqueue ──> queued ──claim──> running ──> succeeded
               ^                 │
               └── retry ────────┤ (error, attempts left: back-off 5 s, 10 s, 20 s … up to 15 min, with jitter)
                                 ├──> dead       (PermanentJobError, or the last attempt failed)
                                 ├──> cancelled  (an admin cancelled it)
                                 └──> merged     (it failed while a follow-up was already waiting: the follow-up
                                                  does the same work, so it is the retry)
```

- `enqueue(session, kind=..., payload=..., dedupe_key=...)` inserts the row in the caller's transaction: the job
  exists only if the change that asked for it commits.
- Workers claim with the SQL function `dossra_claim_jobs` (`FOR UPDATE SKIP LOCKED` and a lease, 15 minutes by
  default). If a worker dies, its lease runs out and another worker takes the job over; the old worker's late result
  is ignored ("Lease verloren" in the log). So **handlers must be idempotent**: running one twice must do no harm.
- A job whose lease keeps running out ends `dead` with "attempts exhausted" instead of looping.
- `RetryLater(seconds)` waits without counting as an attempt (e.g. the NAS is asleep).
- `PermanentJobError("Quelle gelöscht")` ends the job at once: retrying cannot help.
- Wake-ups use `pg_notify`; workers also poll every 2 seconds, so a lost wake-up only costs time.

## No doubles: `dedupe_key`

Per job kind and `dedupe_key` there is **at most one running and one waiting** job:

| When a new request comes in and … | then |
|---|---|
| nothing of that kind and key is queued or running | a new job is queued |
| one is running, none waits | a new job is queued as its follow-up. It shows as "Wartet auf gleichen Auftrag" and starts once the running one ends |
| one is already waiting | nothing new is queued. The waiting job counts the request (`merged`) and its log says "Anfrage von L. Muster zusammengelegt" |

Example: a sync that takes 15 minutes, scheduled every 5 minutes, never has more than one waiting run behind it.

How it works: a partial unique index (`uq_job_dedupe_queued`: kind + dedupe key where status is `queued`) makes the
insert a no-op when one is waiting, and the claim function skips a queued job while one of the same kind and key is
running. The key says *what* the job works on:

| Job | `dedupe_key` |
|---|---|
| `sources.sync` | the source id (two sources sync at the same time; one source never twice) |
| `index.refresh_meta` | the source id, or `all` |
| `parcel.checks` | the parcel id |
| schedules, "Jetzt ausführen", `index.process_pending`, `index.rebuild`, `norms.*` | `all` (`jobs.ALL`) |

Jobs without a key have no protection (each enqueue makes a job). Keep the `idempotency_key` too where it says
"this exact request" (e.g. one schedule slot): it stops the same request twice, forever, not just while one waits.

**Index rebuild lock.** While `index.rebuild` runs, every other `index.*` job waits ("Wartet auf Neuaufbau"); the
rebuild replaces the whole index. The rule is one line in `CLAIM_SQL`.

## The job log, steps and progress

Every job has a log (`job_log` table) that the Aufgaben page shows and that can be downloaded as text:

- the worker's own events: started, retry, deferred, succeeded, dead, cancelled, merged, lease lost;
- what the handler logged while it ran: `dossra.*` loggers from INFO, everything else from WARNING;
- at most 500 lines per job; after that, lines are counted and one line says how many were left out.

A handler logs as usual (`log.info(...)`, `log.warning(...)`). **Warnings count as "Hinweise"**: a job that ends
well but logged warnings shows "Fertig mit Hinweisen" (e.g. "3 Dateien passwortgeschützt, übersprungen").

**One line per file.** The index and sync jobs name the files they worked on, so the log shows what happened and
not only "Fertig" (`file_line()` in `modules/indexing.py`):

| Job | Line | Level |
|---|---|---|
| Neue Dateien indexieren | `Indexiert: <Pfad> · 12 Seiten` (`, Text per OCR erkannt`), or `· nur Name und Ordner (…)` | OK |
| | `Übersprungen: <Pfad> · PDF ist passwortgeschützt` (the file can't be read as text) | Hinweis |
| | `Fehler: <Pfad> · Lesen fehlgeschlagen: …` (the NAS refused, or Dossra crashed on the file) | Fehler |
| Quelle abgleichen | `Neu:`, `Geändert:`, `Gelöscht: <Pfad>` (first 100 of each, then a count), then `31'204 Dateien unverändert` | Info |

A line shows as **OK** when the handler logs it with `extra=joblog.OK`. The panel's filter Hinweise shows warnings
and errors, Fehler only errors. A finished index job with several skipped files says "23 indexiert, 2 übersprungen"
in the list.

For long jobs, show steps and progress. Both do nothing outside a job, so the same code runs in tests and the CLI:

```python
from ..core import joblog

@jobs.handler("sources.sync")
def sync_source(ctx: JobContext) -> dict:
    joblog.step("Verbindung zur Quelle")          # a new step; the previous one counts as done
    ...
    joblog.step("Dateien vergleichen")
    for i, f in enumerate(files):
        joblog.progress(i, len(files), "Liest Ordner 2205_MFH_Lindenhof")   # written every 2 s at most
    return {"files": len(files), "new": new}        # shown as "31'204 Dateien, 37 neu"
```

When the job ends, its last step is marked done (or failed). Steps still to come are listed per kind in
`web/src/pages/admin/tasks.ts` (`TASK_STEPS`), and what runs afterwards in `TASK_NEXT`. Result keys get German words
in `api/admin_jobs.py` (`RESULT_WORDS`).

## Adding a job

1. Write the handler in a module (`modules/...py`) with `@jobs.handler("area.verb")`. Make it idempotent.
2. Import the module in `app.py` so the handler is registered in every process.
3. Enqueue it with a `dedupe_key` that names what it works on (see the table above).
4. Give it a German name in `TASK_NAME` (`web/src/pages/admin/tasks.ts`): verb + thing, no "Job".
5. Optional: steps and progress (above), a schedule in `SYSTEM_SCHEDULES` (`core/scheduler.py`).
6. Test it: `tests/test_jobs.py` shows how to run a worker once against the test database.

## Schedules

Schedules live in the `schedule` table; the system ones are in `SYSTEM_SCHEDULES` (`core/scheduler.py`) and are added
by `dossra migrate`. A schedule runs either every N minutes, or at fixed times written as a cron line.

**Cron lines are Swiss time.** They are read in `DOSSRA_TIMEZONE` (default `Europe/Zurich`), summer time included:
`0 6 * * 1` is Monday 06:00 all year. The page shows and edits them as weekdays plus a time ("Montag, 06:00");
other cron lines (steps, days of the month) are kept and can be edited under "Erweitert". On the night the clocks
go back, a time between 02:00 and 03:00 can run twice; on the night they go forward, such a time runs once, an hour
off. Keep schedule times outside 02:00–03:00.

One scheduler leads at a time (a Postgres advisory lock). Missed slots (server off) are merged into one run. Each
scheduled job gets `dedupe_key="all"`, so a slow job never piles up runs.

## The Aufgaben page

| View | Shows |
|---|---|
| Jetzt | running and waiting jobs, then those that ended in the last 24 hours; counts; refreshes every 3 s |
| Verlauf | jobs that ended, filter Fertig / Fehlgeschlagen / Abgebrochen / Zusammengelegt |
| Zeitplan | each schedule: when (Swiss time), next and last run, on/off, Ändern, Jetzt ausführen |

States: Läuft, Wartet, Wartet auf gleichen Auftrag, Wartet auf Neuaufbau, Neuer Versuch in N Min., Fertig, Fertig
mit Hinweisen, Fehlgeschlagen, Abgebrochen, Zusammengelegt. Clicking a job opens the side panel: steps with
progress, Gestartet, Dauer, Versuch N von M, Danach, the log (filter Alles / Hinweise / Fehler), Abbrechen,
Erneut versuchen and Protokoll herunterladen. **Ganze Seite** in the panel opens the job on its own page,
`/admin/aufgaben/<id>` (board "Idee 4c"): status, progress and actions on top, the steps and every fact (Erstellt,
Gestartet, Beendet, Dauer, Versuch, Zusammengelegt, Hinweise, Danach) on the left, the error in red if it failed, and
the log in full height on the right with a search field, line counts per filter and the attempt of each line.
"← Aufgaben" goes back to the list with the panel open. "Aufgabe starten" runs any schedule's task now, or rebuilds the index.

API (admins only): `GET /api/admin/jobs?view=now|history&status=`, `GET /api/admin/jobs/{id}` (with log),
`GET /api/admin/jobs/{id}/log.txt`, `POST /api/admin/jobs/{id}/cancel`, `POST /api/admin/jobs/{id}/retry`,
`GET|PATCH /api/admin/schedules`, `POST /api/admin/schedules/{id}/run`, `POST /api/admin/index/rebuild`.

Old jobs are deleted every night (`housekeeping.prune`: finished after 30 days, dead after 90); their log goes with
them. The same job deletes expired sessions and the previews of files that no longer exist (see [files.md](files.md)).
