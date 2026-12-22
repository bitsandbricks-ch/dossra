import { artCounts } from './counts';
import { fileExtensions, readFilters } from './filters';
import { relevance } from './ResultCards';
import { mixRows, titleAfterCode } from './ResultsTable';

test('relevance meter: words found and places', () => {
  expect(relevance({ words: 2, words_found: 2, places: 12 })).toEqual({ bars: 3, label: 'beide Begriffe · 12 Stellen' });
  expect(relevance({ words: 2, words_found: 1, places: 1 })).toEqual({ bars: 2, label: '1 von 2 Begriffen · 1 Stelle' });
  expect(relevance({ words: 3, words_found: 3, places: 2 }).label).toBe('alle Begriffe · 2 Stellen');
  expect(relevance({ words: 2, words_found: 0, places: 1 })).toEqual({ bars: 1, label: 'Name oder Ordner passt' });
  expect(relevance({ words: 0, words_found: 0, places: 4 }).label).toBe('4 Stellen'); // "*"
});

test('Art counts from the answer', () => {
  expect(artCounts({ ext_counts: { pdf: 3, docx: 1, ifc: 2, jpg: 1, dxf: 1 }, norms: [], projects: [] }))
    .toEqual({ dateien: 4, normen: 0, '3d': 2, bilder: 1, projekte: 0, plaene: 1 });
});

test('Art and Dateityp together give the file endings', () => {
  expect(fileExtensions(readFilters(new URLSearchParams('')))).toEqual([]);
  expect(fileExtensions(readFilters(new URLSearchParams('art=3d')))).toEqual(['ifc', 'ifczip']);
  expect(fileExtensions(readFilters(new URLSearchParams('art=3d&typ=pdf')))).toEqual(['-']); // nothing fits both
  expect(fileExtensions(readFilters(new URLSearchParams('art=normen')))).toEqual(['-']);
});

test('project cards go after the second file, at most two', () => {
  const hit = (id: string) => ({ id, score: 1 }) as never;
  const project = (id: string) => ({ id, number: id, name: id, phase: null, hits: 1 });
  const { rows } = mixRows([], [hit('a'), hit('b'), hit('c')], [project('p1'), project('p2'), project('p3')]);
  expect(rows.map((r) => ('hit' in r ? r.hit.id : 'project' in r ? r.project.id : 'norm'))).toEqual(['a', 'b', 'p1', 'p2', 'c']);
});

test('the title next to a norm does not repeat its number', () => {
  expect(titleAfterCode('Lignum-Dokumentation Brandschutz', 'Lignum-Dokumentation Brandschutz (Holzbau)')).toBe('Holzbau');
  expect(titleAfterCode('SIA 265', 'Holzbau (Entwurf)')).toBe('Holzbau (Entwurf)');
});
