interface UnknownRecord { [key: string]: unknown }

export interface SavedSurfaceQuestion extends UnknownRecord {
  id: string;
  status: string;
  options: UnknownRecord;
}

export interface SavedQuestionAsset {
  asset_id: string;
  original_name?: string;
  calibrated?: boolean;
  source_kind?: string;
}

interface QuestionPhoto {
  id: string;
  revision: number;
}

interface ProjectSelector {
  value: string;
}

interface SavedQuestionDependencies {
  document: Document;
  section(): HTMLElement;
  host(): HTMLElement;
  translate(key: string, values?: Record<string, string | number>): string;
  bindText(node: Element, render: () => string): void;
  bindAttribute(node: Element, name: string, render: () => string): void;
  translatedOption(render: () => string, value: string): HTMLOptionElement;
  localizedError(render: () => string): Error;
  questionPrompt(question: SavedSurfaceQuestion): string;
  questionReason(question: SavedSurfaceQuestion): string;
  activeProjectId(): string | undefined;
  projectRevision(): number | undefined;
  updateRevision(revision: unknown): void;
  projectSelector(): ProjectSelector | null;
  api(path: string, method: "POST", body: unknown): Promise<unknown>;
  fetchPhoto(url: string, init: RequestInit): Promise<Response>;
  openProject(id: string, options: { reload: true }): Promise<unknown>;
  run(action: () => Promise<void>): void;
  clearNbvOverlay(): void;
  setNbvOverlay(hint: unknown): void;
  formatNbvGuidance?(hint: unknown): string | undefined;
}

