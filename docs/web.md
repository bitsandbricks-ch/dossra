# Web UI

React + TypeScript + Mantine, built with Vite, in the same style as Vigildex. Shared look and components come from
Mike's packages `@bitsandbricks/ui` (theme, command palette) and `@bitsandbricks/tokens` (colours, sizes). All text
is German (Swiss spelling, du-form), following the brand guide.

## Run it

```sh
cd backend && uv run dossra serve --port 8000     # the API (see README)
cd web && npm install && npm run dev               # the UI on http://localhost:5173, /api goes to :8000
```

Production: `npm run build` writes `web/dist`. The server serves it when `DOSSRA_WEB_DIR` points there (the Docker
image does this). Fonts (Geist, Geist Mono) are bundled, so the office network never calls Google Fonts.

Checks: `npm test` (Vitest + Testing Library) and `npm run typecheck`.

## Code map (`web/src/`)

| File / folder | What it holds |
| --- | --- |
| `main.tsx` | loads fonts and styles, starts the app |
| `App.tsx` | providers and routes; each section's routes live in its own folder |
| `api.ts` | the fetch wrapper (`get`, `post`, `put`, `patch`, `del`, `ApiError`) and the calls for sign-in, search, documents, overview |
| `auth.tsx` | who is signed in (`useAuth`, `useMe`, `isAdmin`); a 401 anywhere shows the sign-in page |
| `theme.ts` | Planblau accent and square corners on the shared BitsAndBricks theme |
| `styles.css` | the soft look: shell, results table, info cards, chips, buttons |
| `format.ts` | Swiss dates and numbers, snippet and query helpers |
| `shell/` | header with NAS status and the rail (`Shell.tsx`, `nav.tsx`), the search bar (`SearchBar.tsx`: field, filter pills, ⌘K and / focus it), status bar, logo |
| `pages/search/` | the search page: result cards (`ResultCards.tsx`, default) or the list (`ResultsTable.tsx`), mouse and keyboard for both (`useResultNav.tsx`), filters, the side panel (`DocumentViewer.tsx`), the AI answer (`AnswerCard.tsx`, `SourcePanel.tsx`) |
| `pages/chat/` | saved chats with the AI ([ai-answers.md](ai-answers.md#chats)) |
| `pages/projects/`, `pages/norms/`, `pages/alerts/`, `pages/admin/` | one folder per section, each with a `routes.tsx` |
| `pages/tags/` | the page Tags and the tags on a file ([tags.md](tags.md)) |
| `pages/licence/` | System › Module und Lizenz (`/admin/lizenz`, a tab of the System pages, `ModulesPage.tsx`), the settings page of one module (`/admin/lizenz/<id>`, `ModuleSettingsPage.tsx`) and the licence banner in the shell ([licensing.md](licensing.md)) |

## Rules

- **Colour:** Planblau (`--d-planblau`) is what you can do: buttons, links, the active section. Waldgrün
  (`--d-waldgruen`) is where you are or what is applied: filter chips, selected rows, project numbers, the strip above
  the top bar. Status colours only mean status. Light mode only.
- **Look (brand guide section 7, mock board "Final: Suche (weich)"):** light grey page with the dot grid, white
  cards (`.card`, `.schild`, `.planliste-wrap`) with 1 px light lines and 12 px corners, 8 px buttons and inputs,
  pill chips, no heavy borders. Small uppercase labels (`.label`), numbers and paths in mono (`.mono`). Reuse the
  classes in `styles.css` (`.planliste`, `.schild`, `.chip`, `.primary-button`, `.open-button`, `.notice`) instead of
  new styles. The square "Planpapier" style was rejected.
- **Never show what the NAS hides.** The server already filters; the UI shows a 404 as "gesperrt oder nicht mehr da"
  and never guesses.
- **Norms are register entries.** Show number, edition, status, the office's own note and the viewer link. Text only for entries with "Volltext im Index" (docs/grundlagen.md), always cited with edition and page.
- **Every hit names its source:** document, page, and "nicht gefunden" when nothing matches.
- **No HTML from files.** Snippets come as escaped text with `<b>` around matches; `snippetParts()` turns them into
  React text. Never use `dangerouslySetInnerHTML`.
- **State in the address.** The search page keeps `q`, the filters (`art`, `typ`, `projekt`, `quelle`, `jahr`),
  `sort=neu`, `ansicht=liste`, `anzahl`, `doc` and `seite` in the URL, so a search can be bookmarked and the back
  button works. Older addresses with `normen=aus|nur` still work.
- **Cards first** (spec board "Karten", Idee 2). Each file card shows a picture of the type, the title and ending, the
  relevance meter (bars plus "beide Begriffe · 12 Stellen": the server sends `words`, `words_found` and `places` per
  hit), two lines of the best match, project, NAS path and the pages with matches. Norms (register only) and up to
  two projects with matches (`projects` in the answer, "Nur hier suchen") sit among the files. "Karten | Liste" next to
  the field switches to the table. "Sortieren" switches between Relevanz and Neueste (`sort=neu`). The side panel
  shows the selected file's page on a white sheet (an image or video shows itself, with the file page's preview URL), the pages with matches, Datei öffnen / Im Finder / Pfad kopieren
  and an info grid. It is 520 px wide; below 1200 px window width it floats over the results at the right edge.
- **Search as you type** (spec board "Tippen", Idee 1). On the search page the results follow the field 250 ms after
  the last key (from 2 characters); the first search gets a history entry, refining it replaces that entry. On the
  other pages with the bar, typing opens suggestions under the field (`shell/TypeAhead.tsx`): counts per kind, recent searches (kept
  in the browser's localStorage only), words to complete from the results, the best three files, projects and norms.
  ↑ ↓ choose, Enter opens the chosen one or all results, Tab takes the word, Esc closes. The field is an ARIA combobox.
- **Search bar only where you search.** `searchBarFor()` in `shell/nav.tsx` lists the pages with a search bar: the
  search page, Dateien and its folders, Grundlagen, Grundstücke (parcel search) and Start in privat mode. All others
  (Projekte, Merkliste, Meldungen, System, detail pages and forms) have none; ⌘K or / opens the search page there. A
  new page gets the bar only when it is added to that function.
- **Recent searches** (spec board "Leer"). Clicking into the empty field on any page with the bar lists the last five searches;
  picking one runs it. A search is remembered on Enter, on a suggestion, or when typing pauses on the search page.
  Typing "hol" and then "holz" keeps one entry, not two. Kept in the browser's localStorage only (10 entries).
- **Start page** (spec board "Start", Idee 3; `pages/search/StartView.tsx`, server `modules/start.py`, `GET /api/start`).
  The search page with nothing typed greets the person and shows six cards: Zuletzt gesucht (from this browser, with
  when and how many files), Zuletzt geöffnet (the server notes each open file page in `file_visit`), Gemerkte Suchen
  with "N neu" (files new or changed since the person last opened that search; `saved_search_seen`, set by
  `POST /api/saved-searches/<id>/seen`), Meldungen (open alerts, new files this week, scans without any text), Meine
  Projekte (projects the person is a member of, else the newest active ones, with new files this week) and Suchtipps.
  Every count uses the person's NAS groups and leaves out member-only projects they are not in.
- **Load more, no page numbers.** Scrolling to the end, or "Weitere Treffer laden", appends the next 20 results. `anzahl=40` records how many
  are shown (replacing the history entry, so Back still leaves the search). Opening a file keeps it; a new search or
  filter drops it. On return the page asks `/api/search` for `limit=anzahl` at once (at most 1000).
- **Mouse and keyboard on results** (`useResultNav.tsx`, spec board "Klick"; cards and list alike). Click on a result selects it and shows the
  preview; double-click or a click on the title opens the file page (`/dateien/<id>?q=&seite=`); Ctrl/⌘-click or
  middle-click opens a new tab; right-click opens `ContextMenu.tsx`. The list is one tab stop (roving `tabIndex`):
  ↑ ↓ move (↓ on the last row loads more), Enter opens, Ctrl+Enter new tab, Space toggles the preview, Shift+F10 or the
  menu key opens the menu, Ctrl+Shift+C copies the NAS path, Esc closes the preview, then goes to the search field.
  Never hide the focus ring: for a bare-looking button use the `link-reset` class, not an inline `all: unset`.
- **Back to the search** (`pages/search/lastSearch.ts`). The last search of the tab is kept in sessionStorage. "Zurück zu
  den Treffern" on the file and folder page restores its text, filters and view.
- **Folders** (spec boards "Idee 7" and "Idee 7b"). `/dateien` lists the sources, `/dateien/ordner/<source id>?pfad=…`
  one folder: the way down as links, the folder tree on the left, subfolders and files on the right
  (`pages/files/FolderPage.tsx`, API `/api/folders`). With `q` (kept from the results) it counts matches per file and
  subfolder, fades the rest, and "Nur Treffer" hides it; the pill "Suche: «…» ×" names that
  search and ends it. A search inside a file (`wort` on the file page) never reaches the folder. `datei=<id>` marks the file you came from. Every file path
  (result cards, the list, the side panel, the file page) is a row of links, one per folder
  (`pages/files/PathCrumbs.tsx`), and "Im Ordner anzeigen" sits in the side panel, the right-click menu and on the
  file page. In a folder the search field searches that folder and
  stays there; "Als Suche zeigen" opens the results, where the search page shows a "Nur in: …" chip with
  "mit Unterordnern" (`ordner=`, `unterordner=nein`, sent to `/api/search` with the source in `quelle`). The server
  builds folders from the index filtered by NAS groups; a hidden folder answers 404 like a missing one, and its name
  and file count never show.

## Search filters

The pills under the search field (`pages/search/FilterBar.tsx`) are dropdowns. A pill turns green and names its value
when a filter is applied; "Filter zurücksetzen" clears them all.

| Pill | Address | Sent to `/api/search` as | Choices from |
| --- | --- | --- | --- |
| Art (with results: the tabs above them, `ResultTabs.tsx`, one kind each) | `art=dateien,normen,3d,bilder,projekte,plaene` (all ticked = no `art`) | `typ` = the endings of the ticked file kinds, together with Dateityp; Normen and Projekte only show or hide those cards | fixed list (`ART_KINDS`) and the public data parts that are on (`kinds`); the tabs take their counts from `ext_counts`, the norms and `projects` of the answer |
| Projekt | `projekt=<id>,<id>` | `projekt` (repeated) | `/api/search/options`: projects with `files` (search box from 9 projects) |
| Typ | `typ=pdf,word` | `typ` = file endings (`filters.ts` `TYPE_FILTERS`) | `ext` of `/api/search/options` (`typesIn`); with a type on, norm rows and project cards are hidden (they are not files of that type) |
| Quelle | `quelle=<id>,<id>` | `quelle` (repeated) | `/api/search/options` |
| Tag | `tag=<id>,<id>` | `tag` (repeated) | `tags` of `/api/search/options`, the whole tree ([tags.md](tags.md)); hides norm rows and project cards like Typ |
| Jahr | `jahr=2023` or `2022-2023` | `jahr` (file date) | `/api/search/options` (`years`) |

Dateityp, Projekt and Quelle offer what the index has, whatever is searched, and load it again each time a menu opens.
Dateityp lists only endings whose content Dossra reads (`SUPPORTED` in `dossra.extract`) and that are in the index: files
known by name only (DWG, SKP, BAK ...) are found by name, under the tab Pläne or with `typ:dwg`. An ending without an entry in `TYPE_FILTERS`
is a type of its own (`typ=.skp`). After a search each value has the number of files found, also 0. The server counts
each menu without its own filter (`Searcher._choices`); the other filters apply. When a search has more than 1000
matching pages there are no numbers. The search page hands the counts to the search bar through `pages/search/found.ts`.

`/api/search/options` lists only projects the person may see, and only sources, endings and years where they can see at least
one file, so the dropdowns never reveal what the NAS hides. The Art counts come from the search itself, which only
counts files the person can see; with a Dateityp or Art filter on, the server counts without it, so the menu shows
what each kind would add. Quelle and Jahr narrow the files only, never the norms.
To add a filter: add the field to `Filters` and `readFilters()` in `filters.ts`, a `FilterMenu` in `FilterBar.tsx`, and
(if the server must filter) a query parameter in `backend/src/dossra/api/search.py` and `Searcher.search()`.

## Adding a page to a section

1. Build the page in the section's folder, e.g. `pages/projects/ProjectDetail.tsx`.
2. Add its route in that folder's `routes.tsx` (paths are relative: `<Route path=":id" element={<ProjectDetail />} />`
   becomes `/projekte/:id`).
3. Put its API calls next to it in `pages/projects/api.ts`, using `get`/`post`/... from `api.ts`, with types that match
   the server (`/api/docs` shows them).
4. Add a test next to it (`*.test.tsx`); `test/render.tsx` has `renderAt()` and `mockFetch()`. A test
   with its own `MantineProvider` needs `env="test"` on it, else menus sometimes stay hidden.

A new section needs a line in `shell/nav.tsx` (the rail) and a route in `App.tsx`. If people search
files there, add it to `searchBarFor()` too.
