// Lab pages that draw 3D need real model files: they read the open asset's outputs through the dev bridge (never
// from the repo, which holds no models). Which file stands in for which version is a sample choice, said on the page.
import { useEffect, useState } from "react";
import { backend } from "../api/backend";

export type SampleModels = { files: Record<string, ArrayBuffer | null>; error: string | null; asset: string | null };

/** Read `rels` (asset-relative paths such as "out/hen.glb") from the open asset; missing ones come back null. */
export function useSampleModels(rels: string[]): SampleModels {
  const [state, set] = useState<SampleModels>({ files: {}, error: null, asset: null });
  const key = rels.join("|");
  useEffect(() => {
    let gone = false;
    backend()
      .assetState()
      .then(async (s) => {
        const files: Record<string, ArrayBuffer | null> = {};
        // an asset's first make moves out/ to takes/1/ (D20), so an out/ file is looked for there too
        const read = (r: string) => backend().readFile(r).catch(() => (r.startsWith("out/") ? backend().readFile(`takes/1/${r.slice(4)}`) : Promise.reject()));
        for (const r of rels) files[r] = await read(r).catch(() => null);
        if (!gone) set({ files, error: null, asset: s.name });
      })
      .catch((e) => !gone && set({ files: {}, error: `No asset through the dev bridge (${String(e?.message ?? e)}). Start the bridge with --asset to see models here.`, asset: null }));
    return () => {
      gone = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return state;
}

/** A picture of the open asset (its reference photo) as an object URL, or null without a bridge. */
export function useSamplePicture(rel: string): string | null {
  const [url, set] = useState<string | null>(null);
  useEffect(() => {
    let gone = false;
    let made: string | null = null;
    backend()
      .readFile(rel)
      .then((b) => {
        if (gone) return;
        made = URL.createObjectURL(new Blob([b]));
        set(made);
      })
      .catch(() => undefined);
    return () => {
      gone = true;
      if (made) URL.revokeObjectURL(made);
    };
  }, [rel]);
  return url;
}
