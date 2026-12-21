/**
 * The last search in this tab, so a file or folder opened from it can lead back to exactly that search: the text as
 * typed, the filters, the view and how many results were loaded. File and folder addresses only carry the words to
 * mark (`q`); for a question these differ from what was typed.
 */
const KEY = 'dossra.lastSearch';

export function rememberLastSearch(words: string, params: URLSearchParams): void {
  try {
    sessionStorage.setItem(KEY, JSON.stringify({ words, params: params.toString() }));
  } catch {
    // Without storage, going back still finds the words.
  }
}

/** The address values of the search that found these words; only the words themselves if it was another search. */
export function lastSearch(words: string): URLSearchParams {
  try {
    const saved = JSON.parse(sessionStorage.getItem(KEY) ?? 'null');
    if (saved?.words === words) return new URLSearchParams(saved.params);
  } catch {
    // fall through
  }
  return new URLSearchParams({ q: words });
}
