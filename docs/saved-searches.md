# Saved searches

Anyone can save a search (query plus filters: file types, project) and choose who sees it. Only the query is saved,
never results: whoever opens a saved search runs it with their own NAS groups, so a shared search never shows a file
the NAS hides from that person.

## Scopes and rights

| Scope (`scope`) | In the UI    | Who sees it                       | Who may save there                 | Who may change or delete it        |
| --------------- | ------------ | --------------------------------- | ---------------------------------- | ---------------------------------- |
| `privat`        | Nur ich      | the owner                         | everyone                           | the owner                          |
| `gruppe`        | Team         | members of the NAS group          | members of that group              | the owner, admins in the group     |
| `projekt`       | Projekt      | everyone who may see the project  | admins, project Leitung, Mitarbeit | the owner, admins, project Leitung |
| `buero`         | Ganzes Büro  | everyone                          | admins                             | the owner, admins                  |

A team is a NAS group (`app_user.nas_groups`); there is no separate team table. Also:

- A search with a project filter is hidden from people who may not see that project (the name would leak).
- Admins do not bypass NAS groups here either: an admin outside a group does not see that group's searches.
- Not visible answers 404, never 403. Shared searches (not `privat`) write an audit event on create, change, delete.
- When the owner's account is deleted, shared searches stay (owner empty); private ones are no longer visible.

## Code

| Where | What |
| --- | --- |
| `backend/src/dossra/core/models.py` | table `saved_search` (`SavedSearch`) |
| `backend/src/dossra/modules/saved_searches.py` | the rules above: `visible_query`, `may_save_to`, `may_change`, `save_options` |
| `backend/src/dossra/api/saved_searches.py` | `/api/saved-searches`: list (`?scope=`, `?projekt=`), `options`, create, get, patch, delete, `{id}/results` |
| `backend/tests/test_saved_searches.py` | scope and permission tests against Postgres (`DOSSRA_TEST_DATABASE_URL`) |
| `web/src/pages/saved/` | the Merkliste page, `SaveSearchDialog` (also for the search page), `api.ts`, tests |

`GET /api/saved-searches/{id}/results` answers exactly like `/api/search` (plus `saved`), filtered by the caller.
The web page opens a saved search on the search page as `/?q=…&typ=pdf,word&projekt=…`. `types` holds the search
page's filter keys (`pdf`, `word`, `excel`, `powerpoint`, `ifc`, `bild`, `text`, see `web/src/pages/search/filters.ts`);
the backend maps them to file endings in `modules/saved_searches.py` (`TYPE_FILTERS`), so keep both lists in step.
The search page has a «Suche speichern» button next to «+ Filter» once a search term is entered.

## Using the dialog on another page

```tsx
import { SaveSearchDialog } from '../saved/SaveSearchDialog';

<SaveSearchDialog opened={open} onClose={() => setOpen(false)} search={{ query, types, project_id: projectId }} />
```

A project page can list its saved searches with `listSaved({ projekt: projectId })` from `pages/saved/api.ts`.
