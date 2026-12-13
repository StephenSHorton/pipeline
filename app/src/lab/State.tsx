import type { ReactNode } from "react";

/** One cell on a lab page: a state's name, a note, and the part in that state. */
export function State({ name, note, children, wide }: { name: string; note?: string; children: ReactNode; wide?: boolean }) {
  return (
    <section className="lab-state" data-wide={wide || undefined}>
      <h3 className="section-label">{name}</h3>
      {note && <p className="lab-note">{note}</p>}
      <div className="lab-stage">{children}</div>
    </section>
  );
}

export function Page({ title, intro, children }: { title: string; intro: ReactNode; children: ReactNode }) {
  return (
    <>
      <header className="lab-head">
        <h1>{title}</h1>
        <p>{intro}</p>
      </header>
      <div className="lab-grid">{children}</div>
    </>
  );
}
