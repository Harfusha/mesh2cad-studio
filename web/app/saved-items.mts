import { listPendingMultiscanReviews } from "./multiscan-review.mjs";
import type { ProjectResumeSnapshot } from "./project-resume.mjs";

type UnknownRecord = Record<string, unknown>;

export interface SavedItemsProject {
  id: string;
  revision: number;
}

export interface SavedItemsAsset extends UnknownRecord {
  asset_id: string;
  original_name?: string | null;
  calibrated?: boolean | null;
  source_kind?: string | null;
}

export interface SavedItemsCandidate extends UnknownRecord {
  candidate_id: string;
}

export interface SavedItemsQuestion extends UnknownRecord {
  id: string;
  status: string;
  options?: unknown;
}

export interface SavedItemsSnapshot extends ProjectResumeSnapshot {
  projectId: string;
  assets: SavedItemsAsset[];
  candidates: SavedItemsCandidate[];
  workflows: unknown[];
  questions: SavedItemsQuestion[];
}

interface ProjectSelect {
  value: string;
  options: Iterable<{ value: string }>;
  add(option: HTMLOptionElement): void;
}

interface SavedItemsDependencies {
  currentProject(): SavedItemsProject | null;
  projectSelectionGeneration(): number;
  savedProjectGeneration(): number;
  api(path: string): Promise<unknown>;
  projectSelector(): ProjectSelect | null;
  projectOption(project: SavedItemsProject): HTMLOptionElement;
  renderSavedItems(snapshot: unknown): void;
}

type SavedItemsSelectId = "wizard-model-select" | "wizard-scan-select" | "wizard-cleaning-select" | "wizard-multiscan-select";
type SavedItemsPanelId = "wizard-saved-models" | "wizard-saved-scans" | "wizard-saved-cleaning" | "wizard-saved-multiscan" | "wizard-saved-questions" | "wizard-saved-questions-list";
type SavedItemsButtonId = "wizard-open-model" | "wizard-open-scan" | "wizard-open-cleaning" | "wizard-open-multiscan";

interface SavedItemsRendererDependencies {
  select(id: SavedItemsSelectId): HTMLSelectElement;
  panel(id: SavedItemsPanelId): HTMLElement;
  button(id: SavedItemsButtonId): HTMLButtonElement;
  statusElement(): HTMLElement;
  translate(key: string, values?: Record<string, string | number>): string;
  locale(): string;
  translatedOption(render: () => string, value: string): HTMLOptionElement;
  bindText(node: Element, render: () => string): void;
  currentCandidateId(): string | undefined;
  currentAssetId(): string | undefined;
  savedQuestionsSignature(): string;
  setSavedQuestionsSignature(signature: string): void;
  renderSavedQuestions(questions: SavedItemsQuestion[], assets: SavedItemsAsset[], projectId: string): void;
  setSavedItemsStatus(render: () => string): void;
  renderProjectResume(snapshot: SavedItemsSnapshot): void;
}

function parseList(value: unknown): unknown[] {
  if (!Array.isArray(value)) throw new TypeError("Saved item endpoint must return a list.");
  return value;
}

function parseRecords(value: unknown, label: string): UnknownRecord[] {
  if (!Array.isArray(value)) throw new TypeError(`Saved ${label} endpoint must return a list.`);
  return value.map((item, index) => {
    if (typeof item !== "object" || item === null || Array.isArray(item)) {
      throw new TypeError(`Invalid saved ${label} at index ${index}.`);
    }
    return item as UnknownRecord;
  });
}

