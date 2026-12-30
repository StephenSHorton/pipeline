// The UI kit lab: one page per part showing every state (docs/kit.md, "Lab page").
// Plain hash routes so any shell can host it; open /#/budget-slider etc.
import { type ComponentType, useEffect, useState } from "react";
import { BudgetSliderLab } from "./pages/BudgetSliderLab";
import { ButtonsLab } from "./pages/ButtonsLab";
import { LightRowsLab } from "./pages/LightRowsLab";
import { ReadoutsLab } from "./pages/ReadoutsLab";
import { RunLogLab } from "./pages/RunLogLab";
import { SetRailLab } from "./pages/SetRailLab";
import { DitherLab } from "./pages/DitherLab";
import { ImageCompareLab } from "./pages/ImageCompareLab";
import { MapChipsLab } from "./pages/MapChipsLab";
import { PixelLoaderLab } from "./pages/PixelLoaderLab";
import { PresentationWindowLab } from "./pages/PresentationWindowLab";
import { PresentationLab } from "./pages/PresentationLab";
import { PsxViewportLab } from "./pages/PsxViewportLab";
import { StagePickerLab } from "./pages/StagePickerLab";
import { ViewportToolbarLab } from "./pages/ViewportToolbarLab";
import { TwinViewLab } from "./pages/TwinViewLab";
import { ViewControlsLab } from "./pages/ViewControlsLab";
import { VersionsColumnLab } from "./pages/VersionsColumnLab";
import { DecisionBarLab } from "./pages/DecisionBarLab";
import { StartMakeLab } from "./pages/StartMakeLab";
import { ChangeLineLab } from "./pages/ChangeLineLab";
import { MessageLineLab } from "./pages/MessageLineLab";
import { TopBarLab } from "./pages/TopBarLab";
import { StepLineLab } from "./pages/StepLineLab";
import { HeightLab } from "./pages/HeightLab";
import { LineupLab } from "./pages/LineupLab";
import { LightTableLab } from "./pages/LightTableLab";
import { ModelListLab } from "./pages/ModelListLab";
import { SoftScrollLab } from "./pages/SoftScrollLab";
import { LicencePanelLab } from "./pages/LicencePanelLab";
import { AgreementsLab } from "./pages/AgreementsLab";
import { SettingsLab } from "./pages/SettingsLab";
import { ThisMacLab } from "./pages/ThisMacLab";
import { SizePickerLab } from "./pages/SizePickerLab";
import { MakeLineLab } from "./pages/MakeLineLab";
import { TroubleLab } from "./pages/TroubleLab";
import { SheetTileLab } from "./pages/SheetTileLab";
import { DrawFourLab } from "./pages/DrawFourLab";
import { PickDrawingLab } from "./pages/PickDrawingLab";
import "./lab.css";

