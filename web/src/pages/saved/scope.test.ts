import { describe, expect, it } from 'vitest';
import { scopeText, searchHref } from './scope';

describe('saved search labels and links', () => {
  it('names the scope', () => {
    expect(scopeText({ scope: 'privat', group_name: null, project: null })).toBe('Nur ich');
    expect(scopeText({ scope: 'gruppe', group_name: 'leitung', project: null })).toBe('Team leitung');
    expect(scopeText({ scope: 'projekt', group_name: null, project: { id: 'p1', number: '2101', name: 'Seeblick' } })).toBe('Projekt 2101');
    expect(scopeText({ scope: 'buero', group_name: null, project: null })).toBe('Ganzes Büro');
  });

  it('links to the search page with query and filters', () => {
    expect(searchHref({ query: 'Brandschutz UND Treppe', types: ['pdf', 'docx'], project: { id: 'p1', number: '2101', name: 'x' } }))
      .toBe('/?q=Brandschutz+UND+Treppe&typ=pdf&typ=docx&projekt=p1');
    expect(searchHref({ query: '', types: [], project: null })).toBe('/');
  });
});
