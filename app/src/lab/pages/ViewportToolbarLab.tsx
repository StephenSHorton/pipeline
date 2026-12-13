import { useState } from "react";
import { StagePicker } from "../../kit/stage-picker/StagePicker";
import { ViewportToolbar } from "../../kit/viewport-toolbar/ViewportToolbar";
import { afterStageChange, type Light, pickLight, type Tool, type ViewState, viewportMode } from "../../kit/viewport-toolbar/tools";
import { Page, State } from "../State";

function Fixed(props: { tool: Tool; light?: Light; open?: boolean; disabled?: boolean; force?: Partial<Record<Tool | "notch", string>> }) {
  return (
    <ViewportToolbar
      tool={props.tool}
      light={props.light ?? "noon"}
      flyoutOpen={props.open ?? false}
      onToolChange={() => {}}
      onLightPick={() => {}}
      onFlyoutOpenChange={() => {}}
      disabled={props.disabled}
      force={props.force}
    />
  );
}

export function ViewportToolbarLab() {
  const [stage, setStage] = useState("reduce");
  const [s, setS] = useState<ViewState>({ tool: "orbit", light: "noon", flyoutOpen: false });
  const inJudge = stage === "judge";
  return (
    <Page
      title="Viewport tools"
      intro="bencho toolbar (canvas toolbar) on UI SDK Toolbar + Toggle, with a Menu for the lights. One tab stop; arrows move between tools. The light button remembers the last light; its corner notch opens the flyout."
    >
      <State name="Live, with the stage picker" note={`Status: ${viewportMode(s)} · tool ${s.tool}. Entering Judge turns Compare on; leaving it turns Orbit on.`} wide>
        <div style={{ display: "grid", gap: 14 }}>
          <StagePicker
            value={stage}
            showBlurb={false}
            onValueChange={(to) => {
              setS((old) => afterStageChange(old, stage, to));
              setStage(to);
            }}
          />
          <ViewportToolbar
            tool={s.tool}
            light={s.light}
            flyoutOpen={s.flyoutOpen}
            onToolChange={(tool) => setS((o) => ({ ...o, tool }))}
            onLightPick={(l) => setS((o) => pickLight(o, l, inJudge))}
            onFlyoutOpenChange={(open) => setS((o) => ({ ...o, flyoutOpen: open }))}
          />
        </div>
      </State>
      <State name="Rest" note="Orbit active.">
        <Fixed tool="orbit" />
      </State>
      <State name="Hover" note="Pointer over Wireframe.">
        <Fixed tool="orbit" force={{ wire: "hover" }} />
      </State>
      <State name="Focus" note="Keyboard focus on Frame asset.">
        <Fixed tool="orbit" force={{ frame: "focus" }} />
      </State>
      <State name="Pressed" note="Compare held down.">
        <Fixed tool="orbit" force={{ compare: "pressed" }} />
      </State>
      <State name="Light active, lantern remembered">
        <Fixed tool="light" light="lantern" />
      </State>
      <State name="Compare active (Judge)">
        <Fixed tool="compare" light="overcast" />
      </State>
      <State name="Lights flyout open" note="Opened from the corner notch; the picked light in accent on raised.">
        <div style={{ paddingTop: 120 }}>
          <Fixed tool="light" light="lantern" open />
        </div>
      </State>
      <State name="Notch focus">
        <Fixed tool="orbit" force={{ notch: "focus" }} />
      </State>
      <State name="Disabled">
        <Fixed tool="wire" disabled />
      </State>
    </Page>
  );
}
