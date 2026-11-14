(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.Scan2CADCleaningHistory = api;
})(typeof globalThis !== 'undefined' ? globalThis : null, function () {
  function cloneRegions(regions) {
    return {
      remove: regions.remove.map(stroke => ({...stroke, center:[...stroke.center]})),
      keep: regions.keep.map(stroke => ({...stroke, center:[...stroke.center]})),
    };
  }

  function createHistory(limit=50) {
    if (!Number.isSafeInteger(limit) || limit < 1) throw new Error('INVALID_HISTORY_LIMIT');
    const entries=[];
    return {
      push(regions, assetId) {
        entries.push({assetId, regions:cloneRegions(regions)});
        if (entries.length > limit) entries.shift();
      },
      undo(assetId) {
        let index=-1;
        for(let i=entries.length-1;i>=0;i--)if(entries[i].assetId===assetId){index=i;break;}
        if(index<0)return null;
        const [previous]=entries.splice(index,1);
        return cloneRegions(previous.regions);
      },
      canUndo(assetId) {
        return entries.some(entry=>entry.assetId===assetId);
      },
      clearAsset(assetId) {
        for(let i=entries.length-1;i>=0;i--)if(entries[i].assetId===assetId)entries.splice(i,1);
      },
      clear() { entries.length=0; },
    };
  }

  function createAssetStateStore(limit=50) {
    const history=createHistory(limit);
    const states=new Map();
    return {
      save(assetId, regions) {
        states.delete(assetId);
        states.set(assetId, cloneRegions(regions));
        while(states.size>limit){
          const oldest=states.keys().next().value;
          states.delete(oldest);history.clearAsset(oldest);
        }
      },
      load(assetId) {
        const regions=states.get(assetId);
        if(!regions)return {remove:[],keep:[]};
        states.delete(assetId);states.set(assetId,regions);
        return cloneRegions(regions);
      },
      push(regions, assetId) { history.push(regions, assetId); },
      undo(assetId) {
        const previous=history.undo(assetId);
        if (previous) states.set(assetId, cloneRegions(previous));
        return previous;
      },
      canUndo(assetId) { return history.canUndo(assetId); },
      clear() { history.clear(); states.clear(); },
    };
  }

  return {createHistory,createAssetStateStore};
});
