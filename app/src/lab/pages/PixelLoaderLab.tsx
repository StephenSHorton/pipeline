import { PixelGrid, PixelLoader } from "../../kit/pixel-loader/PixelLoader";
import { Page, State } from "../State";

export function PixelLoaderLab() {
  return (
    <Page
      title="Generating state"
      intro="bencho pixel-loader (square). The 6 x 6 grid is display-only (named in docs/kit.md); the percentage and bar are a UI SDK Progress. Numbers here are samples."
    >
      <State name="Running" note="With a percentage.">
        <PixelLoader value={37} />
      </State>
      <State name="Starting" note="Percentage not known yet (indeterminate).">
        <PixelLoader value={null} doing="Loading the generator" />
      </State>
      <State name="Done" note="100 %.">
        <PixelLoader value={100} doing="Source mesh ready" />
      </State>
      <State name="Paused" note="The grid holds still.">
        <PixelLoader value={62} paused doing="Paused" />
      </State>
      <State name="Grid alone" note="role=status, labelled Generating source mesh.">
        <PixelGrid />
      </State>
    </Page>
  );
}
