/**
 * The 3D view for IFC models: web-ifc (That Open Company, MPL-2.0) reads the model in the browser, three.js (MIT)
 * draws it. Drag to orbit, right-drag to pan, scroll to zoom, click an element to see its properties.
 *
 * Search inside the file marks the elements whose name, type or property values contain the search words
 * (e.g. a room "Kundenzone" or a wall with FireRating "EI 30"), and up and down step through them like in a PDF.
 * Rooms (IfcSpace) are drawn see-through so the walls around them stay visible.
 */
import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from 'react';
import type * as THREE from 'three';
import { loadIfcTools } from './ifctools';

export interface IfcProperty {
  name: string;
  value: string;
}

export interface IfcElementInfo {
  id: number;
  /** IFC class, e.g. "IfcWall". */
  type: string;
  name: string | null;
  longName: string | null;
  /** Property and quantity sets, e.g. Pset_WallCommon -> FireRating: EI 30. */
  sets: { name: string; props: IfcProperty[] }[];
}

export interface IfcViewerHandle {
  /** Mark the elements that match these words and jump to the first. [] clears the marks. */
  find(terms: string[]): void;
  next(): void;
  previous(): void;
  /** Show the whole model again. */
  fit(): void;
}

export interface IfcViewerProps {
  url: string;
  initialTerms?: string[];
  onSelect?: (info: IfcElementInfo | null) => void;
  onMatches?: (current: number, total: number) => void;
  onLoaded?: (elements: number) => void;
}

const COLORS = { base: 0xd9d9de, space: 0x9fb4cf, hit: 0x8fb3e3, current: 0x2d5a3d, selected: 0x1f3a5f, background: 0xececef };

interface Element {
  id: number;
  type: string;
  meshes: THREE.Mesh[];
  /** Lower-case name, type and property values, for search. */
  text: string;
  isSpace: boolean;
}

