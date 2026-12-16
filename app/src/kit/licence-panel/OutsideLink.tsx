// A link to a licence's source page. In a browser it is a plain link to a new tab. The app window opens no second
// window (Tauri denies it unless asked), so a plain link would do nothing there: `onOpen` asks the core to open the page
// in the person's own browser instead.
import { ExternalLink } from "lucide-react";
import { type ReactNode, useState } from "react";
import "./licence-panel.css";

export function OutsideLink({ url, onOpen, children }: { url: string; onOpen?: (() => Promise<unknown>) | null; children: ReactNode }) {
  const [bad, setBad] = useState(false);
  return (
    <a
      href={url}
      target="_blank"
      rel="noreferrer"
      className="lcp-link"
      title={url}
      onClick={
        onOpen
          ? (e) => {
              e.preventDefault();
              onOpen().then(
                () => setBad(false),
                () => setBad(true),
              );
            }
          : undefined
      }
    >
      {children}
      {bad && " (could not be opened)"}
      <ExternalLink size={12} strokeWidth={2} aria-label="opens in your browser" />
    </a>
  );
}
