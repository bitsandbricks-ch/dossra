import { expect, test } from 'vitest';
import type { FileDetails } from './api';
import { factGroups, keyFigures } from './FileFacts';

const file = (ext: string, kind: string, meta: FileDetails['meta']) =>
  ({ ext, size: 2048, page_count: 1, preview: { kind }, meta }) as unknown as FileDetails;

test('an e-mail shows attachments, recipients and the day it was sent', () => {
  const f = file('eml', 'text', { sender: 'Anna Muster', recipients: ['Bauleitung', 'Beat'], subject: 'Fenster',
    sent: '2024-05-14', attachments: ['Lieferschein.pdf'] });
  expect(keyFigures(f)).toEqual([['1', 'Anhang'], ['2', 'Empfänger'], ['14.05.2024', 'gesendet']]);
  const mail = factGroups(f).find(([name]) => name === 'E-Mail');
  expect(mail?.[1]).toContainEqual(['Von', 'Anna Muster']);
});

test('a ZIP shows files, folders and the unpacked size; a CSV rows and columns', () => {
  expect(keyFigures(file('zip', 'text', { files: 4, folders: 3, unpacked_bytes: 1705 })))
    .toEqual([['4', 'Dateien'], ['3', 'Ordner'], ['1,7 KB', 'entpackt']]);
  expect(keyFigures(file('csv', 'text', { rows: 2, columns: 3, delimiter: 'Semikolon' })).slice(0, 2))
    .toEqual([['2', 'Zeilen'], ['3', 'Spalten']]);
});

test('a scan names the pages read with OCR', () => {
  const groups = factGroups(file('pdf', 'pdf', { ocr_pages: ['S. 2', 'S. 3'], uncertain_pages: ['S. 3'] }));
  const datei = groups.find(([name]) => name === 'Datei')?.[1] ?? [];
  expect(datei).toContainEqual(['Texterkennung', 'S. 2, S. 3']);
  expect(datei).toContainEqual(['Unsichere Seiten', 'S. 3']);
});

test('a photo or video says it was read for its metadata, not as text', () => {
  const photo = { ...file('jpg', 'image', { camera: 'Apple iPhone 15' }), status: 'indexed', ocr: false } as FileDetails;
  const datei = (f: FileDetails) => factGroups(f).find(([name]) => name === 'Datei')?.[1] ?? [];
  expect(datei(photo)).toContainEqual(['Gelesen', 'Metadaten']);
  expect(datei(photo).map(([label]) => label)).not.toContain('Textebene');
  expect(datei({ ...photo, ocr: true })).toContainEqual(['Gelesen', 'Metadaten und Texterkennung']); // source opted in
  const video = { ...file('mov', 'video', {}), status: 'indexed', ocr: false } as FileDetails;
  expect(datei(video)).toContainEqual(['Gelesen', 'Metadaten']);
  const pdf = { ...file('pdf', 'pdf', {}), status: 'indexed', ocr: true } as FileDetails;
  expect(datei(pdf)).toContainEqual(['Textebene', 'Texterkennung']);
});
