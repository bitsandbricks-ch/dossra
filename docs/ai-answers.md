# KI-Antworten in search

Mock boards "Idee 23" and "Idee 23b". Ask a question in the search field and an AI answers, only from the office's files
and Grundlagen, with document, page and edition for everything it says.

- Tab "Alle": the short answer above the results. Tab "KI-Antwort" (`tab=ki`): the full answer with lists and tables, all
  sources, and a field for follow-up questions.
- Nothing found: no AI box and no AI tab. After a click on "Mit KI beantworten" one line says so.

## Setting it up

1. Get access to a provider. Infomaniak (default): open "AI Services", note the product number, create an API token.
   Proton: create a key in Lumo under "API keys" (needs a plan that includes the API, and credits). Both bill by usage.
   To compare: OpenAI (platform.openai.com) or Anthropic (platform.claude.com), see "Test providers".
2. System > KI-Antworten: enter key and product number, "Speichern und prüfen", then switch KI-Antworten on.
3. The server needs HTTPS to `api.infomaniak.com`, `lumo-api.proton.me`, `api.openai.com` or
   `api.anthropic.com`, whichever is chosen.

Off by default. Also off when "Fragen (KI)" is off in System > Funktionen, or with `DOSSRA_OUTBOUND_ENABLED=false`.

