// The Make field's state, held by the app so the start screen and the top bar show the same one (docs/design-ui.md,
// "Start" and "Top bar"). A file held in the field is what Make sends; typed words come back when it is taken out.
import { dropKind } from "../words";

export type MakeField = {
  words: string;
  onWordsChange: (s: string) => void;
  /** A picked or dropped file waiting for Make. */
  file: { name: string } | null;
  onRemoveFile: () => void;
  /** Open the Mac's file picker. */
  onPick: () => unknown;
  /** A file is being dragged over the window. */
  dragging?: boolean;
  /** The texture size the new asset is made with (D28). */
  size: number;
  onSizeChange: (px: number) => void;
  /** "Draw 4, I'll pick" (D74): off for every new asset. */
  four: boolean;
  onFourChange: (on: boolean) => void;
  /** Make. May return a promise: the button waits for it. */
  onMake: () => unknown;
};

/** Four drawings can be made of words and of a picture; a model file is made as it is, with no drawing. */
export const canDraw = (f: Pick<MakeField, "file">) => !f.file || dropKind(f.file.name) === "picture";

export const canStart = (f: Pick<MakeField, "words" | "file">) => !!f.file || !!f.words.trim();
