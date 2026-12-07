import type { CandidateResultDocument } from "./candidate-result.mjs";
import type { DesignProposalRef } from "./design-around-actions.mjs";
import type { FrameDocument } from "./frame-registration.mjs";
import type { ActiveMultiscanReview } from "./multiscan-review-view.mjs";

export interface StudioProject extends Record<string, unknown> {
  id: string;
  name: string;
  revision: number;
  assets?: unknown[];
}

export interface StudioAsset extends Record<string, unknown> {
  asset_id: string;
  original_name: string;
  calibrated: boolean;
  source_kind?: string;
  scale_mm_per_source_unit?: number | null;
  sha256?: string;
}

export interface StudioProposal extends Record<string, unknown> {
  family: string;
  proposal_id: string;
}

export type StudioDesignProposal = DesignProposalRef;

export interface StudioCleaningWorkflow extends Record<string, unknown> {
  asset_id?: string;
  kind: string;
  status: string;
  mesh_review: Record<string, unknown> | null;
}

export interface StudioState {
  project: StudioProject | null;
  projects: StudioProject[];
  asset: StudioAsset | null;
  proposal: StudioProposal | null;
  candidate: CandidateResultDocument | null;
  designProposal: StudioDesignProposal | null;
  frame: FrameDocument | null;
  cleanWorkflow: StudioCleaningWorkflow | null;
  cadReconstructionAvailable: boolean | null;
  smartReconstructionAvailable: boolean | null;
  smartGpuReconstructionAvailable: boolean | null;
  pendingMultiscanAssetIds: string[] | null;
  pendingMultiscanCalibratedIds: string[] | null;
  reconstructionJobId: string | null;
  reconstructionPrompt: (() => string) | null;
  reconstructionJob: (Record<string, unknown> & { status: string }) | null;
  multiscan: ActiveMultiscanReview | null;
  workflowBusy: boolean;
}

export function requireStudioProject(project: StudioProject | null): StudioProject {
  if (!project) throw new Error("No active project.");
  return project;
}

export function selectStudioAsset(state: StudioState, asset: StudioAsset): void {
  state.frame = null;
  state.asset = asset;
  if (!Array.isArray(state.pendingMultiscanAssetIds) || !state.pendingMultiscanAssetIds.includes(asset.asset_id)) {
    state.pendingMultiscanAssetIds = null;
    state.pendingMultiscanCalibratedIds = null;
  }
}

export function createStudioState(): StudioState {
  return {
    project: null,
    projects: [],
    asset: null,
    proposal: null,
    candidate: null,
    designProposal: null,
    frame: null,
    cleanWorkflow: null,
    cadReconstructionAvailable: null,
    smartReconstructionAvailable: null,
    smartGpuReconstructionAvailable: null,
    pendingMultiscanAssetIds: null,
    pendingMultiscanCalibratedIds: null,
    reconstructionJobId: null,
    reconstructionPrompt: null,
    reconstructionJob: null,
    multiscan: null,
    workflowBusy: false,
  };
}
