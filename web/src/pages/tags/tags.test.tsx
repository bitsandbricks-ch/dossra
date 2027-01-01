import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useLocation } from 'react-router-dom';
import { SearchBar } from '../../shell/SearchBar';
import { mockFetch, renderAt } from '../../test/render';
import type { Tag } from './api';
import { FileTags } from './FileTags';
import { TagsPage } from './TagsPage';

const tag = (id: string, path: string, over: Partial<Tag> = {}): Tag => {
  const names = path.split(' › ');
  return { id, path, name: names.at(-1)!, level: names.length - 1, parent_id: null, files: 0, can_edit: true, ...over };
};
const TAGS = [
  tag('t1', 'Projekt', { files: 12 }), tag('t2', 'Projekt › Phase', { parent_id: 't1', files: 5 }),
  tag('t3', 'Projekt › Phase › Plan', { parent_id: 't2', files: 3, can_edit: false }), tag('t4', 'Wettbewerb'),
];
const ref = (t: Tag) => ({ id: t.id, name: t.name, path: t.path });
const sent = (calls: ReturnType<typeof mockFetch>, method: string) =>
  calls.filter((c) => c.init?.method === method).map((c) => [c.url.pathname, c.init?.body ? JSON.parse(String(c.init.body)) : undefined]);