function parseSavedItemsSnapshot(value: unknown): SavedItemsSnapshot {
  if (typeof value !== "object" || value === null || Array.isArray(value)) throw new TypeError("Invalid saved-items snapshot.");
  const record = value as UnknownRecord;
  const projectId = record["projectId"];
  if (typeof projectId !== "string" || projectId.length === 0) throw new TypeError("Invalid saved-items project ID.");
  const assets = parseRecords(record["assets"], "assets").map((asset, index): SavedItemsAsset => {
    const assetId = asset["asset_id"];
    if (typeof assetId !== "string" || assetId.length === 0) throw new TypeError(`Invalid saved asset at index ${index}.`);
    const name = asset["original_name"];
    const calibrated = asset["calibrated"];
    const sourceKind = asset["source_kind"];
    if (name !== undefined && name !== null && typeof name !== "string") throw new TypeError(`Invalid saved asset name at index ${index}.`);
    if (calibrated !== undefined && calibrated !== null && typeof calibrated !== "boolean") throw new TypeError(`Invalid saved asset calibration at index ${index}.`);
    if (sourceKind !== undefined && sourceKind !== null && typeof sourceKind !== "string") throw new TypeError(`Invalid saved asset kind at index ${index}.`);
    return {
      ...asset,
      asset_id: assetId,
      ...(name === undefined ? {} : { original_name: name }),
      ...(calibrated === undefined ? {} : { calibrated }),
      ...(sourceKind === undefined ? {} : { source_kind: sourceKind }),
    };
  });
  const candidates = parseRecords(record["candidates"], "candidates").map((candidate, index): SavedItemsCandidate => {
    if (typeof candidate["candidate_id"] !== "string" || candidate["candidate_id"].length === 0) throw new TypeError(`Invalid saved candidate at index ${index}.`);
    return candidate as SavedItemsCandidate;
  });
  const workflows = parseRecords(record["workflows"], "workflows");
  const questions = parseRecords(record["questions"], "questions").map((question, index): SavedItemsQuestion => {
    if (typeof question["id"] !== "string" || question["id"].length === 0 || typeof question["status"] !== "string") {
      throw new TypeError(`Invalid saved question at index ${index}.`);
    }
    const options = question["options"];
    if (options !== undefined && options !== null && (typeof options !== "object" || Array.isArray(options))) {
      throw new TypeError(`Invalid saved question options at index ${index}.`);
    }
    return question as SavedItemsQuestion;
  });
  return { projectId, assets, candidates, workflows, questions };
}

const CLEANING_LABELS: Readonly<Record<string, string>> = {
  MANUAL_FIXTURE_CUT: "app.cleaningHistoryOptions.stand.marking",
  FIXTURE_REMOVAL: "app.cleaningHistoryOptions.stand.from.a.separate.scan",
  MANUAL_FIXTURE_REGION: "app.cleaningHistoryOptions.manual.region.selection",
  STATISTICAL_OUTLIER_REMOVAL: "app.cleaningHistoryOptions.outliers",
  MIRROR_PLANE: "app.cleaningHistoryOptions.mirror",
  MIRROR_CROSS: "app.cleaningHistoryOptions.symmetry.cross",
  ROTATIONAL_AXIS: "app.cleaningHistoryOptions.rotational.symmetry",
};

const CLEANING_REVIEW_STATUSES = new Set(["REVIEW_REQUIRED", "NEEDS_CLARIFICATION", "NEEDS_REVIEW"]);

export interface CleaningHistoryOption { label: string; id: string }

export function cleaningHistoryOptions(value: unknown, translate: (key: string) => string, locale: string): CleaningHistoryOption[] {
  return parseRecords(value, "workflows").flatMap((item, index) => {
    const payloadValue = item["payload"];
    const payload = typeof payloadValue === "object" && payloadValue !== null && !Array.isArray(payloadValue)
      ? payloadValue as UnknownRecord : {};
    const kind = payload["kind"];
    const labelKey = typeof kind === "string" ? CLEANING_LABELS[kind] : undefined;
    const status = item["status"];
    if (!labelKey || payload["candidate_id"] || typeof status !== "string" || !CLEANING_REVIEW_STATUSES.has(status)) return [];
    const id = item["id"];
    if (typeof id !== "string" || id.length === 0) throw new TypeError(`Invalid cleaning workflow at index ${index}.`);
    const updatedAt = item["updated_at"];
    const date = typeof updatedAt === "string" ? new Date(updatedAt) : new Date(Number.NaN);
    const suffix = Number.isNaN(date.getTime()) ? "" : ` · ${date.toLocaleString(locale)}`;
    return [{ label: `${translate(labelKey)}${suffix}`, id }];
  });
}