export const IfcViewer = forwardRef<IfcViewerHandle, IfcViewerProps>(function IfcViewer(
  { url, initialTerms, onSelect, onMatches, onLoaded },
  ref,
) {
  const hostRef = useRef<HTMLDivElement>(null);
  const [status, setStatus] = useState<string | null>('Modell wird geladen …');
  const cb = useRef({ onSelect, onMatches, onLoaded });
  cb.current = { onSelect, onMatches, onLoaded };
  // Set once the model is loaded; the handle calls into it.
  const api = useRef<IfcViewerHandle | null>(null);
  const pendingTerms = useRef<string[]>(initialTerms ?? []);

  useEffect(() => {
    let disposed = false;
    let cleanup = () => {};
    (async () => {
      const { THREE: T, OrbitControls, WebIFC, wasmUrl } = await loadIfcTools();
      const host = hostRef.current;
      if (disposed || !host) return;

      // ── Read the model ────────────────────────────────────────────────
      let data: ArrayBuffer;
      try {
        const res = await fetch(url, { credentials: 'same-origin' });
        if (!res.ok) throw new Error(String(res.status));
        data = await res.arrayBuffer();
      } catch {
        if (!disposed) setStatus('Das Modell konnte nicht geladen werden. Lade die Datei herunter oder öffne sie im Finder.');
        return;
      }
      const ifc = new WebIFC.IfcAPI();
      await ifc.Init(() => wasmUrl, true);
      if (disposed) return;
      const model = ifc.OpenModel(new Uint8Array(data), { COORDINATE_TO_ORIGIN: true });

      const scene = new T.Scene();
      scene.background = new T.Color(COLORS.background);
      scene.add(new T.HemisphereLight(0xffffff, 0x9a9aa3, 2.2));
      const sun = new T.DirectionalLight(0xffffff, 1.4);
      sun.position.set(30, 60, 40);
      scene.add(sun);

      const elements = new Map<number, Element>();
      const spaceType = WebIFC.IFCSPACE;
      const addMesh = (mesh: import('web-ifc').FlatMesh) => {
        const id = mesh.expressID;
        const typeCode = ifc.GetLineType(model, id);
        const isSpace = typeCode === spaceType;
        let el = elements.get(id);
        if (!el) {
          el = { id, type: ifc.GetNameFromTypeCode(typeCode), meshes: [], text: '', isSpace };
          elements.set(id, el);
        }
        for (let i = 0; i < mesh.geometries.size(); i++) {
          const placed = mesh.geometries.get(i);
          if (placed.geomType !== 0) continue; // triangles only
          const geo = ifc.GetGeometry(model, placed.geometryExpressID);
          const verts = ifc.GetVertexArray(geo.GetVertexData(), geo.GetVertexDataSize());
          const index = ifc.GetIndexArray(geo.GetIndexData(), geo.GetIndexDataSize());
          (geo as { delete?: () => void }).delete?.();
          // web-ifc packs position and normal per vertex: x y z nx ny nz.
          const buf = new T.InterleavedBuffer(new Float32Array(verts), 6);
          const g = new T.BufferGeometry();
          g.setAttribute('position', new T.InterleavedBufferAttribute(buf, 3, 0));
          g.setAttribute('normal', new T.InterleavedBufferAttribute(buf, 3, 3));
          g.setIndex(new T.BufferAttribute(new Uint32Array(index), 1));
          const m = new T.Mesh(g, baseMaterial(T, el, placed.hasColor ? placed.color : null));
          m.matrixAutoUpdate = false;
          m.matrix.fromArray(placed.flatTransformation);
          m.matrixWorldNeedsUpdate = true; // three.js only copies matrix to matrixWorld when told
          m.userData.elementId = id;
          m.userData.baseMaterial = m.material;
          el.meshes.push(m);
          scene.add(m);
        }
        (mesh as { delete?: () => void }).delete?.();
      };
      ifc.StreamAllMeshes(model, addMesh);
      // IfcSpace (rooms) is left out of StreamAllMeshes by default; rooms are what people search for, so add them.
      ifc.StreamAllMeshesWithTypes(model, [spaceType], addMesh);

      // Search text per element: name, long name, type, description, then property values (one pass over the
      // property relations, so it stays fast for large models).
      for (const el of elements.values()) {
        const line = ifc.GetLine(model, el.id);
        el.text = [el.type, str(line?.Name), str(line?.LongName), str(line?.ObjectType), str(line?.Description), str(line?.Tag)]
          .filter(Boolean).join(' ').toLowerCase();
      }
      const rels = ifc.GetLineIDsWithType(model, WebIFC.IFCRELDEFINESBYPROPERTIES);
      for (let i = 0; i < rels.size(); i++) {
        const rel = ifc.GetLine(model, rels.get(i));
        const related: { value: number }[] = rel?.RelatedObjects ?? [];
        const targets = related.map((r) => elements.get(r.value)).filter(Boolean) as Element[];
        if (!targets.length) continue;
        const def = ifc.GetLine(model, rel.RelatingPropertyDefinition?.value, true);
        const words = setValues(def).join(' ').toLowerCase();
        for (const t of targets) t.text += ' ' + words;
      }

      // ── Camera, controls, rendering on demand ─────────────────────────
      const renderer = new T.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
      renderer.setPixelRatio(window.devicePixelRatio);
      host.appendChild(renderer.domElement);
      const camera = new T.PerspectiveCamera(45, 1, 0.05, 5000);
      const controls = new OrbitControls(camera, renderer.domElement);
      controls.enableDamping = false;
      const render = () => renderer.render(scene, camera);
      controls.addEventListener('change', render);

      const resize = () => {
        const w = host.clientWidth || 600;
        const h = host.clientHeight || 400;
        renderer.setSize(w, h);
        camera.aspect = w / h;
        camera.updateProjectionMatrix();
        render();
      };
      const observer = new ResizeObserver(resize);
      observer.observe(host);

      let modelSize = 1;
      const frame = (meshes: THREE.Mesh[], minSize = 0) => {
        const box = new T.Box3();
        for (const m of meshes) {
          m.geometry.computeBoundingBox();
          box.union(m.geometry.boundingBox!.clone().applyMatrix4(m.matrix));
        }
        if (box.isEmpty()) return;
        const centre = box.getCenter(new T.Vector3());
        const size = Math.max(box.getSize(new T.Vector3()).length(), minSize, 1);
        // Distance so the box fits the narrower of the two view angles, from above at an angle.
        const fov = Math.min(camera.fov, (2 * Math.atan(Math.tan((camera.fov * Math.PI) / 360) * camera.aspect) * 180) / Math.PI);
        const distance = size / 2 / Math.tan((fov * Math.PI) / 360) * 1.1;
        camera.position.copy(centre).add(new T.Vector3(0.9, 0.8, 1.1).normalize().multiplyScalar(distance));
        camera.near = size / 1000;
        camera.far = size * 100;
        camera.updateProjectionMatrix();
        controls.target.copy(centre);
        controls.update();
        render();
      };
      const all = [...elements.values()].flatMap((e) => e.meshes);
      resize();
      frame(all);
      {
        const b = new T.Box3();
        for (const m of all) b.union(m.geometry.boundingBox!.clone().applyMatrix4(m.matrix));
        modelSize = b.isEmpty() ? 1 : b.getSize(new T.Vector3()).length();
      }

      // ── Marks: search hits, the current hit and the selected element ──
      let matches: Element[] = [];
      let current = -1;
      let selected: Element | null = null;
      const paint = () => {
        const hitIds = new Set(matches.map((e) => e.id));
        // While there are hits, everything else turns see-through, so hits inside the building stay visible.
        const ghost = matches.length > 0;
        for (const el of elements.values()) {
          let mat: THREE.Material | null = ghost ? ghostMaterial(T) : null;
          if (selected?.id === el.id) mat = flat(T, COLORS.selected, el.isSpace);
          else if (current >= 0 && matches[current]?.id === el.id) mat = flat(T, COLORS.current, el.isSpace);
          else if (hitIds.has(el.id)) mat = flat(T, COLORS.hit, el.isSpace);
          for (const m of el.meshes) m.material = mat ?? m.userData.baseMaterial;
        }
        render();
        cb.current.onMatches?.(matches.length ? current + 1 : 0, matches.length);
      };
      const goTo = (i: number) => {
        if (!matches.length) return;
        current = (i + matches.length) % matches.length;
        paint();
        // Show the hit with some of the building around it, not from inside a wall.
        frame(matches[current].meshes, modelSize * 0.5);
      };

      const select = async (el: Element | null) => {
        selected = el;
        paint();
        if (!el) {
          cb.current.onSelect?.(null);
          return;
        }
        const line = ifc.GetLine(model, el.id);
        const sets = await ifc.properties.getPropertySets(model, el.id, true).catch(() => []);
        cb.current.onSelect?.({
          id: el.id, type: el.type, name: str(line?.Name), longName: str(line?.LongName),
          sets: (sets ?? []).map((s: IfcLine) => ({ name: str(s?.Name) ?? 'Eigenschaften', props: setProps(s) }))
            .filter((s: { props: IfcProperty[] }) => s.props.length),
        });
      };

      // Click (not drag) to select.
      const ray = new T.Raycaster();
      let down: { x: number; y: number } | null = null;
      const onDown = (e: PointerEvent) => {
        down = { x: e.clientX, y: e.clientY };
      };
      const onUp = (e: PointerEvent) => {
        if (!down || Math.hypot(e.clientX - down.x, e.clientY - down.y) > 4) return;
        const r = renderer.domElement.getBoundingClientRect();
        ray.setFromCamera(new T.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1), camera);
        const hits = ray.intersectObjects(all, false);
        // Prefer a solid element over a see-through room in front of it.
        const hit = hits.find((h) => !elements.get(h.object.userData.elementId)?.isSpace) ?? hits[0];
        void select(hit ? elements.get(hit.object.userData.elementId) ?? null : null);
      };
      renderer.domElement.addEventListener('pointerdown', onDown);
      renderer.domElement.addEventListener('pointerup', onUp);

      api.current = {
        find(terms: string[]) {
          const words = terms.map((t) => t.toLowerCase()).filter((t) => t.length >= 2);
          matches = words.length ? [...elements.values()].filter((e) => words.some((w) => e.text.includes(w))) : [];
          current = -1;
          if (matches.length) goTo(0);
          else {
            paint();
            frame(all);
          }
        },
        next: () => goTo(current + 1),
        previous: () => goTo(current - 1),
        fit: () => frame(all),
      };
      setStatus(elements.size ? null : 'Dieses Modell enthält keine Geometrie. Die gelesenen Angaben stehen in der Textansicht.');
      cb.current.onLoaded?.(elements.size);
      if (pendingTerms.current.length) api.current.find(pendingTerms.current);

      cleanup = () => {
        observer.disconnect();
        controls.dispose();
        renderer.domElement.removeEventListener('pointerdown', onDown);
        renderer.domElement.removeEventListener('pointerup', onUp);
        for (const m of all) m.geometry.dispose();
        renderer.dispose();
        renderer.domElement.remove();
        ifc.CloseModel(model);
      };
    })();
    return () => {
      disposed = true;
      api.current = null;
      cleanup();
    };
  }, [url]);

  useImperativeHandle(ref, () => ({
    find(terms: string[]) {
      pendingTerms.current = terms;
      api.current?.find(terms);
    },
    next: () => api.current?.next(),
    previous: () => api.current?.previous(),
    fit: () => api.current?.fit(),
  }), []);

  return (
    <div className="model-stage">
      {status && <div className="pdf-message">{status}</div>}
      <div ref={hostRef} className="model-canvas" aria-label="3D-Ansicht des Modells" />
      <div className="model-help">Ziehen: drehen · Rechts ziehen: verschieben · Scrollen: zoomen · Klick: Element anzeigen</div>
    </div>
  );
});

