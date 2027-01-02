/**
 * "4 Kopien" on a result: the other files with the same content that also match. Search shows identical files once,
 * the oldest one (docs/duplicates.md). The menu lists where the copies are; a click opens that file's page.
 */
import { Menu } from '@mantine/core';
import { Link } from 'react-router-dom';
import type { SearchHit } from '../../api';
import { fileHref, stop } from './useResultNav';

export function Copies({ hit, query }: { hit: Pick<SearchHit, 'copies' | 'page'>; query: string }) {
  const copies = hit.copies ?? [];
  if (!copies.length) return null;
  return (
    // The menu opens outside the card, but its clicks still reach the card in React: stop them here.
    <span className="copies" {...stop}>
      <Menu position="bottom-start" radius="md" shadow="md" width={440}>
        <Menu.Target>
          <button type="button" className="page-pill" title="Dateien mit genau gleichem Inhalt">
            {copies.length === 1 ? '1 Kopie' : `${copies.length} Kopien`}
          </button>
        </Menu.Target>
        <Menu.Dropdown className="copies-menu">
          <Menu.Label>Gleicher Inhalt, auch hier abgelegt</Menu.Label>
          {copies.map((c) => (
            <Menu.Item key={c.id} component={Link} to={fileHref({ id: c.id, page: hit.page }, query)}>
              <span className="card-path">{c.source ? `${c.source}/` : ''}{c.path}</span>
            </Menu.Item>
          ))}
        </Menu.Dropdown>
      </Menu>
    </span>
  );
}
