/**
 * System › Funktionen (boards "Idee 12" and "Idee 19"): which content Dossra reads, which areas the office sees, and
 * the presets by industry. The server keeps the switches (backend modules/features.py) and sends them with /me, so
 * every page can ask `useFeatures()`.
 *
 * To add a switch: add it in modules/features.py (CONTENT or AREAS and every preset) and give it its German text in
 * CONTENT_TEXT or AREA_TEXT below. To add a preset: PRESETS there and PRESET_TEXT here.
 */
import { useOptionalUser } from './auth';

export type ContentKey = 'text' | 'ocr' | 'photos' | 'videos' | 'plans' | 'music';
export type AreaKey = 'projects' | 'norms' | 'parcels' | 'questions' | 'duplicates' | 'notes' | 'feed';
export type PresetKey =
  | 'architektur' | 'ingenieur' | 'it' | 'treuhand' | 'immobilien' | 'handwerk' | 'privat' | 'nur_dateisuche' | 'eigene';

export interface Labels {
  /** "Projekt", or "Mandant" with the preset Treuhand. */
  project: string;
  /** "Projekte", "Mandanten", "Liegenschaften", "Aufträge". */
  projects: string;
  /** "Neues Projekt", "Neuer Mandant", "Neue Liegenschaft" … */
  new_project: string;
}

export interface Features {
  preset: PresetKey;
  content: Record<ContentKey, boolean>;
  areas: Record<AreaKey, boolean>;
  labels: Labels;
  /** False until an admin has picked a preset once (setup step). */
  setup_done: boolean;
}

/** What the server assumes when nothing is saved: the pilot office, everything on except music. */
export const DEFAULT_FEATURES: Features = {
  preset: 'architektur',
  content: { text: true, ocr: true, photos: true, videos: true, plans: true, music: false },
  areas: { projects: true, norms: true, parcels: true, questions: true, duplicates: true, notes: true, feed: true },
  labels: { project: 'Projekt', projects: 'Projekte', new_project: 'Neues Projekt' },
  setup_done: true,
};

/** The switches of the signed-in office. Outside the app (page tests without sign-in) everything is on. */
export function useFeatures(): Features {
  return useOptionalUser()?.features ?? DEFAULT_FEATURES;
}

interface SwitchText {
  key: string;
  label: string;
  help: string;
  /** A small pill after the label: "neu", or "später" for an area that is not built yet. */
  pill?: string;
}

export const CONTENT_TEXT: (SwitchText & { key: ContentKey })[] = [
  { key: 'text', label: 'Text in Dokumenten', help: 'PDF, Word, Excel, PowerPoint, Text' },
  { key: 'ocr', label: 'Texterkennung (OCR)', help: 'Scans und Fotos von Dokumenten. Braucht am meisten Rechenzeit.' },
  { key: 'photos', label: 'Fotos: Datum, Ort, Kamera', help: 'Aus den Bilddaten (EXIF, GPS). Keine Gesichtserkennung.' },
  { key: 'videos', label: 'Videos: Länge, Datum, Ort', help: 'Aus den Videodaten, kein Bildinhalt' },
  { key: 'plans', label: 'Pläne und 3D (IFC, DXF)', help: 'Plankopf, Massstab, Bauteile' },
  { key: 'music', label: 'Musik und Hörbücher', help: 'Titel, Album, Interpret', pill: 'neu' },
];

export function areaText(labels: Labels): (SwitchText & { key: AreaKey })[] {
  return [
    { key: 'projects', label: labels.projects, help: `${labels.project}seiten, Suche pro ${labels.project}` },
    { key: 'norms', label: 'Normen und Gesetze', help: 'Normenregister, Änderungsmeldungen, Baurecht der Kantone' },
    { key: 'parcels', label: 'Grundstücke und Gebäude', help: 'Suche nach Adresse, Parzelle, E-GRID, EGID; keine Eigentümerdaten', pill: 'neu' },
    { key: 'questions', label: 'Fragen (KI)', help: 'Antworten mit Quellen in der Suche. Anbieter unter System › KI-Antworten.', pill: 'neu' },
    { key: 'duplicates', label: 'Doppelte Dateien', help: 'Unter System' },
    { key: 'notes', label: 'Notizen und Markierungen', help: 'Team-Notizen an Dateien', pill: 'später' },
    { key: 'feed', label: `Neu in meinen ${dative(labels.projects)}`, help: 'Start-Feed und Benachrichtigungen', pill: 'später' },
  ];
}

/** German dative plural: "Projekte" -> "Projekten", "Aufträge" -> "Aufträgen", "Mandanten" stays. */
export function dative(plural: string): string {
  return plural.endsWith('n') ? plural : `${plural}n`;
}

export interface PresetText {
  key: PresetKey;
  title: string;
  /** One line under the title. */
  help: string;
  /** What the preset switches on, as small pills in the setup step. */
  chips: string[];
}

export const PRESET_TEXT: PresetText[] = [
  { key: 'architektur', title: 'Architekturbüro', help: 'Alles an: Normen, Projekte, Pläne, 3D', chips: ['Normenregister', 'Pläne und 3D', 'Fotos', 'OCR'] },
  { key: 'ingenieur', title: 'Ingenieurbüro', help: 'Statik, HLKSE, Bauphysik', chips: ['Normenregister', 'IFC/DXF', 'OCR'] },
  { key: 'it', title: 'IT und Technik', help: 'Verträge, Lizenzen, Doku', chips: ['Dokumente', 'OCR', 'Doppelte'] },
  { key: 'treuhand', title: 'Treuhand und Verwaltung', help: 'Mandanten statt Projekte', chips: ['Mandanten', 'OCR', 'Doppelte'] },
  { key: 'immobilien', title: 'Immobilien', help: 'Liegenschaften statt Projekte', chips: ['Liegenschaften', 'Pläne', 'Fotos'] },
  { key: 'handwerk', title: 'Handwerk und Holzbau', help: 'Aufträge, Ausmass, Zertifikate', chips: ['Aufträge', 'Pläne', 'Fotos'] },
  { key: 'privat', title: 'Privat / Heim-NAS', help: 'Nur Dateien, Fotos, Musik und Doppelte', chips: ['Fotos', 'Videos', 'Musik', 'Doppelte'] },
  { key: 'nur_dateisuche', title: 'Nur Dateisuche', help: 'Suche und Dateiansicht, sonst nichts', chips: ['Suche', 'Dateiansicht', 'OCR'] },
  { key: 'eigene', title: 'Eigene', help: 'Was du unten einstellst', chips: [] },
];

export const presetTitle = (key: PresetKey) => PRESET_TEXT.find((p) => p.key === key)?.title ?? key;
