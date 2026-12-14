import { useState } from "react";
import { SAMPLE_MODELS, SAMPLE_MODELS_DIR, SAMPLE_PICTURE_NEEDS } from "../../api/samples";
import { ModelList } from "../../kit/model-list/ModelList";
import { Page, State } from "../State";

function Live() {
  const [sel, setSel] = useState("dinov3");
  return (
    <div className="lab-models">
      <ModelList models={SAMPLE_MODELS} selected={sel} onSelect={setSel} need={SAMPLE_PICTURE_NEEDS} modelsDir={SAMPLE_MODELS_DIR} />
      <p className="lab-readout">selected: {sel}</p>
    </div>
  );
}

export function ModelListLab() {
  return (
    <Page
      title="Models list"
      intro="Settings, Models: one row per model in the registry, with what it is for and its state in mono. Arrow keys move, Enter shows that model's licence. Names and purposes are plain words (kit/models/models.ts); every state, size and path here is a sample."
    >
      <State name="Live: every state, a picture make waiting" note="Needs your OK · downloading · needs your OK (files found on this Mac) · ready, found on this Mac · failed · needs your OK again (the licence text changed). The models a refused make needs stand first, under their own heading.">
        <Live />
      </State>
      <State name="Hover and focus forced">
        <div className="lab-models">
          <ModelList models={SAMPLE_MODELS.slice(0, 3)} selected="trellis2" onSelect={() => undefined} modelsDir={SAMPLE_MODELS_DIR} force={{ dinov3: "hover", birefnet: "focus" }} />
        </div>
      </State>
      <State name="All ready">
        <div className="lab-models">
          <ModelList
            models={SAMPLE_MODELS.slice(0, 3).map((m) => ({ ...m, accepted: { model: m.id, licence_sha256: m.licence.sha256, accepted_at: new Date(2026, 11, 13, 16, 2).toISOString() }, accept_valid: true, state: "ready" as const, found_at: `${SAMPLE_MODELS_DIR}/trellis-gguf` }))}
            selected="dinov3"
            onSelect={() => undefined}
            modelsDir={SAMPLE_MODELS_DIR}
          />
        </div>
      </State>
    </Page>
  );
}
