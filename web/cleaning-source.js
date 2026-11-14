'use strict';
(function(root,factory){
 const api=factory();
 if(typeof module==='object'&&module.exports)module.exports=api;
 else root.Scan2CadCleaningSource=api;
})(typeof globalThis!=='undefined'?globalThis:this,function(){
 function isOriginalRawAsset(asset){
  return Boolean(asset&&typeof asset.asset_id==='string'&&asset.asset_id.trim()&&asset.source_kind==='SCAN');
 }
 return {isOriginalRawAsset};
});
