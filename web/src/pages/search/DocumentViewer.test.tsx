import { describe, expect, it } from 'vitest';
import { readAs } from './DocumentViewer';

describe('readAs ("Gelesen" in the side panel)', () => {
  it('shows Metadaten for photos and videos', () => {
    expect(readAs({ status: 'indexed', ocr: false, ext: 'jpg' })).toBe('Metadaten');
    expect(readAs({ status: 'indexed', ocr: false, ext: 'MOV' })).toBe('Metadaten');
    expect(readAs({ status: 'indexed', ocr: true, ext: 'png' })).toBe('Metadaten und OCR'); // source opted in
  });

  it('shows text or OCR for documents', () => {
    expect(readAs({ status: 'indexed', ocr: true, ext: 'pdf' })).toBe('mit OCR');
    expect(readAs({ status: 'indexed', ocr: false, ext: 'docx' })).toBe('Text');
    expect(readAs({ status: 'error', ocr: false, ext: 'jpg' })).toBe('nicht lesbar');
    expect(readAs({ status: 'pending', ocr: false, ext: 'jpg' })).toBe('noch nicht');
  });
});
