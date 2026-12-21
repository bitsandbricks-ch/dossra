/**
 * Loads three.js and web-ifc only when an IFC model is opened (together about 1.5 MB with the WebAssembly file).
 * web-ifc runs single-threaded, so the server needs no special headers.
 */
import wasmUrl from 'web-ifc/web-ifc.wasm?url';

let loading: Promise<{
  THREE: typeof import('three');
  OrbitControls: typeof import('three/examples/jsm/controls/OrbitControls.js').OrbitControls;
  WebIFC: typeof import('web-ifc');
  wasmUrl: string;
}> | null = null;

export function loadIfcTools() {
  loading ??= (async () => {
    const [THREE, controls, WebIFC] = await Promise.all([
      import('three'),
      import('three/examples/jsm/controls/OrbitControls.js'),
      import('web-ifc'),
    ]);
    return { THREE, OrbitControls: controls.OrbitControls, WebIFC, wasmUrl };
  })();
  return loading;
}
