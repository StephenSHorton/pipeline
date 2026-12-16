// The licence text, word for word, laid out so it reads. Some licences are plain text files wrapped at 80 columns with
// centred headings (MIT, Apache): those keep their columns, in mono. Others are long paragraphs with a few Markdown
// marks (DINOv3): headings, bold and underline are shown as such instead of as #, ** and <ins>. No word is changed, added or left out;
// the hash accepted is of the file itself. Display only.
import { Fragment } from "react";

/** A text file wrapped by hand: every line short. */
export function isWrapped(text: string): boolean {
  return text.split("\n").every((l) => l.length <= 100);
}

export type Run = { text: string; as: "plain" | "bold" | "italic" | "under" };
export type Line = { heading: boolean; runs: Run[] };

/** Headings (# at the start of a line), **bold**, <ins>underline</ins> and a whole *italic* line; anything else stays as it is written. */
export function licenceLines(text: string): Line[] {
  return text.split("\n").map((raw) => {
    const h = /^#{1,6} (.*)$/.exec(raw);
    const line = h ? h[1]! : raw;
    const it = /^\*([^*]+)\*$/.exec(line);
    if (it) return { heading: !!h, runs: [{ text: it[1]!, as: "italic" }] };
    const runs: Run[] = [];
    let at = 0;
    for (const m of line.matchAll(/\*\*([^*]+)\*\*|<ins>([^<]+)<\/ins>/g)) {
      if (m.index > at) runs.push({ text: line.slice(at, m.index), as: "plain" });
      runs.push(m[1] != null ? { text: m[1], as: "bold" } : { text: m[2]!, as: "under" });
      at = m.index + m[0].length;
    }
    if (at < line.length) runs.push({ text: line.slice(at), as: "plain" });
    return { heading: !!h, runs };
  });
}

export function LicenceBody({ text }: { text: string }) {
  if (isWrapped(text)) return <pre className="lcp-file mono">{text}</pre>;
  return (
    <pre>
      {licenceLines(text).map((l, i) => {
        const runs = l.runs.map((r, k) => (r.as === "bold" ? <strong key={k}>{r.text}</strong> : r.as === "italic" ? <em key={k}>{r.text}</em> : r.as === "under" ? <u key={k}>{r.text}</u> : r.text));
        return (
          <Fragment key={i}>
            {i > 0 && "\n"}
            {l.heading ? <strong className="lcp-h">{runs}</strong> : runs}
          </Fragment>
        );
      })}
    </pre>
  );
}