export const PAGES: { id: string; name: string; block: string; Page: ComponentType }[] = [
  { id: "dither", name: "Dither tokens", block: "tokens", Page: DitherLab },
  { id: "stage-picker", name: "Six-stage picker", block: "jelly-tabs", Page: StagePickerLab },
  { id: "budget-slider", name: "Triangle budget", block: "budget-slider", Page: BudgetSliderLab },
  { id: "image-compare", name: "Reference vs render", block: "image-compare", Page: ImageCompareLab },
  { id: "map-chips", name: "Bake map chips", block: "filter-chips", Page: MapChipsLab },
  { id: "pixel-loader", name: "Generating state", block: "pixel-loader", Page: PixelLoaderLab },
  { id: "viewport-toolbar", name: "Viewport tools", block: "toolbar", Page: ViewportToolbarLab },
  { id: "buttons", name: "Buttons and choices", block: "hand-rolled", Page: ButtonsLab },
  { id: "readouts", name: "Readouts", block: "hand-rolled", Page: ReadoutsLab },
  { id: "set-rail", name: "Set rail", block: "collapsing-sidebar", Page: SetRailLab },
  { id: "run-log", name: "Run log", block: "agent-run", Page: RunLogLab },
  { id: "light-rows", name: "Judge light rows", block: "hand-rolled", Page: LightRowsLab },
  { id: "psx-viewport", name: "PSX viewport", block: "hand-rolled (three.js)", Page: PsxViewportLab },
  { id: "twin-view", name: "Twin view", block: "hand-rolled (three.js)", Page: TwinViewLab },
  { id: "view-controls", name: "View controls", block: "scrubber (ref)", Page: ViewControlsLab },
  { id: "versions-column", name: "Versions column", block: "hand-rolled", Page: VersionsColumnLab },
  { id: "decision-bar", name: "Decision bar", block: "hand-rolled", Page: DecisionBarLab },
  { id: "start-make", name: "Start screen", block: "ai-chat-input (ref)", Page: StartMakeLab },
  { id: "top-bar", name: "Top bar", block: "upload-dropzone (ref)", Page: TopBarLab },
  { id: "message-line", name: "Message line", block: "hand-rolled", Page: MessageLineLab },
  { id: "change-line", name: "What changed", block: "hand-rolled", Page: ChangeLineLab },
  { id: "size-picker", name: "Texture size picker", block: "hand-rolled", Page: SizePickerLab },
  { id: "step-line", name: "Step line", block: "hand-rolled", Page: StepLineLab },
  { id: "make-line", name: "Makes in line", block: "hand-rolled", Page: MakeLineLab },
  { id: "trouble", name: "What went wrong", block: "hand-rolled", Page: TroubleLab },
  { id: "height", name: "Real height", block: "hand-rolled", Page: HeightLab },
  { id: "lineup", name: "Lineup", block: "hand-rolled (three.js)", Page: LineupLab },
  { id: "presentation", name: "Presentation", block: "hand-rolled (three.js)", Page: PresentationLab },
  { id: "presentation-window", name: "Presentation, whole window", block: "all of the above", Page: PresentationWindowLab },
  { id: "light-table", name: "Light table, together", block: "all of the above", Page: LightTableLab },
  { id: "sheet-tile", name: "Generating, with the drawing", block: "image-gen (ref)", Page: SheetTileLab },
  { id: "draw-four", name: "Draw 4, I'll pick", block: "hand-rolled", Page: DrawFourLab },
  { id: "pick-drawing", name: "Drawings to pick from", block: "hand-rolled", Page: PickDrawingLab },
  { id: "model-list", name: "Models list", block: "hand-rolled", Page: ModelListLab },
  { id: "soft-scroll", name: "Soft scroll", block: "hand-rolled", Page: SoftScrollLab },
  { id: "licence-panel", name: "Licence panel", block: "hand-rolled", Page: LicencePanelLab },
  { id: "agreements", name: "Agreements", block: "hand-rolled", Page: AgreementsLab },
  { id: "settings-models", name: "Settings, Models", block: "all of the above", Page: SettingsLab },
  { id: "this-mac", name: "This Mac", block: "hand-rolled", Page: ThisMacLab },
];

/** The page, and what a page takes after a second slash (`#/presentation-window/twelve`). */
const route = () => window.location.hash.replace(/^#\/?/, "").split("/", 1)[0] || PAGES[0]!.id;

export function Lab() {
  const [id, setId] = useState(route);
  useEffect(() => {
    const on = () => setId(route());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  const page = PAGES.find((p) => p.id === id) ?? PAGES[0]!;
  return (
    <div className="lab">
      <nav className="lab-nav" aria-label="Lab pages">
        <div className="lab-brand">
          <span className="lab-logo" aria-hidden="true" />
          Pipeline <span className="mono lab-brand-sub">UI kit lab</span>
        </div>
        <ul>
          {PAGES.map((p) => (
            <li key={p.id}>
              <a href={`#/${p.id}`} aria-current={p.id === page.id ? "page" : undefined}>
                {p.name}
                <span className="mono">{p.block}</span>
              </a>
            </li>
          ))}
        </ul>
      </nav>
      <main className="lab-main">
        <page.Page key={page.id} />
      </main>
    </div>
  );
}
