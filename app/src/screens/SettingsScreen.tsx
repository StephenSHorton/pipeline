// Settings (docs/generator.md 9.2): a screen at #/settings opened by the top bar's Settings button, with two sections:
// Models, and under the models list This Mac (the hardware facts, D32). Nothing else without a design pass. Left, the models list; right, the selected model's licence in full and
// its files: download, check, progress (model-event). Licences are accepted before the app opens, all at once (D29),
// never here. Same 10px frame as the light table. No modal, no overlay.
import { useCallback, useEffect, useState } from "react";
import type { AppEvent, HardwareReport, LicenceText, ModelView, VersionsApi } from "../api/contract";
import { LicencePanel } from "../kit/licence-panel/LicencePanel";
import { ModelList } from "../kit/model-list/ModelList";
import { modelFit } from "../kit/this-mac/mac";
import { MacFacts } from "../kit/this-mac/MacFacts";
import { applyModelEvent, firstSelected, modelName, settingsIntro, waitsBehind } from "../kit/models/models";

type Props = {
  api: VersionsApi;
  listen: (cb: (e: AppEvent) => void) => () => void;
  /** Models a refused make waits on (from #/settings?need=...). */
  need: string[];
  /** The model shown (from #/settings?model=...); null: the first needed one still waiting. */
  model: string | null;
  onSelect: (id: string) => void;
  /** The list changed (an install's end): the shell re-counts what waits. */
  onModelsChange?: (models: ModelView[]) => void;
};

export function SettingsScreen({ api: a, listen, need, model, onSelect, onModelsChange }: Props) {
  const [models, setModels] = useState<ModelView[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [modelsDir, setModelsDir] = useState<string | null>(null);
  const [texts, setTexts] = useState<Record<string, LicenceText | { error: string }>>({});
  const [panelError, setPanelError] = useState<string | null>(null);
  // this Mac against what the models need: read again when an install ends (the need and the free space change)
  const [hardware, setHardware] = useState<HardwareReport | null>(null);
  const readHardware = useCallback(() => a.read_hardware().then(setHardware, () => setHardware(null)), [a]);

  const refresh = useCallback(
    () =>
      a
        .list_models()
        .then((m) => {
          setModels(m);
          setError(null);
        })
        .catch((e) => setError(String(e?.message ?? e))),
    [a],
  );

  useEffect(() => {
    void refresh();
    void readHardware();
    a.get_settings()
      .then((s) => setModelsDir((s as { models_dir?: string | null }).models_dir ?? null))
      .catch(() => undefined);
  }, [a, refresh, readHardware]);

  useEffect(
    () =>
      listen((e) => {
        if (e.channel !== "model-event") return;
        setModels((m) => (m ? applyModelEvent(m, e.event) : m));
        // a state change can change more than bytes (found_at): read the list again
        if (e.event.state !== "downloading" && e.event.state !== "checking") {
          void refresh();
          void readHardware();
        }
      }),
    [listen, refresh, readHardware],
  );

  useEffect(() => {
    if (models) onModelsChange?.(models);
  }, [models, onModelsChange]);

  const selected = models ? (model && models.some((m) => m.id === model) ? model : firstSelected(models, need)) : null;
  // pin the first pick in the route, so the panel stays on it when it becomes ready (and does not jump to the next)
  useEffect(() => {
    if (selected && selected !== model) onSelect(selected);
  }, [selected, model, onSelect]);
  const cur = models?.find((m) => m.id === selected) ?? null;

  useEffect(() => {
    setPanelError(null);
    if (!selected || texts[selected]) return;
    let gone = false;
    a.read_licence(selected)
      .then((t) => !gone && setTexts((x) => ({ ...x, [selected]: t })))
      .catch((e) => !gone && setTexts((x) => ({ ...x, [selected]: { error: String(e?.message ?? e) } })));
    return () => {
      gone = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [a, selected]);

  if (error) {
    return (
      <main className="app-empty">
        <p>{error}</p>
      </main>
    );
  }
  if (!models) return <main className="app-empty" aria-busy="true" />;
  const t = selected ? texts[selected] : undefined;
  const licence = t && !("error" in t) ? t : null;
  const licenceError = t && "error" in t ? t.error : null;
  const behind = cur ? waitsBehind(cur, models) : null;

  const guard = (p: Promise<unknown>) =>
    p.then(
      () => refresh(),
      (e) => {
        setPanelError(String(e?.message ?? e));
        return refresh();
      },
    );

  return (
    <main className="stg" aria-label="Settings">
      <div className="stg-left">
        <ModelList models={models} selected={selected} onSelect={onSelect} need={need} modelsDir={modelsDir} />
        {hardware && <MacFacts report={hardware} />}
      </div>
      <p className="stg-intro">{settingsIntro(models, need)}</p>
      {cur ? (
        <LicencePanel
          key={cur.id}
          model={cur}
          licence={licence}
          licenceError={licenceError}
          error={panelError}
          modelsDir={modelsDir}
          waitsFor={behind ? modelName(behind) : null}
          fit={cur.state === "ready" ? [] : modelFit(hardware, cur.id)}
          onOpenPage={a.open_licence_page ? () => a.open_licence_page!(cur.id) : null}
          onInstall={() => {
            setPanelError(null);
            return guard(a.install_models([cur.id]));
          }}
          onCancel={() => guard(a.cancel_install(cur.id))}
        />
      ) : (
        <section className="app-empty">
          <p>No models are listed: stages/models.json is empty.</p>
        </section>
      )}
    </main>
  );
}