// ── Helpers for web-ifc's line objects ({value: …} wrappers) ────────────

type IfcLine = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

function str(v: unknown): string | null {
  if (v === null || v === undefined) return null;
  if (typeof v === 'object' && 'value' in (v as IfcLine)) return str((v as IfcLine).value);
  const s = String(v).trim();
  return s ? s : null;
}

/** Property or quantity value as text: "EI 30", "29.6", "ja". */
function propValue(p: IfcLine): string | null {
  const v = p?.NominalValue ?? p?.AreaValue ?? p?.LengthValue ?? p?.VolumeValue ?? p?.CountValue ?? p?.WeightValue;
  const s = str(v);
  if (s === 'T') return 'ja';
  if (s === 'F') return 'nein';
  return s;
}

function setProps(set: IfcLine): IfcProperty[] {
  const items: IfcLine[] = set?.HasProperties ?? set?.Quantities ?? [];
  return items
    .map((p) => ({ name: str(p?.Name) ?? '', value: propValue(p) ?? '' }))
    .filter((p) => p.name && p.value);
}

function setValues(set: IfcLine): string[] {
  return [str(set?.Name) ?? '', ...setProps(set).flatMap((p) => [p.name, p.value])];
}

function baseMaterial(T: typeof THREE, el: Element, color: { x: number; y: number; z: number; w: number } | null): THREE.Material {
  if (el.isSpace) return flat(T, COLORS.space, true);
  const c = color ? new T.Color(color.x, color.y, color.z) : new T.Color(COLORS.base);
  return new T.MeshLambertMaterial({ color: c, transparent: !!color && color.w < 1, opacity: color ? color.w : 1, side: T.DoubleSide });
}

let ghostCache: THREE.Material | null = null;
function ghostMaterial(T: typeof THREE): THREE.Material {
  ghostCache ??= new T.MeshLambertMaterial({ color: COLORS.base, transparent: true, opacity: 0.18, depthWrite: false, side: T.DoubleSide });
  return ghostCache;
}

const materialCache = new Map<string, THREE.Material>();
function flat(T: typeof THREE, color: number, seeThrough: boolean): THREE.Material {
  const key = `${color}:${seeThrough}`;
  let m = materialCache.get(key);
  if (!m) {
    m = new T.MeshLambertMaterial({ color, transparent: seeThrough, opacity: seeThrough ? 0.35 : 1, depthWrite: !seeThrough, side: T.DoubleSide });
    materialCache.set(key, m);
  }
  return m;
}
