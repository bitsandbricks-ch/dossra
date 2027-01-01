# Tags

People put tags on files by hand, to group them across folders and find them again. Tags form a tree
(`Projekt › Phase › Plan`) that the whole office shares.

## Rules

- **Only in Dossra.** Tags are rows in the database. Nothing is written to the NAS or into a file.
- **A tag stands for its branch.** Filtering by `Phase` also finds files tagged `Phase › Plan`.
- **Who may do what.** Everyone signed in may create tags and tag the files they can see. The person who created a tag and
  admins may rename, move and delete it. A tag with subtags is not deleted: delete or move those first.
- **NAS groups still decide.** A tag never shows a file the NAS hides, and counts only count visible files. The *names* of
  tags are visible to everyone in the office, so don't put confidential words in them.
- One name per level (upper and lower case are the same), at most 6 levels and 80 characters. `>` separates levels.
- **Files that move.** A file renamed or moved on the NAS within one source keeps its tags: the sync matches the old and the
  new file by size and modified time (`keep_for_moved`). The same sync must see the old path gone and the new one there. If
  a sync runs while the file is away, two files look the same, or the file was also changed, the tags are lost. They are also lost when a file leaves the source (deleted, or the source is removed).

## In the app

| Where | What |
| --- | --- |
| File page and search side panel | the file's tags, × to remove, a field to add. Typing `Projekt > Phase > Plan` creates missing levels |
| Search, filter «Tag» | several tags: files with any of them. Without a search word it lists all their files. Norms and project cards are hidden, they have no tags |
| Search field | `tag:Plan` finds the tag by its whole name, anywhere in the tree, with its branch. `tag:A tag:B` needs both, `-tag:A` leaves out |
| Tags (rail) | the tree with file counts; create, rename, move, delete |

A saved search does not keep the filter «Tag»; write `tag:Name` in the search words instead. That finds every
tag with this name: with `A › Plan` and `B › Plan`, `tag:Plan` finds the files of both.

## Code

| Where | What |
| --- | --- |
| `backend/src/dossra/core/models.py` | tables `tag` (tree, `parent_id`) and `document_tag`; migration `0024_tags.py` |
| `backend/src/dossra/modules/tags.py` | the rules above |
| `backend/src/dossra/api/tags.py` | `/api/tags`: list, create (`{"path": "A > B"}`, below `parent_id` if given), patch (`name`, `parent_id`), delete, `PUT`/`DELETE /{tag}/files/{file}` |
| `web/src/pages/tags/` | `TagsPage.tsx`, `TagDialog.tsx`, `FileTags.tsx` (file page and side panel), `api.ts` |
| `backend/tests/test_tags.py`, `web/src/pages/tags/tags.test.tsx` | tests |

Tags are not in the search index. The search asks the database for the files of a tag and passes their ids to the index
(`only_docs` in `Searcher`), so a new tag counts at once and needs no reindexing.
