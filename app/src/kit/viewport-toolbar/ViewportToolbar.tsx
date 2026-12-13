// Floating viewport tools. Look and the "remembers its last choice" light slot: bencho `toolbar` (canvas
// toolbar), rebuilt from docs/design-ui.md (the bencho source is Bencho Pro and is not copied here).
// Behaviour: UI SDK Toolbar (one tab stop, arrow keys), Toggle (aria-pressed) for each tool, and Menu with
// a radio group for the lights flyout (open/close, focus return, Escape, outside press). The flyout is not
// modal: a press on another tool closes it and still reaches that tool.
import { Menu, MenuContent, MenuRadioGroup, MenuRadioItem, MenuTrigger } from "@ui-sdk/react/menu";
import { Toggle } from "@ui-sdk/react/toggle";
import { Toolbar, ToolbarButton, ToolbarSeparator } from "@ui-sdk/react/toolbar";
import { Cloud, Columns2, Lamp, Orbit, Scan, Sun, Box } from "lucide-react";
import type { ComponentType } from "react";
import { type Light, LIGHTS, type Tool } from "./tools";
import "./viewport-toolbar.css";

const LIGHT_ICON: Record<Light, ComponentType<{ size?: number; strokeWidth?: number }>> = {
  noon: Sun,
  lantern: Lamp,
  overcast: Cloud,
};

type Props = {
  tool: Tool;
  light: Light;
  flyoutOpen: boolean;
  onToolChange: (t: Tool) => void;
  onLightPick: (l: Light) => void;
  onFlyoutOpenChange: (open: boolean) => void;
  disabled?: boolean;
  /** Lab only: force a visual state per tool ("hover", "focus", "pressed"). */
  force?: Partial<Record<Tool | "notch", string>>;
};

export function ViewportToolbar({ tool, light, flyoutOpen, onToolChange, onLightPick, onFlyoutOpenChange, disabled, force }: Props) {
  const LightIcon = LIGHT_ICON[light];
  const btn = (t: Tool, label: string, Icon: ComponentType<{ size?: number; strokeWidth?: number }>) => (
    <Toggle
      className="vtb-tool"
      aria-label={label}
      pressed={tool === t}
      disabled={disabled}
      data-force={force?.[t]}
      onPressedChange={(pressed, details) => {
        // one tool is always active: pressing the active tool again does nothing
        if (!pressed) {
          details.cancel();
          return;
        }
        onToolChange(t);
      }}
    >
      <Icon size={18} strokeWidth={2} />
    </Toggle>
  );

  return (
    <Toolbar className="vtb" aria-label="Viewport tools" data-disabled={disabled || undefined}>
      {btn("orbit", "Orbit", Orbit)}
      {btn("frame", "Frame asset", Scan)}
      {btn("wire", "Wireframe", Box)}
      <span className="vtb-slot">
        {btn("light", `Light: ${LIGHTS.find((l) => l.value === light)!.label}`, LightIcon)}
        <Menu open={flyoutOpen} onOpenChange={(o) => onFlyoutOpenChange(o)} modal={false}>
          <ToolbarButton
            render={<MenuTrigger />}
            className="vtb-notch"
            aria-label="More lights"
            disabled={disabled}
            data-force={force?.notch}
            data-on={tool === "light" || undefined}
          />
          <MenuContent className="vtb-flyout" side="top" sideOffset={10}>
            <MenuRadioGroup value={light} onValueChange={(v) => onLightPick(v as Light)}>
              {LIGHTS.map((l) => {
                const I = LIGHT_ICON[l.value];
                return (
                  <MenuRadioItem key={l.value} value={l.value} closeOnSelect className="vtb-light">
                    <I size={16} strokeWidth={2} />
                    <span>{l.label}</span>
                  </MenuRadioItem>
                );
              })}
            </MenuRadioGroup>
          </MenuContent>
        </Menu>
      </span>
      <ToolbarSeparator className="vtb-split" />
      {btn("compare", "Compare with reference", Columns2)}
    </Toolbar>
  );
}
