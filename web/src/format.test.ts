import { formatAgo, formatBytes, formatDate, formatDuration, formatNumber, markWords, queryTokens, queryWords, snippetParts, trimToHit } from './format';

describe('Swiss formats', () => {
  it('groups thousands with an apostrophe', () => {
    expect(formatNumber(31204)).toBe("31'204");
    expect(formatNumber(999)).toBe('999');
    expect(formatNumber(1250.5)).toBe("1'250,5");
  });

  it('writes dates as dd.mm.yyyy', () => {
    expect(formatDate('2026-12-21T10:00:00')).toBe('21.12.2026');
    expect(formatDate(null)).toBe('');
    expect(formatDate('kaputt')).toBe('');
  });

  it('writes sizes and durations', () => {
    expect(formatBytes(512)).toBe('512 B');
    expect(formatBytes(1536)).toBe('1,5 KB');
    expect(formatBytes(38 * 1024)).toBe('38 KB');
    expect(formatDuration(42)).toBe('42 ms');
    expect(formatDuration(1250)).toBe('1,3 s');
  });

  it('says how long ago', () => {
    const now = new Date('2026-12-21T12:00:00Z');
    expect(formatAgo('2026-12-21T11:56:00Z', now)).toBe('vor 4 Min.');
    expect(formatAgo('2026-12-21T09:00:00Z', now)).toBe('vor 3 Std.');
    expect(formatAgo('2026-12-19T12:00:00Z', now)).toBe('vor 2 Tagen');
    expect(formatAgo('2026-11-01T12:00:00Z', now)).toBe('01.11.2026');
  });
});

describe('snippets', () => {
  it('splits the server snippet into plain text and matches', () => {
    expect(snippetParts('Tragende Wände in <b>Holzelementbau</b>, EI 30')).toEqual([
      { text: 'Tragende Wände in ', hit: false },
      { text: 'Holzelementbau', hit: true },
      { text: ', EI 30', hit: false },
    ]);
  });

  it('never lets HTML from a file through: escaped tags stay text', () => {
    const parts = snippetParts('&lt;script&gt;alert(1)&lt;/script&gt; <b>Brand</b>');
    expect(parts[0]).toEqual({ text: '<script>alert(1)</script> ', hit: false });
    expect(parts[1]).toEqual({ text: 'Brand', hit: true });
  });

  it('shortens long text before the first match so it stays visible', () => {
    const long = 'Wort '.repeat(40);
    const parts = trimToHit([{ text: long, hit: false }, { text: 'Brandschutz', hit: true }, { text: ' danach', hit: false }]);
    expect(parts[0].text.startsWith('… ')).toBe(true);
    expect(parts[0].text.length).toBeLessThanOrEqual(32);
    expect(parts[1]).toEqual({ text: 'Brandschutz', hit: true });
    const short = [{ text: 'kurz ', hit: false }, { text: 'Brand', hit: true }];
    expect(trimToHit(short)).toEqual(short);
  });

  it('handles empty snippets', () => {
    expect(snippetParts('')).toEqual([]);
    expect(snippetParts(null)).toEqual([]);
  });
});

describe('query words', () => {
  it('drops operators, fields, quotes and wildcards', () => {
    expect(queryWords('Holz* UND "Brandschutz" NICHT Wettbewerb projekt:2417')).toEqual(['holz', 'brandschutz', 'wettbewerb']);
  });

  it('marks words that start with a query word', () => {
    const parts = markWords('Das Geländer und die Geländerhöhe', ['geländer']);
    expect(parts.filter((p) => p.hit).map((p) => p.text)).toEqual(['Geländer', 'Geländerhöhe']);
    expect(parts.map((p) => p.text).join('')).toBe('Das Geländer und die Geländerhöhe');
  });

  it('marks operators and fields in the headline', () => {
    expect(queryTokens('holz UND typ:pdf').filter((t) => t.op).map((t) => t.text)).toEqual(['UND', 'typ:pdf']);
  });
});