| Provider | Data centre | What it says about data (checked 2026-12-21) |
|---|---|---|
| [Infomaniak](https://www.infomaniak.com/en/hosting/ai-services) | Switzerland | queries are not stored and not used for training |
| [Proton Lumo API](https://proton.me/de/blog/lumo-code-api) | Switzerland and EU | not used for training; whether the API keeps logs is unclear |
| [OpenAI](https://developers.openai.com/api/docs/guides/your-data) (test) | USA | not used for training; kept up to 30 days |
| [Anthropic](https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data) (test) | USA | not used for training; deleted within 30 days |

## Test providers

ChatGPT and Claude are there to compare the Swiss models with. The page marks them "Zum Testen", because questions and
pieces of office files then go to the USA. Every rule below stays the same for them, also the lock on paid standards.
A ChatGPT or Claude subscription is not enough: the API has its own account and credit.

Prices per million tokens on 2026-12-21. A question sends up to about 10,000 tokens and gets back 1,000 to 3,000,
thinking included, so the balanced models cost roughly 3 to 5 US cents per question (an estimate, not measured).

| Use | OpenAI | Anthropic | In / out |
|---|---|---|---|
| Start here, balanced | `gpt-6.2-sol` | `claude-sonnet-5-6` | $2 / $10 |
| Best quality, to see what is possible | `gpt-6.3-astra` ($8 / $40) | `claude-opus-5-6` ($4 / $20) | |
| Fast and cheap | `gpt-6-luna` | `claude-haiku-5-5` | $0.10 / $0.50 |

## When the AI is asked

- A question that ends with "?" is asked by itself. Search follows every key, so an unfinished question is never sent.
- Everything else (plain words, a question without "?") shows the button "Mit KI beantworten".
- Opening the tab KI-Antwort asks by itself, plain words too. While typing on that tab, it asks once the text has not
  changed for 1.5 seconds.
- `search/question.py` decides what a question is and which words to search. This works without AI too: a question is
  searched by its words, all of them or, if no file has them all, any of them.

## Follow-up questions

A follow-up question names the chat it belongs to (`chat`). The server takes the last 5 questions with their answers and
the pages they cited from there (`chats.talk_before`). For each question it

- searches again with the new words, and with the words of the earlier questions, so "Und bei Stützen?" keeps its topic,
- finds the cited pages again **with today's rights and filters**. Naming a page never opens it,
- sends the talk along only to explain what is meant. An earlier answer is no source, so every sentence needs a quote again.

The search page shows the talk again for half an hour, also when you open a source and come back. After that it is in
Chat ("Im Chat öffnen").

## Chats

Every answer that found something is saved as a chat of the person who asked, also one asked on the search page.
"Chat" in the rail lists them by project (`web/src/pages/chat/`, `api/chats.py`, `modules/chats.py`, tables `chat` and
`chat_answer`). Nobody else sees a person's chats, admins neither. Single answers can be found by others, see below.

- A chat with a project searches only there. Changing the project counts for the next question.
- An answer holds the AI's text and, per source, the place and the quote, not the page. Opening a chat reads the pages
  again with today's rights (`ai_answers.reopen`). If the person may not open **all** sources any more, the answer is
  hidden. It is not deleted: when the NAS or a right comes back, so does the answer.
- When a quote is no longer on its page, the answer says that the source has changed. "Neu beantworten" asks again and
  replaces the answer.
- Chats and single answers can be deleted; that is final. Deleting a person deletes their chats.
- An answer that found nothing is saved only inside a chat. While someone types a question on the search page, the
  halves do not become chats of their own (`chats._still_typing`).
- With AI answers off, "Chat" is not in the rail; `/chat` still opens the saved ones to read.

## Saved answers in search

So nobody asks what somebody else has asked before (`modules/answers.py`, `api/answers.py`, `SavedAnswers.tsx`):

- Search shows a saved answer with all the words as "Schon beantwortet", and all of them on the tab Antworten. A
  question that is answered already, with unchanged sources, is not sent to the AI by itself again.
- The project page has a tab Chats with the person's own chats and the office's answers about the project.
- The page of a file and of a Grundlage lists the answers that cite it (`answers.citing`, `/api/answers?datei=` or
  `?norm=`, `chat/AnswerLinks.tsx`); without any, nothing is shown. A file also counts when the same content is cited
  under another path, or when a cited page of a Grundlage was read from it.
- An answer is found only by people who may see the chat's project **and** open all its sources, checked each time. The
  API never says who asked. The switch "Antworten im Büro auffindbar" on a chat turns it off for that chat.
- Answers that found nothing are not findable. The same question counts once: with a
  correction, else with its newest answer.
- "Im Chat weiterfragen" on somebody's answer starts an own chat with a copy (`origin_id`). Deleting the original
  deletes the copies.
- For a new question the AI reads the pages first that such answers cite (`answers.hints`). It gets the pages, never the
  answers, so an error is not passed on. The answer then says "Ausgehend von 1 früheren Antwort".
- With a Dateityp, Quelle, year or folder chosen, search shows files only and no saved answers.

## Corrections

Whoever sees a saved answer may correct it ("Korrigieren", `CorrectDialog.tsx`, second half of `modules/answers.py`):

- A correction names a page and the words on it that prove it. The server checks both like an answer of the AI: the words
  must stand on the page, every number of the text must stand in them, and paid standards cannot be a source.
- It replaces the answer at once, for everybody, also in the chats that hold it or started from it.
- "Verlauf" lists the versions (table `answer_version`), and anyone may put an earlier one back. Versions with a source
  the person may not open are left out.
- The page never says who corrected. The audit log does: `answer.correct`, `answer.restore`, `answer.doubt`, `answer.trust`.
- "Nur als fraglich melden" marks an answer. It is still found, but gives the AI no pages, and the question is asked again.
- "Neu beantworten" on a corrected answer keeps the correction in the history. The search page by itself never replaces one.

## What leaves the office

The question, the talk so far and up to 10 pieces of text, at most 2400 characters each and 2 per document, with title, date, edition,
page and project. The answer card shows exactly what was sent ("Ansehen"). Whole files, folders and the index stay.
The audit log records who asked, the provider and how many pieces were sent, not the question.

## What the AI may read

| Text | Rule |
|---|---|
| Office files | switch, on. Only with the asker's NAS groups (checked in the index and again in the database), without member-only projects they are not in, and without files hidden by System > Ausschlüsse |
| Laws (packs Recht CH, Recht EU) | switch, on |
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

The AI returns a short answer (`kurz`) and sections (`abschnitte`: text, list or table). Each sentence, list entry and
table row comes with the number of a piece and a literal quote. `check()` then drops every one

- whose quote is not in that piece (spaces, line breaks and hyphens may differ; words and numbers may not be cut), or
- with a number that is not in its quotes, the document's own data or a norm number on the cited page.

Headings and suggested questions have no quote, so they may only use numbers that the question or a piece has. With
nothing left, nothing was found. **This proves that the quote is real, not that the sentence reads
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
| Answer (short and full), talk, source panel | `web/src/pages/search/AnswerCard.tsx`, `ai.ts`, `SourcePanel.tsx` |
| Tabs | `web/src/pages/search/ResultTabs.tsx` |
| Settings page | `web/src/pages/admin/AiPage.tsx` |
| Tests | `backend/tests/test_ai_answers.py`, `test_ai_api.py`, `test_ai_provider.py`, `AnswerCard.test.tsx`, `AiPage.test.tsx` |

To add a provider that speaks the OpenAI chat format, add it to `PROVIDERS` in `ai_provider.py` and to `PROVIDERS` in
`AiPage.tsx`. Another format needs a branch in `chat()`, as for Anthropic. The tests use a fake service. The MCP server for other AI apps is issue #169.