function isRecord(value: unknown): value is UnknownRecord {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function parseSavedSurfaceQuestions(value: unknown): SavedSurfaceQuestion[] {
  if (!Array.isArray(value)) throw new TypeError("Saved questions endpoint must return a list.");
  return value.map((item, index) => {
    if (!isRecord(item) || typeof item["id"] !== "string" || item["id"].length === 0 ||
      typeof item["status"] !== "string") {
      throw new TypeError(`Invalid saved question at index ${index}.`);
    }
    const rawOptions = item["options"];
    if (rawOptions !== undefined && rawOptions !== null && !isRecord(rawOptions)) {
      throw new TypeError(`Invalid saved question options at index ${index}.`);
    }
    const options = isRecord(rawOptions) ? rawOptions : {};
    if (options["field"] !== undefined && typeof options["field"] !== "string") {
      throw new TypeError(`Invalid saved question field at index ${index}.`);
    }
    if (options["accepted_input_kind"] !== undefined && typeof options["accepted_input_kind"] !== "string") {
      throw new TypeError(`Invalid saved question input kind at index ${index}.`);
    }
    return { ...item, id: item["id"], status: item["status"], options };
  }).filter(question => question.status === "PENDING" &&
    (question.options["field"] === "surface_topology" || Boolean(question.options["accepted_input_kind"])));
}

function parseQuestionAssets(value: unknown[]): SavedQuestionAsset[] {
  return value.map((item, index) => {
    if (!isRecord(item) || typeof item["asset_id"] !== "string" || item["asset_id"].length === 0) {
      throw new TypeError(`Invalid saved scan at index ${index}.`);
    }
    const originalName = item["original_name"];
    const sourceKind = item["source_kind"];
    const calibrated = item["calibrated"];
    if (originalName !== undefined && originalName !== null && typeof originalName !== "string") {
      throw new TypeError(`Invalid saved scan name at index ${index}.`);
    }
    if (sourceKind !== undefined && sourceKind !== null && typeof sourceKind !== "string") {
      throw new TypeError(`Invalid saved scan kind at index ${index}.`);
    }
    if (calibrated !== undefined && calibrated !== null && typeof calibrated !== "boolean") {
      throw new TypeError(`Invalid saved scan calibration at index ${index}.`);
    }
    return {
      asset_id: item["asset_id"],
      ...(typeof originalName === "string" ? { original_name: originalName } : {}),
      ...(typeof sourceKind === "string" ? { source_kind: sourceKind } : {}),
      ...(typeof calibrated === "boolean" ? { calibrated } : {}),
    };
  });
}

function parseQuestionPhoto(value: unknown): QuestionPhoto {
  if (!isRecord(value)) throw new TypeError("Invalid uploaded photo response.");
  const rawId = value["id"];
  const id = typeof rawId === "string" && rawId.length > 0 ? rawId : value["photo_id"];
  const revision = value["revision"];
  if (typeof id !== "string" || id.length === 0 || typeof revision !== "number" || !Number.isSafeInteger(revision)) {
    throw new TypeError("Invalid uploaded photo response.");
  }
  return { id, revision };
}

function errorMessage(error: unknown): string {
  if (error instanceof Error) return error.message;
  return isRecord(error) && typeof error["message"] === "string" ? error["message"] : String(error);
}

function errorCode(error: unknown): string | undefined {
  if (!isRecord(error)) return undefined;
  const data = error["data"];
  if (!isRecord(data)) return undefined;
  const detail = data["detail"];
  if (!isRecord(detail)) return undefined;
  return typeof detail["code"] === "string" ? detail["code"] : undefined;
}

export function createSavedSurfaceQuestionRenderer(deps: SavedQuestionDependencies) {
  return (questionsValue: unknown, assetsValue: unknown, projectId: string): void => {
    const section = deps.section();
    const host = deps.host();
    const questions = parseSavedSurfaceQuestions(questionsValue);
    if (!Array.isArray(assetsValue)) throw new TypeError("Saved assets endpoint must return a list.");
    const assets = parseQuestionAssets(assetsValue);
    host.replaceChildren();
    section.hidden = questions.length === 0;
    if (questions.length === 0) deps.clearNbvOverlay();

    for (const question of questions) {
      const options = question.options;
      const kind = options["accepted_input_kind"];
      if (typeof kind === "string" && kind.length > 0) {
        const form = deps.document.createElement("form");
        form.className = "wizard-card";
        const prompt = deps.document.createElement("p");
        prompt.className = "warning";
        deps.bindText(prompt, () => deps.questionPrompt(question));
        form.append(prompt);

        if (options["why"]) {
          const why = deps.document.createElement("p");
          why.className = "muted";
          deps.bindText(why, () => deps.translate("app.renderSavedSurfaceQuestions.reason", { p1: deps.questionReason(question) }));
          form.append(why);
        }
        const gainValue = options["expected_gain"] || options["expected_reduction"];
        if (gainValue) {
          const gain = deps.document.createElement("p");
          gain.className = "muted";
          deps.bindText(gain, () => deps.translate("app.renderSavedSurfaceQuestions.expected.information.gain", { p1: Number(gainValue).toFixed(2) }));
          form.append(gain);
        }
        const capturePoseHint = options["capture_pose_hint"];
        if (capturePoseHint) {
          const guidance = deps.formatNbvGuidance?.(capturePoseHint);
          if (guidance) {
            const info = deps.document.createElement("p");
            info.className = "muted";
            deps.bindText(info, () => deps.formatNbvGuidance?.(capturePoseHint) ?? "");
            form.append(info);
          }
          deps.setNbvOverlay(capturePoseHint);
        }

        const inputContainer = deps.document.createElement("div");
        inputContainer.className = "wizard-typed-input";
        let getAnswer: (() => unknown | Promise<unknown>) | null = null;
        if (kind === "PHOTO" || kind === "PHOTO_PAIR") {
          const fileInput = deps.document.createElement("input");
          fileInput.type = "file";
          fileInput.accept = "image/*";
          fileInput.required = true;
          fileInput.multiple = kind === "PHOTO_PAIR";
          deps.bindAttribute(fileInput, "aria-label", () => deps.translate(kind === "PHOTO_PAIR"
            ? "app.renderSavedSurfaceQuestions.upload.two.reference.photos"
            : "app.renderSavedSurfaceQuestions.upload.a.reference.photo"));
          const label = deps.document.createElement("label");
          deps.bindText(label, () => deps.translate(kind === "PHOTO_PAIR"
            ? "app.renderSavedSurfaceQuestions.select.two.photos" : "copy.choose.a.photo"));
          label.append(fileInput);
          inputContainer.append(label);
          getAnswer = async () => {
            const files = fileInput.files;
            if (!files || files.length === 0) throw deps.localizedError(() => deps.translate("copy.choose.a.photo.file"));
            if (kind === "PHOTO_PAIR" && files.length !== 2) {
              throw deps.localizedError(() => deps.translate("app.renderSavedSurfaceQuestions.select.exactly.two.photos"));
            }
            let currentRevision = deps.projectRevision();
            const ids: string[] = [];
            for (const file of files) {
              const response = await deps.fetchPhoto(
                `/api/v1/projects/${encodeURIComponent(projectId)}/photos?expected_revision=${encodeURIComponent(currentRevision ?? 0)}&name=${encodeURIComponent(file.name)}`,
                { method: "POST", headers: { "Content-Type": file.type || "image/jpeg" }, body: file },
              );
              if (!response.ok) throw deps.localizedError(() => deps.translate("app.renderSavedSurfaceQuestions.photo.upload.failed"));
              const photo = parseQuestionPhoto(await response.json());
              ids.push(photo.id);
              currentRevision = photo.revision;
              if (deps.activeProjectId() === projectId) deps.updateRevision(currentRevision);
            }
            return kind === "PHOTO_PAIR" ? { photo_ids: ids } : { photo_id: ids[0] };
          };
        } else if (kind === "DIMENSION") {
          const dimensionInput = deps.document.createElement("input");
          dimensionInput.type = "number";
          dimensionInput.step = "any";
          dimensionInput.min = "0.001";
          dimensionInput.required = true;
          deps.bindAttribute(dimensionInput, "placeholder", () => deps.translate("app.renderSavedSurfaceQuestions.dimension.in.mm"));
          deps.bindAttribute(dimensionInput, "aria-label", () => deps.translate("app.renderSavedSurfaceQuestions.critical.dimension.in.mm"));
          const targetInput = deps.document.createElement("input");
          targetInput.type = "text";
          targetInput.value = "extent_mm";
          deps.bindAttribute(targetInput, "placeholder", () => deps.translate("app.renderSavedSurfaceQuestions.dimension.target"));
          deps.bindAttribute(targetInput, "aria-label", () => deps.translate("app.renderSavedSurfaceQuestions.dimension.name"));
          const label = deps.document.createElement("label");
          deps.bindText(label, () => deps.translate("app.renderSavedSurfaceQuestions.dimension.in.mm.8a16bb"));
          label.append(dimensionInput, targetInput);
          inputContainer.append(label);
          getAnswer = () => ({ mm: Number(dimensionInput.value), target: targetInput.value.trim() || "extent_mm" });
        } else if (kind === "MARKER" || kind === "KNOWN_SCALE" || kind === "CALIBRATION") {
          const scaleInput = deps.document.createElement("input");
          scaleInput.type = "number";
          scaleInput.step = "any";
          scaleInput.min = "0.0001";
          scaleInput.required = true;
          scaleInput.value = "1.0";
          deps.bindAttribute(scaleInput, "placeholder", () => deps.translate("app.renderSavedSurfaceQuestions.scale.mm.unit"));
          deps.bindAttribute(scaleInput, "aria-label", () => deps.translate("app.renderSavedSurfaceQuestions.scale"));
          const referenceInput = deps.document.createElement("input");
          referenceInput.type = "text";
          referenceInput.required = true;
          referenceInput.value = "cmm_bar_01";
          deps.bindAttribute(referenceInput, "placeholder", () => deps.translate("copy.reference.gauge.id"));
          deps.bindAttribute(referenceInput, "aria-label", () => deps.translate("copy.reference.id"));
          const label = deps.document.createElement("label");
          deps.bindText(label, () => deps.translate("app.renderSavedSurfaceQuestions.scale.033752"));
          label.append(scaleInput, referenceInput);
          inputContainer.append(label);
          getAnswer = () => ({ scale: Number(scaleInput.value), reference_id: referenceInput.value.trim(), units: "mm" });
        } else if (kind === "FERRET_SCAN" || kind === "FERRET_PATCH" || kind === "QUEST_VIEW") {
          const assetSelect = deps.document.createElement("select");
          deps.bindAttribute(assetSelect, "aria-label", () => deps.translate("app.renderSavedSurfaceQuestions.additional.scan"));
          for (const asset of assets.filter(item => item.source_kind === "SCAN")) {
            assetSelect.add(deps.translatedOption(() => asset.original_name || asset.asset_id, asset.asset_id));
          }
          inputContainer.append(assetSelect);
          getAnswer = () => ({ asset_id: assetSelect.value });
        }

        form.append(inputContainer);
        const status = deps.document.createElement("p");
        status.className = "muted";
        status.setAttribute("role", "status");
        form.append(status);
        const submit = deps.document.createElement("button");
        submit.type = "submit";
        deps.bindText(submit, () => deps.translate("app.renderSavedSurfaceQuestions.submit.answer.and.continue"));
        form.append(submit);
        form.addEventListener("submit", event => {
          event.preventDefault();
          submit.disabled = true;
          deps.bindText(status, () => deps.translate("app.renderSavedSurfaceQuestions.processing.your.answer"));
          deps.run(async () => {
            try {
              const answer = await (getAnswer ? getAnswer() : { action: "CONFIRM" });
              const revision = deps.projectRevision();
              await deps.api(`/questions/${encodeURIComponent(question.id)}/resolve`, "POST", {
                answer: JSON.stringify(answer), expected_revision: revision === undefined ? null : Number(revision),
              });
              deps.bindText(status, () => deps.translate("app.renderSavedSurfaceQuestions.answer.submitted.processing.continues"));
              deps.clearNbvOverlay();
              if (deps.projectSelector()?.value === projectId) void deps.openProject(projectId, { reload: true });
            } catch (error) {
              deps.bindText(status, () => deps.translate("copy.error", { p1: errorMessage(error) }));
              submit.disabled = false;
            }
          });
        });

        if (options["can_skip"]) {
          const skip = deps.document.createElement("button");
          skip.type = "button";
          deps.bindText(skip, () => deps.translate("app.renderSavedSurfaceQuestions.skip.and.continue"));
          skip.addEventListener("click", () => {
            skip.disabled = true;
            deps.bindText(status, () => deps.translate("app.renderSavedSurfaceQuestions.skipping.the.question"));
            deps.run(async () => {
              try {
                const revision = deps.projectRevision();
                await deps.api(`/questions/${encodeURIComponent(question.id)}/resolve`, "POST", {
                  answer: JSON.stringify({ action: "SKIP" }), expected_revision: revision === undefined ? null : Number(revision),
                });
                deps.bindText(status, () => deps.translate("app.renderSavedSurfaceQuestions.question.skipped"));
                deps.clearNbvOverlay();
                if (deps.projectSelector()?.value === projectId) void deps.openProject(projectId, { reload: true });
              } catch {
                deps.bindText(status, () => deps.translate("app.renderSavedSurfaceQuestions.the.question.could.not.be.skipped"));
                skip.disabled = false;
              }
            });
          });
          form.append(skip);
        }
        host.append(form);
        continue;
      }

      const form = deps.document.createElement("form");
      form.className = "wizard-card";
      const prompt = deps.document.createElement("p");
      prompt.className = "warning";
      deps.bindText(prompt, () => deps.questionPrompt(question));
      form.append(prompt);
      const intent = deps.document.createElement("select");
      deps.bindAttribute(intent, "aria-label", () => deps.translate("app.renderSavedSurfaceQuestions.how.to.answer.a.surface.question"));
      const intents = [
        ["KNOWN_DIMENSION", "app.renderSavedSurfaceQuestions.i.know.a.dimension"],
        ["INTENTIONAL_OPEN_BOUNDARY", "app.renderSavedSurfaceQuestions.leave.this.area.open"],
        ["ADD_SCAN", "app.renderSavedSurfaceQuestions.add.another.aligned.scan"],
      ] as const;
      for (const [value, key] of intents) intent.add(deps.translatedOption(() => deps.translate(key), value));
      form.append(intent);
      const dimension = deps.document.createElement("div");
      const feature = deps.document.createElement("select");
      deps.bindAttribute(feature, "aria-label", () => deps.translate("app.renderSavedSurfaceQuestions.known.dimension"));
      feature.add(deps.translatedOption(() => deps.translate("app.renderSavedSurfaceQuestions.thickness"), "THICKNESS"));
      feature.add(deps.translatedOption(() => deps.translate("app.renderSavedSurfaceQuestions.hole.diameter"), "HOLE_DIAMETER"));
      const value = deps.document.createElement("input");
      value.type = "number";
      value.min = "0";
      value.step = "any";
      value.required = true;
      deps.bindAttribute(value, "aria-label", () => deps.translate("app.renderSavedSurfaceQuestions.dimension.in.mm"));
      const dimensionLabel = deps.document.createElement("label");
      deps.bindText(dimensionLabel, () => deps.translate("app.renderSavedSurfaceQuestions.dimension.in.mm.1bcce2"));
      dimensionLabel.append(value);
      dimension.append(feature, dimensionLabel);
      form.append(dimension);
      const boundary = deps.document.createElement("textarea");
      boundary.required = true;
      boundary.maxLength = 500;
      deps.bindAttribute(boundary, "placeholder", () => deps.translate("app.renderSavedSurfaceQuestions.describe.the.boundary.or.surface.that.should.remain"));
      deps.bindAttribute(boundary, "aria-label", () => deps.translate("app.renderSavedSurfaceQuestions.open.boundary.description"));
      form.append(boundary);
      const assetSelect = deps.document.createElement("select");
      deps.bindAttribute(assetSelect, "aria-label", () => deps.translate("app.renderSavedSurfaceQuestions.calibrated.scan"));
      assetSelect.add(deps.translatedOption(() => deps.translate("ui.option.choose.a.scan"), ""));
      for (const asset of assets.filter(item => item.calibrated && item.source_kind === "SCAN")) {
        assetSelect.add(deps.translatedOption(() => asset.original_name ?? asset.asset_id, asset.asset_id));
      }
      form.append(assetSelect);
      const status = deps.document.createElement("p");
      status.className = "muted";
      status.setAttribute("role", "status");
      form.append(status);
      const submit = deps.document.createElement("button");
      submit.type = "submit";
      deps.bindText(submit, () => deps.translate("app.renderSavedSurfaceQuestions.save.answer.and.continue"));
      form.append(submit);
      const updateFields = (): void => {
        dimension.hidden = intent.value !== "KNOWN_DIMENSION";
        boundary.hidden = intent.value !== "INTENTIONAL_OPEN_BOUNDARY";
        assetSelect.hidden = intent.value !== "ADD_SCAN";
        value.required = intent.value === "KNOWN_DIMENSION";
        boundary.required = intent.value === "INTENTIONAL_OPEN_BOUNDARY";
        assetSelect.required = intent.value === "ADD_SCAN";
      };
      intent.addEventListener("change", updateFields);
      updateFields();
      form.addEventListener("submit", event => {
        event.preventDefault();
        const answer = intent.value === "KNOWN_DIMENSION"
          ? { intent: intent.value, feature: feature.value, value_mm: Number(value.value) }
          : intent.value === "ADD_SCAN" ? { intent: intent.value, asset_id: assetSelect.value }
            : { intent: intent.value, details: boundary.value.trim() };
        submit.disabled = true;
        deps.bindText(status, () => deps.translate("app.renderSavedSurfaceQuestions.checking.your.answer"));
        deps.run(async () => {
          try {
            await deps.api(`/questions/${encodeURIComponent(question.id)}/resolve`, "POST", { answer: JSON.stringify(answer) });
            deps.bindText(status, () => deps.translate("app.renderSavedSurfaceQuestions.answer.saved.processing.can.continue.with.the.same"));
            if (deps.projectSelector()?.value === projectId) void deps.openProject(projectId, { reload: true });
          } catch (error) {
            const messages: Record<string, string> = {
              INVALID_SURFACE_ANSWER: "app.renderSavedSurfaceQuestions.enter.a.valid.answer",
              SOURCE_CHANGED: "app.renderSavedSurfaceQuestions.the.source.scan.changed.the.question.remains.open",
              WORKFLOW_NOT_WAITING: "app.renderSavedSurfaceQuestions.this.workflow.is.no.longer.waiting.for.the",
              WORKFLOW_BINDING_INVALID: "app.renderSavedSurfaceQuestions.the.question.could.not.be.safely.linked.to",
              REGISTRATION_REQUIRED: "app.renderSavedSurfaceQuestions.select.a.calibrated.confirmed.alignment.containing.the.existing",
              REGISTRATION_INVALID: "app.renderSavedSurfaceQuestions.scan.registration.could.not.be.verified",
            };
            const key = errorCode(error);
            deps.bindText(status, () => deps.translate(key ? messages[key] ?? "app.renderSavedSurfaceQuestions.the.answer.could.not.be.saved.the.question" : "app.renderSavedSurfaceQuestions.the.answer.could.not.be.saved.the.question"));
            submit.disabled = false;
          }
        });
      });
      host.append(form);
    }
  };
}
