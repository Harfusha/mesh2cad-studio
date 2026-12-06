type RegionState = CleaningRegionState;
type RegionStroke = CleaningRegionStroke;

export interface HistoryApi {
  push(regions: RegionState, assetId: string): void;
  undo(assetId: string): RegionState | null;
  canUndo(assetId: string): boolean;
  clearAsset(assetId: string): void;
  clear(): void;
}

export interface AssetStateStoreApi {
  save(assetId: string, regions: RegionState): void;
  load(assetId: string): RegionState;
  push(regions: RegionState, assetId: string): void;
  undo(assetId: string): RegionState | null;
  canUndo(assetId: string): boolean;
  clear(): void;
}

export interface CleaningRegionStateApi {
  state: RegionState;
  switchAsset(assetId: string): boolean;
  remember(assetId: string): void;
  undo(assetId: string): boolean;
  canUndo(assetId: string): boolean;
  clear(): void;
}

interface HistoryEntry {
  assetId: string;
  regions: RegionState;
}

function cloneStroke(stroke: RegionStroke): RegionStroke {
  return { ...stroke, center: [...stroke.center] };
}

function cloneRegions(regions: RegionState): RegionState {
  return {
    remove: regions.remove.map(cloneStroke),
    keep: regions.keep.map(cloneStroke),
  };
}

export function createHistory(limit = 50): HistoryApi {
  if (!Number.isSafeInteger(limit) || limit < 1) throw new Error("INVALID_HISTORY_LIMIT");
  const entries: HistoryEntry[] = [];
  return {
    push(regions, assetId) {
      entries.push({ assetId, regions: cloneRegions(regions) });
      if (entries.length > limit) entries.shift();
    },
    undo(assetId) {
      let index = -1;
      for (let cursor = entries.length - 1; cursor >= 0; cursor--) {
        if (entries[cursor]?.assetId === assetId) {
          index = cursor;
          break;
        }
      }
      if (index < 0) return null;
      const [previous] = entries.splice(index, 1);
      return previous ? cloneRegions(previous.regions) : null;
    },
    canUndo(assetId) {
      return entries.some(entry => entry.assetId === assetId);
    },
    clearAsset(assetId) {
      for (let index = entries.length - 1; index >= 0; index--) {
        if (entries[index]?.assetId === assetId) entries.splice(index, 1);
      }
    },
    clear() {
      entries.length = 0;
    },
  };
}

export function createAssetStateStore(limit = 50): AssetStateStoreApi {
  const history = createHistory(limit);
  const states = new Map<string, RegionState>();
  return {
    save(assetId, regions) {
      states.delete(assetId);
      states.set(assetId, cloneRegions(regions));
      while (states.size > limit) {
        const oldest = states.keys().next().value;
        if (oldest === undefined) break;
        states.delete(oldest);
        history.clearAsset(oldest);
      }
    },
    load(assetId) {
      const regions = states.get(assetId);
      if (!regions) return { remove: [], keep: [] };
      states.delete(assetId);
      states.set(assetId, regions);
      return cloneRegions(regions);
    },
    push(regions, assetId) {
      history.push(regions, assetId);
    },
    undo(assetId) {
      const previous = history.undo(assetId);
      if (previous) states.set(assetId, cloneRegions(previous));
      return previous;
    },
    canUndo(assetId) {
      return history.canUndo(assetId);
    },
    clear() {
      history.clear();
      states.clear();
    },
  };
}

export function createCleaningRegionState(limit = 50): CleaningRegionStateApi {
  const store = createAssetStateStore(limit);
  const state: RegionState = { remove: [], keep: [] };
  let activeAssetId = "";
  return {
    state,
    switchAsset(assetId) {
      if (assetId === activeAssetId) return false;
      if (activeAssetId) store.save(activeAssetId, state);
      activeAssetId = assetId;
      const saved = store.load(assetId);
      state.remove = saved.remove;
      state.keep = saved.keep;
      return true;
    },
    remember(assetId) {
      store.push(state, assetId);
    },
    undo(assetId) {
      const previous = store.undo(assetId);
      if (!previous) return false;
      state.remove = previous.remove;
      state.keep = previous.keep;
      return true;
    },
    canUndo: assetId => store.canUndo(assetId),
    clear() {
      store.clear();
      activeAssetId = "";
      state.remove = [];
      state.keep = [];
    },
  };
}
