import type { ComponentProps } from "react";
import { useRef } from "react";
import type { Version, VersionModel } from "../api/contract";
import { useThumbs } from "../kit/version-thumbs/useThumbs";
import { VersionsColumn } from "../kit/versions-column/VersionsColumn";
import { SAMPLE_GLB } from "./sampleMeshes";

// Which sample model each sample version has: 3 failed and 5 waits, so neither has one; 6 and 10 are copies of 2.
const SAMPLE_MODEL: Record<number, keyof typeof SAMPLE_GLB> = { 1: "lampOld", 2: "lampCut", 4: "lamp", 6: "lampCut", 10: "lampCut" };
const OUTLINE: VersionModel["outline"] = [[-0.3, 0, -0.3], [-0.3, 0, 0.3], [0.3, 0, -0.3], [0.3, 0, 0.3], [0, 1.8, 0], [0.84, 1.5, -0.2], [0.84, 0.88, 0.2]];

const withModel = (v: Version) => {
  const rel = SAMPLE_MODEL[v.n];
  return { ...v, model: rel ? { rel, bytes: SAMPLE_GLB[rel].byteLength, modified: null, outline: OUTLINE } : null };
};
const cache = new WeakMap<Version[], ReturnType<typeof withModel>[]>();

/** The versions column with pictures of the models built in code (sampleMeshes.ts), made the way the app makes them. */
export function SampleColumn(p: Omit<ComponentProps<typeof VersionsColumn>, "thumbs" | "seen">) {
  if (!cache.has(p.versions)) cache.set(p.versions, p.versions.map(withModel));
  const seen = useRef(new Set<number>());
  const thumbs = useThumbs("sample", cache.get(p.versions)!, async (rel) => SAMPLE_GLB[rel as keyof typeof SAMPLE_GLB], seen);
  return <VersionsColumn {...p} thumbs={thumbs} seen={seen} />;
}
