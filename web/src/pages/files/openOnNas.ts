/**
 * "Open on the NAS" differs per system. macOS opens smb:// links in the Finder. Windows browsers refuse to open
 * network paths from a web page, so there we copy the Explorer path (\\nas\Projekte\...) to paste into Explorer.
 * Elsewhere (Linux, phones) only "Pfad kopieren" is offered.
 */
export type Os = 'mac' | 'windows' | 'other';

export function detectOs(nav: Pick<Navigator, 'userAgent' | 'platform'> & { userAgentData?: { platform?: string } } = navigator): Os {
  const p = `${nav.userAgentData?.platform ?? ''} ${nav.platform ?? ''} ${nav.userAgent ?? ''}`.toLowerCase();
  if (p.includes('win')) return 'windows';
  if (p.includes('mac') && !/iphone|ipad|ipod/.test(p)) return 'mac';
  return 'other';
}

/** smb://nas/Projekte/2401%20Muster/a.pdf -> \\nas\Projekte\2401 Muster\a.pdf; null for anything that isn't smb://. */
export function toUncPath(openUrl: string | null): string | null {
  const m = /^smb:\/\/(.+)$/i.exec(openUrl ?? '');
  if (!m) return null;
  const parts = m[1].split('/').filter(Boolean).map((s) => {
    try {
      return decodeURIComponent(s);
    } catch {
      return s;
    }
  });
  return '\\\\' + parts.join('\\');
}

export interface OpenAction {
  /** Text of the main button, or null when there is none on this system. */
  label: string | null;
  /** Link the button opens (macOS), else the button copies `copy`. */
  href: string | null;
  /** What "copy" puts on the clipboard. */
  copy: string;
  /** Shown after copying. */
  copied: string;
}

export function openAction(os: Os, openUrl: string | null, path: string): OpenAction {
  if (os === 'windows') {
    const unc = toUncPath(openUrl);
    if (unc) return { label: 'Pfad für Explorer kopieren', href: null, copy: unc, copied: 'Kopiert: im Explorer in die Adresszeile einfügen' };
  }
  if (os === 'mac' && openUrl) return { label: 'Im Finder öffnen', href: openUrl, copy: openUrl, copied: 'Kopiert' };
  return { label: null, href: null, copy: openUrl ?? path, copied: 'Kopiert' };
}

/** What "Pfad kopieren" puts on the clipboard on this system: \\nas\... on Windows, else the smb:// address or the path. */
export function nasCopyText(openUrl: string | null, fallback: string, os: Os = detectOs()): string {
  return openAction(os, openUrl, fallback).copy;
}

/** The smb:// link for "Im Finder öffnen", only on a Mac (Windows and other systems can't open it from a page). */
export function finderHref(openUrl: string | null, os: Os = detectOs()): string | null {
  return os === 'mac' && openUrl ? openUrl : null;
}