export interface CleaningHistoryRefreshDependencies {
  projectId(): string | undefined;
  generation(): number;
  requestWorkflows(projectId: string): Promise<unknown>;
  menu(): HTMLSelectElement | null;
  translate(key: string): string;
  locale(): string;
  translatedOption(render: () => string, value: string): HTMLOptionElement;
  report(render: () => string): void;
  missingProjectError(): Error;
}

export function createCleaningHistoryRefreshAction(deps: CleaningHistoryRefreshDependencies): () => Promise<void> {
  return async () => {
    const projectId = deps.projectId();
    if (!projectId) throw deps.missingProjectError();
    const generation = deps.generation();
    const workflows = await deps.requestWorkflows(projectId);
    if (deps.projectId() !== projectId || deps.generation() !== generation) return;

    const menu = deps.menu();
    if (!menu) return;
    menu.replaceChildren(deps.translatedOption(() => deps.translate('app.clearCleaningHistory.choose.a.proposal'), ''));
    for (const item of cleaningHistoryOptions(workflows, deps.translate, deps.locale())) {
      menu.add(deps.translatedOption(() => item.label, item.id));
    }
    deps.report(() => menu.options.length > 1
      ? deps.translate('app.module.choose.an.unfinished.proposal')
      : deps.translate('app.module.this.project.has.no.unfinished.proposals'));
  };
}

