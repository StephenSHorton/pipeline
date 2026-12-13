import { useEffect, useState } from "react";
import { backend } from "../../app/backend";
import { PsxViewport } from "../../kit/psx-viewport/PsxViewport";
import { LIGHT_START, statusLine, type ViewMode } from "../../kit/psx-viewport/view";
import type { Light } from "../../kit/viewport-toolbar/tools";
import { Page, State } from "../State";

const CASES: { name: string; mode: ViewMode; light: Light; wire?: boolean; note: string }[] = [
  { name: "Lit, noon sun", mode: "lit", light: "noon", note: "Warm key from high up, sky and ground fill." },
  { name: "Lit, lantern", mode: "lit", light: "lantern", note: "A warm point lamp low at the side." },
  { name: "Lit, overcast", mode: "lit", light: "overcast", note: "Mostly sky light, a weak key." },
  { name: "Wireframe", mode: "lit", light: "noon", wire: true, note: "Mesh lines in accent over the lit model." },
  { name: "Albedo map", mode: "albedo", light: "noon", note: "Base colour, unlit." },
  { name: "Roughness map", mode: "roughness", light: "noon", note: "Green channel of metallicRoughness, as stored." },
  { name: "Normal map", mode: "normal", light: "noon", note: "Tangent-space normal texture, as stored." },
  { name: "AO map", mode: "ao", light: "noon", note: "Red channel of the occlusion texture." },
];

export function PsxViewportLab() {
  const [glb, setGlb] = useState<ArrayBuffer | null>(null);
  const [tex, setTex] = useState<number | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    backend()
      .assetState()
      .then((s) => {
        if (!s.model) throw new Error(`${s.name} has no finished model (out/${s.stem}.glb) yet`);
        return backend().readFile(s.model.rel);
      })
      .then(setGlb)
      .catch((e) => setErr(String(e?.message ?? e)));
  }, []);
  return (
    <Page
      title="PSX viewport"
      intro="three.js render of the open asset's GLB: every texture nearest with no mipmaps, drawn at half resolution and scaled up pixelated. Needs the dev bridge with an asset open; nothing here is a sample."
    >
      {err && (
        <State name="No asset" note={err} wide>
          <span />
        </State>
      )}
      {CASES.map((c) => (
        <State key={c.name} name={c.name} note={`${c.note} ${statusLine(tex, c.mode, c.light, !!c.wire)}`}>
          <div className="lab-viewport">
            <PsxViewport
              glb={glb}
              mode={c.mode}
              wire={!!c.wire}
              light={c.light}
              lightDir={LIGHT_START[c.light]}
              pointer="orbit"
              onLoaded={(i) => setTex(i.textureSize)}
            />
          </div>
        </State>
      ))}
    </Page>
  );
}
