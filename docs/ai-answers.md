# KI-Antworten in search

Mock boards "Idee 23" and "Idee 23b". Ask a question in the search field and an AI answers above the results, only from
the office's files and Grundlagen, with document, page and edition for every sentence, or says "Nicht gefunden".

## Setting it up

1. Get access to a provider. Infomaniak (default): open "AI Services", note the product number, create an API token.
   Proton: create a key in Lumo under "API keys" (needs a plan that includes the API, and credits). Both bill by usage.
2. System > KI-Antworten: enter key and product number, "Speichern und prüfen", then switch KI-Antworten on.
3. The server needs HTTPS to `api.infomaniak.com` or `lumo-api.proton.me`.

Off by default. Also off when "Fragen (KI)" is off in System > Funktionen, or with `DOSSRA_OUTBOUND_ENABLED=false`.

| Provider | Data centre | What it says about data (checked 2026-12-21) |
|---|---|---|
| [Infomaniak](https://www.infomaniak.com/en/hosting/ai-services) | Switzerland | queries are not stored and not used for training |
| [Proton Lumo API](https://proton.me/de/blog/lumo-code-api) | Switzerland and EU | not used for training; whether the API keeps logs is unclear |

## When the AI is asked

- A question that ends with "?" is asked by itself. Search follows every key, so an unfinished question is never sent.
- Everything else (plain words, a question without "?") shows the button "Mit KI beantworten".
- `search/question.py` decides what a question is and which words to search. This works without AI too: a question is
  searched by its words, all of them or, if no file has them all, any of them.

## What leaves the office

The question and up to 10 pieces of text, at most 2400 characters each and 2 per document, with title, date, edition,
page and project. The answer card shows exactly what was sent ("Ansehen"). Whole files, folders and the index stay.
The audit log records who asked, the provider and how many pieces were sent, not the question.

## What the AI may read

| Text | Rule |
|---|---|
| Office files | switch, on. Only with the asker's NAS groups (checked in the index and again in the database), without member-only projects they are not in, and without files hidden by System > Ausschlüsse |
| Laws (packs Recht CH, EU-Recht) | switch, on |
| VKF rules | switch, off: free to read, but no reuse licence |
| Paid standards (SIA, SN, EN, ISO, DIN, VSS) | **never**, and no switch, until the SIA agrees in writing |
| Other public texts (Lignum, MuKEn) | never: nobody has checked their terms |

Copies of paid standards on the NAS are ordinary files, so Dossra has to recognise them (`_blocked_files`). A file is
left out when

- its name starts with a standard's number (`SIA 265.pdf`), it lies in a folder named after a publisher (`Normen/SIA/`),
  or it lies in a Normen folder and names a number,
- the register uses it as a paid standard's text, or it is an identical copy of such a file (SHA-256),
- a page carries the publisher's copyright mark ("Copyright © 2012 by SIA Zurich").

A scan with a neutral name and no readable mark can slip through. Link it in Grundlagen, or add an exclusion rule. An
office document that quotes a standard is an office document and is sent. A working file named like a standard, such as
`SIA 118 Abnahme.docx`, is left out by mistake: rename it if the AI should read it.

## How an answer is checked

The AI must return each sentence with the number of a piece and a literal quote. `check()` then drops every sentence

- whose quote is not in that piece (spaces, line breaks and hyphens may differ; words and numbers may not be cut), or
- with a number that is not in its quotes, the document's own data or a norm number on the cited page.

With no sentence left, the answer is "Nicht gefunden". **This proves that the quote is real, not that the sentence reads
it correctly**, for example a "not" or a unit. So the panel marks the quoted words, and the card says that the original
counts. It is a research aid, not a compliance check.

Text in a file may try to give the AI orders. It has no tools and sees only what the asker may open, so the worst
result is a bad answer to that one question.

## Limits

- 60 questions per person and hour (`MAX_PER_HOUR`), counted in memory.
- The AI reads the best 10 pieces, not everything. "Which projects ..." can miss some; the card says so and the results
  below list them all.

## Code

| What | File |
|---|---|
| Question or search words | `backend/src/dossra/search/question.py` |
| Best pages for the words, with the search filters | `Searcher.pages()` in `search/service.py` |
| What may be read, prompt, checks | `modules/ai_answers.py` |
| Settings and sealed key (`app_setting`, key `ai`) | `modules/ai_settings.py` |
| Providers and the HTTP call | `modules/ai_provider.py` |
| API | `api/ai.py` (`POST /api/ai/answer`), `api/admin_ai.py` (`/api/admin/ai`) |
| Answer card, source panel | `web/src/pages/search/AnswerCard.tsx`, `SourcePanel.tsx`, `ai.ts` |
| Settings page | `web/src/pages/admin/AiPage.tsx` |
| Tests | `backend/tests/test_ai_answers.py`, `test_ai_api.py`, `AnswerCard.test.tsx`, `AiPage.test.tsx` |

To add a provider that speaks the OpenAI chat format, add it to `PROVIDERS` in `ai_provider.py` and to `PROVIDERS` in
`AiPage.tsx`. The tests use a fake service. The MCP server for other AI apps is issue #169.