export function createSavedItemsRenderer(deps: SavedItemsRendererDependencies): (value: unknown) => void {
  return value => {
    const snapshot = parseSavedItemsSnapshot(value);
    const { assets, candidates, workflows, questions, projectId } = snapshot;
    const preserve = (menu: HTMLSelectElement, previous: string, fallback = ""): void => {
      const values = [...menu.options].map(option => option.value);
      menu.value = previous && values.includes(previous) ? previous : values.includes(fallback) ? fallback : "";
    };

    const models = deps.select("wizard-model-select");
    const previousModel = models.value;
    models.replaceChildren(deps.translatedOption(() => deps.translate("ui.option.choose.a.model"), ""));
    for (const [index, candidate] of candidates.entries()) {
      models.add(deps.translatedOption(() => deps.translate("app.refreshCandidates.proposal", { p1: index + 1 }), candidate.candidate_id));
    }
    preserve(models, previousModel, deps.currentCandidateId() ?? "");

    const scans = deps.select("wizard-scan-select");
    const previousScan = scans.value;
    scans.replaceChildren(deps.translatedOption(() => deps.translate("ui.option.choose.a.scan"), ""));
    for (const asset of assets) scans.add(deps.translatedOption(() => asset.original_name ?? asset.asset_id, asset.asset_id));
    preserve(scans, previousScan, deps.currentAssetId() ?? "");

    const cleanings = deps.select("wizard-cleaning-select");
    const previousCleaning = cleanings.value;
    cleanings.replaceChildren(deps.translatedOption(() => deps.translate("app.module.choose.an.edit"), ""));
    const cleaningOptions = cleaningHistoryOptions(workflows, deps.translate, deps.locale());
    for (const item of cleaningOptions) cleanings.add(deps.translatedOption(() => item.label, item.id));
    preserve(cleanings, previousCleaning);

    const multiscanReviews = listPendingMultiscanReviews(workflows);
    const multiscanMenu = deps.select("wizard-multiscan-select");
    const previousMultiscan = multiscanMenu.value;
    multiscanMenu.replaceChildren(deps.translatedOption(() => deps.translate("app.module.choose.an.alignment"), ""));
    for (const item of multiscanReviews) {
      const sources = (): string => item.sourceNames.length ? item.sourceNames.join(" + ") : deps.translate("app.module.multiple.scans");
      const updated = (): string => {
        const time = Date.parse(item.updatedAt);
        return Number.isFinite(time) ? ` · ${new Date(time).toLocaleString(deps.locale())}` : "";
      };
      multiscanMenu.add(deps.translatedOption(() => `${sources()}${updated()}`, item.id));
    }
    preserve(multiscanMenu, previousMultiscan);

    deps.panel("wizard-saved-models").hidden = candidates.length === 0;
    deps.panel("wizard-saved-scans").hidden = assets.length === 0;
    deps.panel("wizard-saved-cleaning").hidden = cleaningOptions.length === 0;
    deps.panel("wizard-saved-multiscan").hidden = multiscanReviews.length === 0;
    deps.button("wizard-open-model").disabled = models.value.length === 0;
    deps.button("wizard-open-scan").disabled = scans.value.length === 0;
    deps.button("wizard-open-cleaning").disabled = cleanings.value.length === 0;
    deps.button("wizard-open-multiscan").disabled = multiscanMenu.value.length === 0;

    const signature = JSON.stringify([projectId, questions, assets.map(asset => [asset.asset_id, asset.calibrated])]);
    if (signature !== deps.savedQuestionsSignature()) {
      deps.renderSavedQuestions(questions, assets, projectId);
      deps.setSavedQuestionsSignature(signature);
    } else {
      deps.panel("wizard-saved-questions").hidden = deps.panel("wizard-saved-questions-list").childElementCount === 0;
    }
    const pendingQuestionCount = questions.filter(question => question.status === "PENDING").length;
    const renderStatus = (): string => pendingQuestionCount ? deps.translate("app.module.this.project.is.waiting.for.an.answer.about")
      : multiscanReviews.length ? deps.translate("app.module.this.project.has.a.scan.alignment.waiting.for")
        : cleaningOptions.length ? deps.translate("app.module.choose.a.model.scan.or.unfinished.edit")
          : candidates.length ? deps.translate("copy.choose.a.model.to.review")
            : assets.length ? deps.translate("app.module.this.project.has.no.model.yet.continue.with")
              : deps.translate("app.module.this.project.has.no.scan.yet");
    deps.setSavedItemsStatus(renderStatus);
    deps.bindText(deps.statusElement(), renderStatus);
    deps.renderProjectResume(snapshot);
  };
}

export function createSavedItemsRefresher(deps: SavedItemsDependencies): () => Promise<void> {
  let refreshGeneration = 0;
  return async () => {
    const project = deps.currentProject();
    if (!project) return;

    const generation = ++refreshGeneration;
    const projectGeneration = deps.projectSelectionGeneration();
    const selectionGeneration = deps.savedProjectGeneration();
    const projectId = project.id;
    const expectedRevision = project.revision;
    const prefix = `/projects/${projectId}`;
    const [assets, candidates, workflows, questions] = await Promise.all([
      deps.api(`${prefix}/assets`).then(parseList),
      deps.api(`${prefix}/cad/candidates`).then(parseList),
      deps.api(`${prefix}/workflows`).then(parseList),
      deps.api(`${prefix}/questions`).then(parseList),
    ]);

    const currentProject = deps.currentProject();
    if (generation !== refreshGeneration || currentProject?.id !== projectId ||
      currentProject.revision !== expectedRevision ||
      projectGeneration !== deps.projectSelectionGeneration() ||
      selectionGeneration !== deps.savedProjectGeneration()) return;

    const menu = deps.projectSelector();
    if (menu) {
      if (![...menu.options].some(option => option.value === projectId)) menu.add(deps.projectOption(project));
      menu.value = projectId;
    }
    deps.renderSavedItems({ projectId, assets, candidates, workflows, questions });
  };
}
