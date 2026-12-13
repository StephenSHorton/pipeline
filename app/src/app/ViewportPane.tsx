// The Workbench viewport (docs/design-ui.md, "Workbench" > Viewport): deep floor with the 16px grid, the mono
// status top left, the triangle count top right, the render tile in the middle with crop marks (the PSX preview,
// the reference picture on Concept, or the image compare), the 72px dithered band and the floating toolbar.
import { type RefObject, useEffect, useLayoutEffect, useRef, useState } from "react";
import { ImageCompare } from "../kit/image-compare/ImageCompare";
import { PsxViewport, type ViewportHandle, type ViewportInfo } from "../kit/psx-viewport/PsxViewport";
import { type LightDir, statusLine, triLabel, type ViewMode } from "../kit/psx-viewport/view";
import { ViewportToolbar } from "../kit/viewport-toolbar/ViewportToolbar";
import { LIGHTS, type ViewState, type Tool, type Light } from "../kit/viewport-toolbar/tools";

type Props = {
  glb: ArrayBuffer | null;
  /** Concept shows the reference picture instead of a model. */
  picture: { url: string; size: [number, number] | null } | null;
  reference: string | null;
  loading: string | null;
  missing: string | null;
  mode: ViewMode;
  view: ViewState;
  lightDir: LightDir;
  onLightDirChange: (d: LightDir) => void;
  onToolChange: (t: Tool) => void;
  onLightPick: (l: Light) => void;
  onFlyoutOpenChange: (o: boolean) => void;
  frameKey: number;
  camera: { az: number; el: number };
  info: ViewportInfo | null;
  onInfo: (i: ViewportInfo | null) => void;
  vpRef: RefObject<ViewportHandle | null>;
};

function useSize(ref: RefObject<HTMLElement | null>) {
  const [s, setS] = useState({ w: 0, h: 0 });
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setS({ w: el.clientWidth, h: el.clientHeight }));
    ro.observe(el);
    setS({ w: el.clientWidth, h: el.clientHeight });
    return () => ro.disconnect();
  }, [ref]);
  return s;
}

export function ViewportPane(p: Props) {
  const box = useRef<HTMLDivElement>(null);
  const { w, h } = useSize(box);
  // the tile: a square that leaves room for the status line, the band and the toolbar
  const tile = Math.max(200, Math.min(w - 96, h - 170));
  const comparing = p.view.tool === "compare" && !!p.reference && !p.picture;
  const [shot, setShot] = useState<string | null>(null);
  const [compareAt, setCompareAt] = useState(50);
  const [picLoaded, setPicLoaded] = useState(false);
  useEffect(() => setPicLoaded(false), [p.picture?.url]);
  const lightName = LIGHTS.find((l) => l.value === p.view.light)!.label;

  // the compare's render: the preview's own frame, taken again whenever what it shows changes
  useEffect(() => {
    if (!comparing || !p.info) {
      setShot(null);
      return;
    }
    const id = requestAnimationFrame(() => setShot(p.vpRef.current?.snapshot() ?? null));
    return () => cancelAnimationFrame(id);
  }, [comparing, p.info, p.view.light, p.lightDir.az, p.lightDir.el, p.mode, p.camera.az, p.camera.el, tile, p.vpRef]);

  const status = p.picture
    ? `REFERENCE PICTURE · ${p.picture.size ? `${p.picture.size[0]} PX` : "?"} · NOT A RENDER`
    : statusLine(p.info?.textureSize ?? null, p.mode, p.view.light, p.view.tool === "wire");
  const pointer = p.view.tool === "light" ? "light" : p.view.tool === "compare" ? "none" : "orbit";

  // for headless shots: the frame is drawn and nothing is still loading
  const ready = !p.loading && (p.picture ? picLoaded : p.missing ? true : comparing ? !!shot : !!p.info);

  return (
    <section className="wb-viewport" ref={box} aria-label="Viewport" data-shot-ready={ready || undefined}>
      <p className="wb-vp-status mono" aria-live="polite">
        {status}
        {p.view.tool === "light" && !p.picture ? ` · AZ ${p.lightDir.az}° EL ${p.lightDir.el}°` : ""}
      </p>
      <p className="wb-vp-tris mono">{p.picture ? "" : triLabel(p.info?.triangles ?? null)}</p>
      <div className="wb-tile" style={{ width: tile, height: tile }}>
        <i className="wb-crop wb-crop-tl" aria-hidden="true" />
        <i className="wb-crop wb-crop-tr" aria-hidden="true" />
        <i className="wb-crop wb-crop-bl" aria-hidden="true" />
        <i className="wb-crop wb-crop-br" aria-hidden="true" />
        {p.picture ? (
          <img className="wb-picture" src={p.picture.url} alt="The asset's reference picture" onLoad={() => setPicLoaded(true)} />
        ) : (
          <div className="wb-render" data-hidden={comparing || undefined}>
            <PsxViewport
              ref={p.vpRef}
              glb={p.glb}
              mode={p.mode}
              wire={p.view.tool === "wire"}
              light={p.view.light}
              lightDir={p.lightDir}
              onLightDirChange={p.onLightDirChange}
              pointer={pointer}
              frameKey={p.frameKey}
              view={p.camera}
              onLoaded={p.onInfo}
              label={`PSX preview, ${lightName}`}
            />
          </div>
        )}
        {comparing && shot && (
          <div className="wb-compare">
            <ImageCompare
              reference={p.reference!}
              render={shot}
              size={tile}
              value={compareAt}
              onValueChange={setCompareAt}
              referenceTag="Reference · photo"
              renderTag={`PSX render · ${lightName}`}
            />
          </div>
        )}
        {(p.loading || p.missing) && !p.picture && (
          <p className="wb-vp-note mono" role="status">
            {p.missing ?? p.loading}
          </p>
        )}
      </div>
      <div className="wb-band" aria-hidden="true" />
      <div className="wb-toolbar">
        <ViewportToolbar
          tool={p.view.tool}
          light={p.view.light}
          flyoutOpen={p.view.flyoutOpen}
          onToolChange={p.onToolChange}
          onLightPick={p.onLightPick}
          onFlyoutOpenChange={p.onFlyoutOpenChange}
          disabled={!!p.picture}
        />
      </div>
    </section>
  );
}
