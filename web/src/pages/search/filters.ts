/** The file-type filters on the search page, and the file endings each one sends to /api/search as `typ`. */
export interface TypeFilter {
  key: string;
  label: string;
  ext: string[];
}

export const TYPE_FILTERS: TypeFilter[] = [
  { key: 'pdf', label: 'PDF', ext: ['pdf'] },
  { key: 'word', label: 'Word', ext: ['doc', 'docx', 'rtf', 'odt'] },
  { key: 'excel', label: 'Excel', ext: ['xls', 'xlsx', 'csv', 'ods'] },
  { key: 'powerpoint', label: 'PowerPoint', ext: ['ppt', 'pptx', 'odp'] },
  { key: 'ifc', label: 'IFC-Modell', ext: ['ifc'] },
  { key: 'bild', label: 'Bilder', ext: ['jpg', 'jpeg', 'png', 'tif', 'tiff', 'heic'] },
  { key: 'text', label: 'Text', ext: ['txt', 'md'] },
];

/** "pdf,word" (from the address) -> the known filter keys, in TYPE_FILTERS order. */
export function parseTypes(value: string | null): string[] {
  const keys = new Set((value ?? '').split(',').filter(Boolean));
  return TYPE_FILTERS.filter((f) => keys.has(f.key)).map((f) => f.key);
}

/** Filter keys -> file endings for the API. */
export function extensionsFor(keys: string[]): string[] {
  return TYPE_FILTERS.filter((f) => keys.includes(f.key)).flatMap((f) => f.ext);
}
