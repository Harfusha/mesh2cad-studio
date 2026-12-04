import { canVisitStage, type WorkflowReadiness } from './workflow.mjs';

type ToolGroup = 'project' | 'prepare' | 'build' | 'review' | 'settings';
type ToolRequirement = 'project' | 'scan' | 'scale' | 'build' | 'geometry' | 'photo' | 'model';
type WorkflowStage = 1 | 2 | 3 | 4;

interface ToolDefinition {
  id: string;
  group: ToolGroup;
  target: string;
  aliases: string;
  view?: 'projects' | 'workspace' | 'settings';
  stages?: readonly WorkflowStage[];
  requires?: ToolRequirement;
  original?: boolean;
  sidebar?: boolean;
}

export type StudioTool = Readonly<ToolDefinition & { key: string }>;

export interface ToolContext {
  workflow: WorkflowReadiness;
  stage: number;
  derived: boolean;
  hasPhotos: boolean;
  canMeasurePreview?: boolean;
}

const definitions: readonly ToolDefinition[] = [
  { id: 'newProject', group: 'project', view: 'projects', target: '#projects-overview-name', aliases: 'new create project novy vytvorit projekt' },
  { id: 'savedScans', group: 'project', view: 'workspace', target: '#wizard-saved-projects > summary', requires: 'project', sidebar: true, aliases: 'sources history saved scan zdroje historie ulozene skeny' },
  { id: 'savedModels', group: 'project', view: 'workspace', target: '#context-versions > summary', requires: 'project', sidebar: true, aliases: 'versions history candidate saved model verze historie ulozene modely' },
  { id: 'import', group: 'project', view: 'workspace', stages: [1], target: '#wizard-dropzone', requires: 'project', aliases: 'add upload import file ply stl obj pridat nahrat soubor sken' },
  { id: 'units', group: 'prepare', view: 'workspace', stages: [2], target: '.scale-preset-btn', requires: 'scan', original: true, aliases: 'units scale mm cm m inch inches jednotky meritko palce' },
  { id: 'calibration', group: 'prepare', view: 'workspace', stages: [2], target: '#calibration-references', requires: 'scan', original: true, aliases: 'calibration measurements reference uncertainty sigma kalibrace mereni reference nejistota' },
  { id: 'alignment', group: 'prepare', view: 'workspace', stages: [2], target: '#frame-reference', requires: 'scale', original: true, aliases: 'orientation registration coordinates rotation transform zarovnani registrace orientace souradnice otoceni' },
  { id: 'photos', group: 'prepare', view: 'workspace', stages: [2], target: '#wizard-add-photos-btn', requires: 'scan', aliases: 'reference photo image picture add fotografie fotka snimek obrazek' },
  { id: 'photoAnnotations', group: 'prepare', view: 'workspace', target: '#photo-annotation-input-mode', requires: 'photo', aliases: 'photo annotations camera pose correspondence projection matching points fotografie anotace kamera projekce odpovidajici body' },
  { id: 'multiscan', group: 'prepare', view: 'workspace', stages: [2], target: '#wizard-add-scans-btn', requires: 'scan', original: true, aliases: 'multiple scans alignment merge multiscan vice skenu zarovnani slouceni' },
  { id: 'cleaning', group: 'prepare', view: 'workspace', stages: [2], target: '#cleaning-kind', requires: 'scan', aliases: 'clean repair trim cut fixture stand region brush rectangle lasso outliers symmetry mirror rotational axis exclusion cisteni opravit rez orezat podstavec pripravek oblast stetec obdelnik laso odlehle body symetrie zrcadleni osa' },
  { id: 'build', group: 'build', view: 'workspace', stages: [3], target: '#wizard-step-3', requires: 'build', aliases: 'reconstruct build generate progress job pause resume cancel retry rekonstrukce vytvorit prubeh uloha pozastavit pokracovat zrusit opakovat' },
  { id: 'shape', group: 'build', view: 'workspace', stages: [3], target: '#analysis-family', requires: 'scale', original: true, aliases: 'fit shape plate sleeve bracket organic spline shaft flange pipe deska pouzdro profil hridel priruba trubka tvar' },
  { id: 'parameters', group: 'build', view: 'workspace', stages: [1, 3, 4], target: '#context-parameters > summary', requires: 'project', aliases: 'parameters dimensions length width thickness parametry rozmery delka sirka tloustka' },
  { id: 'frame', group: 'build', view: 'workspace', stages: [3, 4], target: '#da-clearance', requires: 'scale', original: true, aliases: 'design around frame clearance mounting assembly protection navrh ochranny ram vule montaz uchyceni' },
  { id: 'constraints', group: 'build', view: 'workspace', stages: [1, 3, 4], target: '#const-type', requires: 'project', aliases: 'constraints rules validation limits omezeni pravidla podminky limity' },
  { id: 'definition', group: 'build', view: 'workspace', stages: [1, 3, 4], target: '#compiler-ir-json', requires: 'project', aliases: 'cad definition compiler json ir program definice kompilator' },
  { id: 'editModel', group: 'review', view: 'workspace', stages: [4], target: '#context-editModel > summary', requires: 'model', aliases: 'edit dimensions parametric face rebuild upravit rozmery parametricka plocha znovu sestavit' },
  { id: 'compare', group: 'review', view: 'workspace', stages: [4], target: '#wizard-review-comparison-title', requires: 'model', aliases: 'compare inspect scan model overlay porovnat kontrola sken model prekryv' },
  { id: 'quality', group: 'review', view: 'workspace', stages: [4], target: '#wizard-metrology-details > summary', requires: 'model', aliases: 'quality validation measurement metrology rms deviation open surface solid report kvalita overeni mereni metrologie odchylka otevreny povrch teleso zprava' },
  { id: 'export', group: 'review', view: 'workspace', stages: [4], target: '#wizard-export-title', requires: 'model', aliases: 'export download step zip model stahnout' },
  { id: 'exportTools', group: 'review', view: 'workspace', stages: [4], target: '#context-exports > summary', requires: 'model', aliases: 'export stl mesh dxf drawing python script code section slice symmetry 2d gd&t sit vykres skript kod rez symetrie' },
  { id: 'measure', group: 'review', view: 'workspace', target: '#caliper-toggle', requires: 'geometry', aliases: 'measure distance caliper points merit vzdalenost posuvka body' },
  { id: 'views', group: 'review', view: 'workspace', target: '.viewer-orientation > summary', requires: 'project', aliases: 'view camera fit zoom isometric top front right reset pohled kamera priblizit izometrie shora zepredu zprava' },
  { id: 'layers', group: 'review', view: 'workspace', target: '#viewer-layer-options > summary', requires: 'geometry', aliases: 'preview layers heatmap tolerance deviation nahled vrstvy tepelna mapa odchylky' },
  { id: 'copilot', group: 'review', view: 'workspace', stages: [4], target: '#copilot-input', requires: 'model', aliases: 'ai copilot assistant chat propose change navrh zmena asistent' },
  { id: 'ai', group: 'settings', view: 'settings', target: '#ai-check-status', aliases: 'local ai settings model status language model mistni nastaveni jazykovy model' },
  { id: 'backup', group: 'settings', view: 'settings', target: '#backup-confirm', aliases: 'backup archive all projects zaloha archiv vsechny projekty' },
  { id: 'terminal', group: 'settings', view: 'settings', target: '#terminal-connect-btn', aliases: 'terminal console commands shell konzole prikazy' },
  { id: 'diagnostics', group: 'settings', target: '#jobs-diagnostics-drawer > summary', aliases: 'activity diagnostics logs errors troubleshooting cinnost diagnostika zaznam chyby' },
  { id: 'language', group: 'settings', target: '#studio-language', aliases: 'language english czech cestina anglictina jazyk' },
];