describe('FileTags', () => {
  it('adds a tag from the list; tags the file has are not offered', async () => {
    const calls = mockFetch({ '/api/tags': TAGS, '/api/tags/t3/files/f1': [ref(TAGS[2]), ref(TAGS[3])] });
    renderAt(<FileTags fileId="f1" tags={[ref(TAGS[3])]} />);
    expect(screen.getByRole('link', { name: 'Wettbewerb' })).toHaveAttribute('href', '/?q=*&tag=t4');
    await userEvent.type(screen.getByLabelText('Tag hinzufügen'), 'phase>pl');
    await userEvent.click(await screen.findByRole('option', { name: 'Projekt › Phase › Plan' }));
    expect(await screen.findByRole('link', { name: 'Projekt › Phase › Plan' })).toBeInTheDocument();
    expect(sent(calls, 'PUT')).toEqual([['/api/tags/t3/files/f1', {}]]);
    expect(screen.getByLabelText('Tag hinzufügen')).toHaveValue('');
  });

  it('creates a new tag with its levels', async () => {
    const fresh = { id: 't9', name: 'Foto', path: 'Projekt › Foto' };
    const calls = mockFetch({ '/api/tags': (_u: URL, init?: RequestInit) => (init?.method === 'POST' ? fresh : TAGS), '/api/tags/t9/files/f1': [fresh] });
    renderAt(<FileTags fileId="f1" tags={[]} />);
    await userEvent.type(screen.getByLabelText('Tag hinzufügen'), 'Projekt > Foto');
    await userEvent.click(await screen.findByRole('option', { name: '«Projekt › Foto» neu anlegen' }));
    expect(await screen.findByRole('link', { name: 'Projekt › Foto' })).toBeInTheDocument();
    expect(sent(calls, 'POST')).toEqual([['/api/tags', { path: 'Projekt > Foto', parent_id: null }]]);
  });

  it('takes a tag off, and says so when the server refuses', async () => {
    mockFetch({ '/api/tags/t4/files/f1': [] });
    renderAt(<FileTags fileId="f1" tags={[ref(TAGS[3]), ref(TAGS[0])]} />);
    await userEvent.click(screen.getByRole('button', { name: 'Tag Projekt entfernen' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Nicht gefunden.');
    await userEvent.click(screen.getByRole('button', { name: 'Tag Wettbewerb entfernen' }));
    await waitFor(() => expect(screen.queryByRole('link')).not.toBeInTheDocument());
  });
});

describe('when the list of tags does not load', () => {
  it('the file says so instead of claiming there are no tags, until it loads', async () => {
    mockFetch({});
    renderAt(<FileTags fileId="f1" tags={[]} />);
    await userEvent.click(screen.getByLabelText('Tag hinzufügen'));
    expect(await screen.findByRole('alert')).toHaveTextContent('konnte nicht geladen werden');
    expect(screen.queryByText(/Noch keine Tags/)).not.toBeInTheDocument();
    mockFetch({ '/api/tags': TAGS });
    await userEvent.tab();
    await userEvent.click(screen.getByLabelText('Tag hinzufügen'));
    await waitFor(() => expect(screen.queryByRole('alert')).not.toBeInTheDocument());
  });

  it('the page drops the error once it loads', async () => {
    mockFetch({});
    renderAt(<TagsPage />);
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    mockFetch({ '/api/tags': TAGS });
    await userEvent.click(screen.getByRole('button', { name: 'Neuer Tag' }));
    await userEvent.type(await screen.findByLabelText(/Name/), 'Schnitt');
    await userEvent.click(screen.getByRole('button', { name: 'Speichern' }));
    expect(await screen.findByRole('link', { name: 'Phase' })).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });
});

describe('TagsPage', () => {
  it('shows the tree with counts, and changes only where allowed', async () => {
    mockFetch({ '/api/tags': TAGS });
    renderAt(<TagsPage />);
    const row = (await screen.findByRole('link', { name: 'Phase' })).closest('tr')!;
    expect(within(row).getByText('5')).toBeInTheDocument();
    expect(within(row).getByRole('link')).toHaveAttribute('href', '/?q=*&tag=t2');
    expect(screen.getByRole('button', { name: 'Projekt › Phase löschen' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Projekt › Phase › Plan löschen' })).not.toBeInTheDocument();
  });

  it('creates a subtag below its parent', async () => {
    const calls = mockFetch({ '/api/tags': TAGS });
    renderAt(<TagsPage />);
    await userEvent.click(await screen.findByRole('button', { name: 'Untertag zu Projekt › Phase' }));
    await userEvent.type(await screen.findByLabelText(/Name/), 'Schnitt');
    await userEvent.click(screen.getByRole('button', { name: 'Speichern' }));
    await waitFor(() => expect(sent(calls, 'POST')).toEqual([['/api/tags', { path: 'Schnitt', parent_id: 't2' }]]));
  });

  it('renames a tag and does not offer its own branch as parent', async () => {
    const calls = mockFetch({ '/api/tags': TAGS, '/api/tags/t2': ref(TAGS[1]) });
    renderAt(<TagsPage />);
    await userEvent.click(await screen.findByRole('button', { name: 'Projekt › Phase ändern' }));
    await userEvent.click(await screen.findByRole('combobox', { name: 'Liegt unter' }));
    expect((await screen.findAllByRole('option')).map((o) => o.textContent)).toEqual(['Projekt', 'Wettbewerb']);
    const name = screen.getByLabelText(/Name/);
    await userEvent.clear(name);
    await userEvent.type(name, 'Bauphase');
    await userEvent.click(screen.getByRole('button', { name: 'Speichern' }));
    await waitFor(() => expect(sent(calls, 'PATCH')).toEqual([['/api/tags/t2', { name: 'Bauphase', parent_id: 't1' }]]));
  });
});

describe('the filter Tag', () => {
  const OPTIONS = { projects: [], sources: [], years: [], ext: [], tags: TAGS };
  const Where = () => <output data-testid="where">{useLocation().search}</output>;

  it('shows all files of a tag when nothing is typed', async () => {
    mockFetch({ '/api/search/options': OPTIONS });
    renderAt(<><SearchBar /><Where /></>);
    await userEvent.click(await screen.findByRole('button', { name: 'Tag' }));
    await userEvent.click(await screen.findByRole('menuitem', { name: 'Plan' }));
    expect(screen.getByTestId('where')).toHaveTextContent('?tag=t3&q=*');
    expect(screen.getByRole('button', { name: 'Tag: Plan' })).toBeInTheDocument();
  });

  it('still shows all files of the tag when the field is cleared', async () => {
    mockFetch({ '/api/search/options': OPTIONS });
    renderAt(<><SearchBar /><Where /></>, '/?q=Holz&tag=t3');
    await userEvent.clear(screen.getByRole('combobox'));
    await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent('?q=*&tag=t3'));
    expect(screen.getByRole('combobox')).toHaveValue('');
  });

  it('stays away when the filters are reset right after clearing the field', async () => {
    mockFetch({ '/api/search/options': OPTIONS });
    renderAt(<><SearchBar /><Where /></>, '/?q=Holz&tag=t3');
    await userEvent.clear(screen.getByRole('combobox'));
    await userEvent.click(screen.getByRole('button', { name: 'Filter zurücksetzen' }));
    await new Promise((r) => setTimeout(r, 400)); // longer than the typing delay
    expect(screen.getByTestId('where')).toBeEmptyDOMElement();
  });

  it('is not there while the office has no tags', async () => {
    mockFetch({ '/api/search/options': { ...OPTIONS, tags: [], years: [2025] } });
    renderAt(<SearchBar />);
    await screen.findByRole('button', { name: 'Geändert' });
    expect(screen.queryByRole('button', { name: 'Tag' })).not.toBeInTheDocument();
  });
});