export const TOOL_CATALOG: readonly StudioTool[] = Object.freeze(
  definitions.map(tool => Object.freeze({ ...tool, key: `toolSearch.item.${tool.id}` })),
);

export function toolStage(tool: StudioTool, context: ToolContext): number | null {
  if (!tool.stages) return null;
  const ordered = [context.stage, ...[...tool.stages].reverse()];
  return ordered.find(stage => tool.stages?.includes(stage as WorkflowStage) && canVisitStage(context.workflow, stage)) ?? null;
}

export function toolUnavailableReason(tool: StudioTool, context: ToolContext): string {
  const flow = context.workflow;
  if (tool.requires && !flow.hasProject) return 'toolSearch.needProject';
  if (tool.requires === 'model' && !flow.hasCandidate) return 'toolSearch.needModel';
  if ((tool.requires === 'scan' || tool.requires === 'scale') && !flow.hasScan) return 'toolSearch.needScan';
  if (tool.requires === 'build' && !flow.hasScan && !flow.jobStatus) return 'toolSearch.needScan';
  if (tool.requires === 'geometry' && !flow.hasScan && !flow.hasCandidate) return 'toolSearch.needScan';
  if (tool.id === 'measure' && context.canMeasurePreview === false) return 'toolSearch.needVisiblePreview';
  if (tool.original && context.derived) return 'toolSearch.needOriginal';
  if (tool.requires === 'scale' && !flow.calibrated) return 'toolSearch.needScale';
  if (tool.requires === 'photo' && !context.hasPhotos) return 'toolSearch.needPhoto';
  if (tool.stages && toolStage(tool, context) === null) {
    return flow.stageReasons[(tool.stages[0] ?? 1) - 1] || 'toolSearch.unavailable';
  }
  return '';
}

export function normalizeToolQuery(value: string): string {
  return value.normalize('NFD').replace(/\p{M}/gu, '').toLocaleLowerCase('en').trim();
}

export interface ToolSearchMatch {
  tool: StudioTool;
  reason: string;
  match: boolean;
  score: number;
  index: number;
}

export function searchTools(
  query: string,
  context: ToolContext,
  translate: (key: string) => string,
  alternateTranslate: (key: string) => string = translate,
): ToolSearchMatch[] {
  const normalized = normalizeToolQuery(query);
  const words = normalized.split(/\s+/).filter(Boolean);
  return TOOL_CATALOG.map((tool, index) => {
    const title = normalizeToolQuery(translate(tool.key));
    const searchable = normalizeToolQuery(`${title} ${alternateTranslate(tool.key)} ${tool.aliases}`);
    const reason = toolUnavailableReason(tool, context);
    const match = words.every(word => searchable.includes(word));
    const score = normalized && title.startsWith(normalized) ? 3 : normalized && title.includes(normalized) ? 2 : 1;
    return { tool, reason, match, score, index };
  }).filter(item => item.match).sort((a, b) => b.score - a.score || Number(Boolean(a.reason)) - Number(Boolean(b.reason)) || a.index - b.index);
}
