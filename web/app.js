'use strict';
const $=id=>document.getElementById(id);
const state={project:null,asset:null,proposal:null,candidate:null,designProposal:null,frame:null};
const plateKeys=['length','width','thickness','hole_diameter','pitch_x','pitch_y'];
const sleeveKeys=['outer_radius','bore_radius','height'];
const bracketKeys=['arm_length_x','arm_length_z','width','thickness','hole_diameter'];
const generalKeys=['bbox_x','bbox_y','bbox_z','point_count'];
const organicKeys=['overall_length_mm','profile_height_mm','extrusion_depth_mm','control_points_count'];
const rotaryKeys=['total_length_mm','stage_count','max_diameter_mm','min_diameter_mm'];
function parameterKeys(family){
 if(family==='COAXIAL_THROUGH_BORE_SLEEVE')return sleeveKeys;
 if(family==='ANGLE_BRACKET_L')return bracketKeys;
 if(family==='GENERAL_ARBITRARY')return generalKeys;
 if(family==='ORGANIC_SPLINE_PROFILE')return organicKeys;
 if(family==='STEPPED_ROTARY_SHAFT')return rotaryKeys;
 return plateKeys;
}
const labels={length:'Délka [mm]',width:'Šířka [mm]',thickness:'Tloušťka [mm]',hole_diameter:'Průměr otvoru [mm]',pitch_x:'Rozteč X [mm]',pitch_y:'Rozteč Y [mm]',outer_radius:'Vnější poloměr [mm]',bore_radius:'Poloměr průchozího otvoru [mm]',height:'Výška pouzdra [mm]',arm_length_x:'Délka ramene X [mm]',arm_length_z:'Délka ramene Z [mm]',bbox_x:'Rozměr X [mm]',bbox_y:'Rozměr Y [mm]',bbox_z:'Rozměr Z [mm]',point_count:'Počet bodů skenu',overall_length_mm:'Celková délka [mm]',profile_height_mm:'Výška profilu [mm]',extrusion_depth_mm:'Hloubka vytažení [mm]',control_points_count:'Počet řídicích bodů',total_length_mm:'Celková délka hřídele [mm]',stage_count:'Počet stupňů',max_diameter_mm:'Max. průměr [mm]',min_diameter_mm:'Min. průměr [mm]'};
function report(message){$('log').textContent=message+'\n'+new Date().toLocaleTimeString()}
function controls(){
 $('upload').disabled=!state.project;
 $('scan-view-load').disabled=!state.project||!state.asset;
 $('calibrate').disabled=!state.asset||!!state.asset.calibrated;
 $('calibrate-multi').disabled=!state.asset||!!state.asset.calibrated;
 $('load-calibration').disabled=!state.asset;
 $('frame-register').disabled=!state.asset||!state.asset.calibrated||!!state.frame;
 $('frame-load').disabled=!state.asset||!state.asset.calibrated;
 $('analyze').disabled=!state.asset;
 $('load-proposal').disabled=!state.asset;
 $('build').disabled=!state.proposal;
 $('load-exports').disabled=!state.project;
 $('refresh-candidates').disabled=!state.project;
 $('load-candidate').disabled=!state.project||!$('candidate-list').value;
 $('rebuild').disabled=!state.candidate;
 $('da-propose').disabled=!state.asset||!state.asset.calibrated;
 $('da-load-proposal').disabled=!state.asset;
 $('da-build').disabled=!state.designProposal||state.designProposal.collision_result==='POSSIBLE_COLLISION';
 $('da-load-exports').disabled=!state.project;
 $('cad-view-load').disabled=!state.project||(!state.candidate&&!$('candidate-list').value);
 if($('cad-dxf-export'))$('cad-dxf-export').disabled=!state.project||(!state.candidate&&!$('candidate-list').value);
 if($('metrology-cert-view'))$('metrology-cert-view').disabled=!state.project||(!state.candidate&&!$('candidate-list').value);
 if($('const-add'))$('const-add').disabled=!state.project;
 if($('const-list'))$('const-list').disabled=!state.project;
 if($('const-solve'))$('const-solve').disabled=!state.project;
 if($('compiler-build'))$('compiler-build').disabled=!state.project;
}
function clearDraft(){state.proposal=null;state.candidate=null;state.designProposal=null;
 $('da-report').textContent='Návrh ještě nebyl načten.';$('da-mounts').value='';
 $('da-build-confirm').checked=false;$('da-unknown-ack').checked=false;
 $('da-validation').textContent='Bez potvrzení se CAD nevytvoří.';$('da-downloads').replaceChildren();
 $('candidate-list').replaceChildren(new Option('Vyberte uložený model…',''));
 $('rebuild-params').replaceChildren();$('lineage').textContent='Historie není načtena.';
 $('unlock-edited').checked=false;$('rebuild-confirm').checked=false;$('proposal').textContent='Návrh není načten.';$('params').replaceChildren();
 $('validation').textContent='Validace dosud neproběhla.';$('downloads').replaceChildren();controls()}
function clearAsset(){window.scan2cadViewer?.clear();state.frame=null;state.asset=null;$('asset').textContent='Dosud není vybrán žádný sken.';
 $('asset-list').replaceChildren(new Option('Vyberte uložený sken…',''));clearDraft()}
function revision(){if(!state.project)throw Error('Vytvořte nebo načtěte projekt.');return state.project.revision}
function updateRevision(value){state.project.revision=value;
 $('project').textContent=state.project.name+' · revize '+value+' · ID '+state.project.id}
async function api(path,method='GET',body=null,binary=false){
 const token=$('token').value.trim();if(!token)throw Error('Chybí lokální session token.');
 const headers={'Authorization':'Bearer '+token};
 if(body&&!binary)headers['Content-Type']='application/json';
 const r=await fetch('/api/v1'+path,{method,headers,body:body?(binary?body:JSON.stringify(body)):undefined});
 let data;try{data=await r.json()}catch{data={}};
 if(!r.ok)throw Error(JSON.stringify(data));return data;
}
async function run(action){try{await action()}catch(e){report('ODMÍTNUTO: '+(e?.message||String(e)))}}
async function refreshProjects(){const list=await api('/projects');const menu=$('project-list');
 menu.replaceChildren(new Option('Vyberte uložený projekt…',''));
 for(const p of list)menu.add(new Option(p.name+' · rev '+p.revision,p.id));return list}
async function refreshAssets(){const list=await api(`/projects/${state.project.id}/assets`);const menu=$('asset-list');
 menu.replaceChildren(new Option('Vyberte uložený sken…',''));
 for(const a of list)menu.add(new Option(a.original_name+' · '+a.asset_id,a.asset_id));return list}
function selectAsset(a){window.scan2cadViewer?.clear();state.frame=null;state.asset=a;clearDraft();
 $('frame-report').textContent='Rámec PART_LOCAL není načten; kalibrace sama nestačí.';$('frame-confirm').checked=false;$('calibration-report').textContent='Žádná kalibrace není načtena.';$('asset').textContent=a.original_name+' · '+a.asset_id+' · SHA-256 '+a.sha256;controls()}
function renderDraft(doc){state.proposal=doc;
 $('proposal').textContent=JSON.stringify(doc,null,2);$('params').replaceChildren();
 $('cad-confirm-label').textContent=doc.family==='COAXIAL_THROUGH_BORE_SLEEVE'?
  'Potvrzuji souosé pouzdro, průchozí otvor, orientaci osy a upravené rozměry.':
  (doc.family==='ANGLE_BRACKET_L'?
  'Potvrzuji úhlový L-držák, otvory na ramenou a upravené rozměry.':
  (doc.family==='GENERAL_ARBITRARY'?
  'Potvrzuji obecné těleso / B-Rep rekonstrukci skenu a jeho ohraničení.':
  (doc.family==='ORGANIC_SPLINE_PROFILE'?
  'Potvrzuji organický spline profil a upravené rozměry.':
  (doc.family==='STEPPED_ROTARY_SHAFT'?
  'Potvrzuji stupňovitou rotační hřídel a upravené rozměry.':
  'Potvrzuji destičku se čtyřmi průchozími otvory a upravené rozměry.'))));
 for(const k of parameterKeys(doc.family)){const label=document.createElement('label');label.textContent=labels[k]||k;
  const input=document.createElement('input');input.id='value-'+k;input.type='number';input.step='any';input.min='0.000001';
  input.value=String(doc.parameters[k]);label.append(input);$('params').append(label)}
 $('cad-confirm').checked=false;controls();
}
async function refreshCandidates(){
 if(!state.project)return [];
 const list=await api(`/projects/${state.project.id}/cad/candidates`);
 const menu=$('candidate-list'),keep=menu.value;
 menu.replaceChildren(new Option('Vyberte uložený model…',''));
 for(const candidate of list)menu.add(new Option(candidate.candidate_id,candidate.candidate_id));
 if(list.some(c=>c.candidate_id===keep))menu.value=keep;
 controls();return list;
}
function renderCandidate(doc){
 state.candidate=doc;
 $('lineage').textContent=JSON.stringify({lineage:doc.lineage,validation:doc.validation},null,2);
 $('rebuild-params').replaceChildren();
 for(const key of parameterKeys(doc.cad_ir.family)){
  const label=document.createElement('label');label.textContent=labels[key]+' · zamčeno';
  const input=document.createElement('input');input.id='edit-'+key;input.type='number';input.step='any';
  input.min='0.000001';input.value=String(doc.cad_ir.parameters[key].value);
  label.append(input);$('rebuild-params').append(label);
 }
 $('unlock-edited').checked=false;$('rebuild-confirm').checked=false;controls();
}
function showDownloads(artifacts,target='downloads'){$(target).replaceChildren();
 for(const [name,artifact] of Object.entries(artifacts)){
  const a=document.createElement('a');a.href='#';a.textContent=name;
  a.onclick=async event=>{event.preventDefault();try{
    const r=await fetch(artifact.url,{headers:{Authorization:'Bearer '+$('token').value.trim()}});
    if(!r.ok)throw Error('HTTP '+r.status);
    const blob=await r.blob(),url=URL.createObjectURL(blob),link=document.createElement('a');
    link.href=url;link.download=name;link.click();URL.revokeObjectURL(url);
  }catch(e){report('Stažení odmítnuto: '+e.message)}};
  $(target).append(a);
 }
}
$('backup-export').onclick=()=>run(async()=>{
 if(!$('backup-confirm').checked)throw Error('Výslovně potvrďte, že export není šifrovaný.');
 const token=$('token').value.trim();if(!token)throw Error('Chybí lokální session token.');
 $('backup-export').disabled=true;
 try {
   const response=await fetch('/api/v1/workspace/backup',{method:'POST',
     headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},
     body:JSON.stringify({acknowledge_unencrypted:true})});
   if(!response.ok)throw Error('Export odmítnut: HTTP '+response.status+' '+await response.text());
   const payload=await response.blob();
   const uri=URL.createObjectURL(payload);const link=document.createElement('a');
   link.href=uri;link.download='scan2cad-workspace.s2cbak';link.click();
   setTimeout(()=>URL.revokeObjectURL(uri),30000);
   $('backup-confirm').checked=false;report('Záloha stažena: nešifrovaný archiv všech projektů.');
 }finally{$('backup-export').disabled=false;}
});
$('scan-view-load').onclick=()=>run(async()=>{
 if(!state.project||!state.asset)throw Error('Zvolte nejprve sken.');
 const doc=await api(`/projects/${state.project.id}/assets/${state.asset.asset_id}/preview?max_points=3000`);
 window.scan2cadViewer.setPreview(doc);
 report('Náhled PREVIEW_ONLY: '+doc.display_point_count+' bodů, '+doc.frame_id+', '+doc.units+'. Není to metrologická validace.');
});
$('create').onclick=()=>run(async()=>{
 const name=$('name').value.trim();if(!name)throw Error('Vyplňte název projektu.');
 state.project=await api('/projects','POST',{name});clearAsset();updateRevision(0);
 await refreshProjects();$('project-list').value=state.project.id;report('Projekt založen a uložen do SQLite.');
});
$('refresh-projects').onclick=()=>run(async()=>{const list=await refreshProjects();report('Nalezených projektů: '+list.length)});
$('project-list').onchange=()=>run(async()=>{
 const id=$('project-list').value;if(!id)return;
 state.project=await api('/projects/'+id);clearAsset();updateRevision(state.project.revision);await refreshAssets();
 report('Projekt obnoven. Vyberte uložený sken.');
});
$('upload').onclick=()=>run(async()=>{
 const file=$('file').files[0];if(!file)throw Error('Vyberte PLY/OBJ/STL.');
 const output=await api(`/projects/${state.project.id}/upload?expected_revision=${revision()}&filename=${encodeURIComponent(file.name)}`,
  'POST',await file.arrayBuffer(),true);
 updateRevision(output.revision);await refreshAssets();$('asset-list').value=output.asset_id;
 selectAsset({asset_id:output.asset_id,sha256:output.sha256,original_name:file.name,calibrated:false});
 report('RAW originál neměnně uložen; počet vzorků: '+output.point_count);
});
$('asset-list').onchange=()=>run(async()=>{
 const id=$('asset-list').value;if(!id)return;
 const list=await refreshAssets();$('asset-list').value=id;
 const a=list.find(x=>x.asset_id===id);if(!a)throw Error('Sken nebyl nalezen.');
 selectAsset(a);report('Načtený sken: '+a.asset_id+'; kalibrace: '+(a.calibrated?'potvrzena':'chybí'));
});
$('calibrate').onclick=()=>run(async()=>{
 if(!state.asset)throw Error('Vyberte sken.');
 if(!$('cal-confirm').checked)throw Error('Měřítko je nutné výslovně potvrdit.');
 const scale=Number($('scale').value);if(!Number.isFinite(scale)||scale<=0)throw Error('Neplatné měřítko.');
 const doc=await api(`/projects/${state.project.id}/calibrate`,'POST',{
  expected_revision:revision(),asset_id:state.asset.asset_id,scale_mm_per_source_unit:scale,
  reference_id:$('reference').value.trim(),user_confirmed:true});
 updateRevision(doc.revision);state.asset.calibrated=true;$('cal-confirm').checked=false;controls();
 report('Měřítko potvrzeno; originál se nezměnil.');
});
$('calibrate-multi').onclick=()=>run(async()=>{
 if(!state.asset||!$('cal-multi-confirm').checked)throw Error('Potvrďte měření a nejistoty každé reference.');
 const lines=$('calibration-references').value.trim().split(/\r?\n/).filter(x=>x.trim());
 if(lines.length<3||lines.length>12)throw Error('Vyžadují se 3 až 12 měřených referencí.');
 const references=lines.map((line,i)=>{
  const parts=line.split(',').map(x=>x.trim());
  if(parts.length!==4||!parts[0])throw Error('Řádek '+(i+1)+': očekává se ID,d_scan,d_mm,sigma_mm');
  const [scan_distance,physical_distance_mm,sigma_mm]=parts.slice(1).map(Number);
  if([scan_distance,physical_distance_mm,sigma_mm].some(v=>!Number.isFinite(v)||v<=0))
    throw Error('Neplatná vzdálenost nebo sigma na řádku '+(i+1));
  return {reference_id:parts[0],scan_distance,physical_distance_mm,sigma_mm};
 });
 const result=await api(`/projects/${state.project.id}/calibrate/references`,'POST',{
  expected_revision:revision(),asset_id:state.asset.asset_id,
  reference_id:$('reference').value.trim(),references,user_confirmed:true});
 updateRevision(result.revision);state.asset.calibrated=true;
 $('cal-multi-confirm').checked=false;$('calibration-report').textContent=JSON.stringify(result,null,2);
 controls();report('Více referencí potvrzeno. Měřítko='+result.scale_mm_per_source_unit+' mm/jednotku. Nejistota jen podle zadaných sigma.');
});
$('load-calibration').onclick=()=>run(async()=>{
 const result=await api(`/projects/${state.project.id}/calibration/${state.asset.asset_id}`);
 $('calibration-report').textContent=JSON.stringify(result,null,2);
 report('Uložené důkazy kalibrace načteny.');
});
function renderFrame(doc){
 state.frame=doc.status==='USER_CONFIRMED'?doc:null;
 $('frame-report').textContent=JSON.stringify(doc,null,2);
 $('frame-confirm').checked=false;controls();
}
$('frame-load').onclick=()=>run(async()=>{
 if(!state.asset||!state.asset.calibrated)throw Error('Nejdříve potvrďte měřítko.');
 renderFrame(await api(`/projects/${state.project.id}/frame/${state.asset.asset_id}`));
 report(state.frame?'Potvrzený rámec PART_LOCAL načten včetně SHA-256.':'Rámec není potvrzen.');
});
$('frame-register').onclick=()=>run(async()=>{
 if(!state.asset||!state.asset.calibrated)throw Error('Nejdříve potvrďte měřítko.');
 if(state.frame)throw Error('Registrace je neměnná; pro jiný rámec znovu importujte RAW.');
 if(!$('frame-confirm').checked)throw Error('Je vyžadováno výslovné potvrzení orientace.');
 const values=['rx','ry','rz','tx','ty','tz'].map(a=>Number($('frame-'+a).value));
 if(values.some(v=>!Number.isFinite(v)))throw Error('Neplatná rotace nebo posun.');
 const reference=$('frame-reference').value.trim();
 if(reference.length<3)throw Error('Zadejte ID reference souřadnicového rámce.');
 const result=await api(`/projects/${state.project.id}/frame/register`,'POST',{
   expected_revision:revision(),asset_id:state.asset.asset_id,
   rotation_deg:values.slice(0,3),translation_mm:values.slice(3),
   reference_id:reference,user_confirmed:true});
 updateRevision(result.revision);clearDraft();window.scan2cadViewer?.clear();renderFrame(result);
 report('USER_CONFIRMED / PART_LOCAL: neměnný rigidní rámec uložen se SHA-256.');
});
$('analysis-family').onchange=()=>{clearDraft();};
$('analyze').onclick=()=>run(async()=>{
 if(!state.asset)throw Error('Vyberte sken.');
 const family=$('analysis-family').value;
 if(family==='COAXIAL_THROUGH_BORE_SLEEVE'&&!state.frame)throw Error('Pro pouzdro musíte nejdříve načíst a potvrdit PART_LOCAL.');
 const doc=await api(`/projects/${state.project.id}/analyze`,'POST',{
  expected_revision:revision(),asset_id:state.asset.asset_id,family});
 updateRevision(doc.revision);renderDraft(doc);
 report('Návrh k revizi: REVIEW_REQUIRED. Žádný CAD dosud nevznikl.');
});
$('load-proposal').onclick=()=>run(async()=>{
 const list=await api(`/projects/${state.project.id}/proposals?asset_id=${state.asset.asset_id}`);
 if(!list.length)throw Error('K tomuto skenu neexistuje uložený návrh.');
 renderDraft(list[0]);report('Uložený hashově ověřený návrh načten k další revizi.');
});
$('build').onclick=()=>run(async()=>{
 if(!state.proposal||!$('cad-confirm').checked)throw Error('Musíte potvrdit topologii a rozměry.');
 const params={};for(const k of parameterKeys(state.proposal.family)){params[k]=Number($('value-'+k).value);
   if(!Number.isFinite(params[k])||params[k]<=0)throw Error('Neplatná hodnota: '+k)}
 const endpoint=state.proposal.family==='COAXIAL_THROUGH_BORE_SLEEVE'?'cad/build/sleeve':(state.proposal.family==='ANGLE_BRACKET_L'?'cad/build/bracket':(state.proposal.family==='GENERAL_ARBITRARY'?'cad/build/general':'cad/build'));
 const doc=await api(`/projects/${state.project.id}/${endpoint}`,'POST',{
   expected_revision:revision(),asset_id:state.asset.asset_id,proposal_id:state.proposal.proposal_id,
   user_confirmed:true,...params});
 updateRevision(doc.revision);$('cad-confirm').checked=false;
 $('validation').textContent=JSON.stringify(doc.validation,null,2);
 showDownloads(doc.artifacts);await refreshCandidates();
 report('Native STEP round-trip dokončen. Observability stále nedoložena.');
});
$('load-exports').onclick=()=>run(async()=>{
 const list=await api(`/projects/${state.project.id}/cad/candidates`);
 if(!list.length)throw Error('Projekt neobsahuje uložené exporty.');
 showDownloads(list[list.length-1].artifacts);await refreshCandidates();
 report('Uložené exporty obnoveny z projektových artefaktů.');
});
$('refresh-candidates').onclick=()=>run(async()=>{
 const list=await refreshCandidates();report('Načteno '+list.length+' neměnných CAD kandidátů.');
});
$('candidate-list').onchange=()=>{state.candidate=null;$('rebuild-params').replaceChildren();controls()};
$('load-candidate').onclick=()=>run(async()=>{
 const id=$('candidate-list').value;if(!id)throw Error('Vyberte rodičovský model.');
 const model=await api(`/projects/${state.project.id}/cad/candidates/${id}`);
 renderCandidate(model);report('Parametry a lineage modelu načteny. Bez dalšího potvrzení se nemění.');
});
$('rebuild').onclick=()=>run(async()=>{
 if(!state.candidate||!$('rebuild-confirm').checked||!$('unlock-edited').checked)
   throw Error('Vyžaduje se výslovné odemknutí změněných parametrů a potvrzení konstrukce.');
 const changes={};for(const key of parameterKeys(state.candidate.cad_ir.family)){
  const value=Number($('edit-'+key).value),previous=Number(state.candidate.cad_ir.parameters[key].value);
  if(!Number.isFinite(value)||value<=0)throw Error('Neplatný rozměr: '+key);
  if(Math.abs(value-previous)>1e-8)changes[key]=value;
 }
 if(!Object.keys(changes).length)throw Error('Žádný parametr není změněn.');
 const parent=state.candidate.candidate_id;
 const result=await api(`/projects/${state.project.id}/cad/candidates/${parent}/rebuild`,'POST',{
   expected_revision:revision(),changes,unlock_parameters:Object.keys(changes),user_confirmed:true});
 updateRevision(result.revision);$('rebuild-confirm').checked=false;$('unlock-edited').checked=false;
 $('validation').textContent=JSON.stringify(result.validation,null,2);
 showDownloads(result.artifacts);await refreshCandidates();
 $('candidate-list').value=result.candidate_id;
 renderCandidate(await api(`/projects/${state.project.id}/cad/candidates/${result.candidate_id}`));
 report('Nový CAD model '+result.candidate_id+' vytvořen; původní '+parent+' zachován.');
});
function renderDesignProposal(doc){
 state.designProposal=doc;
 $('da-report').textContent=JSON.stringify({status:doc.status,collision_result:doc.collision_result,
  reference_bbox_mm:doc.reference_bbox_mm,geometry:doc.geometry,assembly_sweep:doc.assembly_sweep,
  warnings:doc.warnings,sha256:doc.sha256,proposal_id:doc.design_proposal_id},null,2);
 $('da-mounts').value=doc.suggested_mounting_points.map(p=>p.x_mm+','+p.y_mm).join('\n');
 $('da-unknown-ack').checked=false;$('da-build-confirm').checked=false;
 controls();
}
$('da-propose').onclick=()=>run(async()=>{
 if(!state.asset||!state.asset.calibrated)throw Error('Kalibrovaný sken je povinný.');
 if(!$('da-frame-confirm').checked)throw Error('Nejprve potvrďte orientaci PART_LOCAL.');
 let forbidden;try{forbidden=JSON.parse($('da-forbidden').value)}catch{throw Error('Zakázané oblasti nejsou platný JSON.');}
 if(!Array.isArray(forbidden))throw Error('Zakázané oblasti musejí být pole JSON.');
 const p={expected_revision:revision(),asset_id:state.asset.asset_id,reference_frame_confirmed:true,
  clearance_mm:Number($('da-clearance').value),wall_mm:Number($('da-wall').value),
  guard_height_mm:Number($('da-height').value),hole_diameter_mm:Number($('da-hole').value),
  assembly_travel_mm:Number($('da-travel').value),assembly_direction:'APPROACH_NEG_Z',forbidden_volumes:forbidden};
 if([p.clearance_mm,p.wall_mm,p.guard_height_mm,p.hole_diameter_mm,p.assembly_travel_mm].some(x=>!Number.isFinite(x)||x<=0))
  throw Error('Rozměry nejsou platná kladná čísla.');
 const doc=await api(`/projects/${state.project.id}/design-around/propose`,'POST',p);
 updateRevision(doc.revision);renderDesignProposal(doc);$('da-frame-confirm').checked=false;
 report('Návrh k revizi: '+doc.collision_result+'. Zatím nevznikl žádný nový CAD.');
});
$('da-load-proposal').onclick=()=>run(async()=>{
 const list=await api(`/projects/${state.project.id}/design-around/proposals?asset_id=${state.asset.asset_id}`);
 if(!list.length)throw Error('Pro vybraný sken není uložen návrh rámu.');
 renderDesignProposal(list[0]);report('Hashově ověřený návrh ochranného rámu načten.');
});
$('da-build').onclick=()=>run(async()=>{
 if(!state.designProposal||!$('da-build-confirm').checked||!$('da-unknown-ack').checked)
  throw Error('Je nutné potvrdit montážní body i neznámé oblasti.');
 if(state.designProposal.collision_result==='POSSIBLE_COLLISION')throw Error('Kolize po montážní dráze blokuje CAD.');
 const lines=$('da-mounts').value.trim().split(/\r?\n/).filter(x=>x.trim());
 if(lines.length!==4)throw Error('Potřebujete čtyři výslovně potvrzené montážní body.');
 const points=lines.map((line,i)=>{
  const xy=line.split(',').map(Number);
  if(xy.length!==2||xy.some(x=>!Number.isFinite(x)))throw Error('Neplatný montážní bod na řádku '+(i+1));
  return {x_mm:xy[0],y_mm:xy[1]};
 });
 const result=await api(`/projects/${state.project.id}/design-around/build`,'POST',{
  expected_revision:revision(),asset_id:state.asset.asset_id,
  design_proposal_id:state.designProposal.design_proposal_id,
  mounting_points:points,user_confirmed:true,acknowledge_incomplete_scan:true});
 updateRevision(result.revision);$('da-build-confirm').checked=false;$('da-unknown-ack').checked=false;
 $('da-validation').textContent=JSON.stringify(result.validation,null,2);
 showDownloads(result.artifacts,'da-downloads');
 report('Rám vytvořen a STEP nezávisle načten. Výsledek vůle: '+result.clearance_result);
});
$('da-load-exports').onclick=()=>run(async()=>{
 const list=await api(`/projects/${state.project.id}/design-around/candidates`);
 if(!list.length)throw Error('Neexistuje uložený CAD rám.');
 showDownloads(list[list.length-1].artifacts,'da-downloads');
 report('Načteno '+list.length+' neměnných Design Around exportů.');
});
$('cad-view-load').onclick=()=>run(async()=>{
 const cid=state.candidate?.candidate_id||$('candidate-list').value;
 if(!cid)throw Error('Vyberte nejprve CAD model.');
 const data=await api(`/projects/${state.project.id}/cad/candidates/${cid}/preview`);
 window.scan2cadViewer?.setCadPreview(data);
 report('3D CAD náhled modelu '+cid+' načten.');
});
if($('cad-dxf-export'))$('cad-dxf-export').onclick=()=>run(async()=>{
 if(!state.project)throw Error('Vyberte nejprve projekt.');
 const res=await fetch(`/api/v1/projects/${state.project.id}/cad/dxf`,{headers:{'Authorization':`Bearer ${token()}`}});
 if(!res.ok)throw Error('Chyba při exportu DXF: '+res.status);
 const blob=await res.blob(),url=URL.createObjectURL(blob),a=document.createElement('a');
 a.href=url;a.download=`project-${state.project.id}-model.dxf`;a.click();URL.revokeObjectURL(url);
 report('2D DXF výkres úspěšně exportován.');
});
if($('metrology-cert-view'))$('metrology-cert-view').onclick=()=>run(async()=>{
 if(!state.project)throw Error('Vyberte nejprve projekt.');
 const res=await fetch(`/api/v1/projects/${state.project.id}/metrology/certificate`,{headers:{'Authorization':`Bearer ${token()}`}});
 if(!res.ok)throw Error('Chyba při generování protokolu: '+res.status);
 const html=await res.text(),w=window.open('','_blank');
 if(w){w.document.write(html);w.document.close();}
 report('Metrologický protokol ISO 2768 otevřen v novém okně.');
});
$('ai-check-status').onclick=()=>run(async()=>{
 const [aiData,mcpData]=await Promise.all([api('/ai/models'),api('/mcp/status')]);
 $('ai-model-list').replaceChildren();
 for(const m of aiData.models){
  const opt=new Option(`${m.model_id} (${m.runtime})`,m.model_id);
  if(m.model_id===aiData.active_model)opt.selected=true;
  $('ai-model-list').appendChild(opt);
 }
 const ollamaText=aiData.ollama_probe?.online?`Ollama v${aiData.ollama_probe.version} aktivní`:'Ollama offline (fallback)';
 const agentText=`Antigravity / Codex: PŘIPRAVEN · OpenCode: ${mcpData.opencode_installed?'PŘIPRAVEN':'KONFIGUROVÁN'}`;
 const vramText=aiData.vram_budget?` · GPU: ${aiData.vram_budget.device_name} (${aiData.vram_budget.usable_budget_mb} MiB VRAM)`:'';
 $('ai-status-badge').textContent=`Model: ${aiData.active_model} · ${ollamaText}${vramText} · ${agentText} (${mcpData.tools_count} MCP nástrojů)`;
 $('ai-report').textContent=JSON.stringify({ai:aiData,mcp:mcpData},null,2);
 report('Stav AI & Agent MCP ověřen.');
});
$('ai-interpret-btn').onclick=()=>run(async()=>{
 const text=$('ai-intent-text').value.trim();
 if(!text)throw Error('Zadejte text záměru.');
 const res=await api('/ai/interpret','POST',{text});
 $('ai-report').textContent=JSON.stringify(res,null,2);
 if(res.family){
  $('analysis-family').value=res.family;
  if(res.parameters){
   renderDraft({family:res.family,parameters:res.parameters,proposal_id:'ai-intent-draft',confidence:res.confidence,intent:res.intent});
  }
 }
 report(`Záměr rozpoznán: ${res.family} (spolehlivost ${(res.confidence*100).toFixed(0)} %)`);
});
$('ai-hypotheses-btn').onclick=()=>run(async()=>{
 if(!state.project)throw Error('Vytvořte nebo načtěte projekt.');
 const assetId=state.asset?.asset_id||null;
 const list=await api(`/projects/${state.project.id}/ai/hypotheses`,'POST',{asset_id:assetId});
 $('ai-report').textContent=JSON.stringify(list,null,2);
 report(`Vygenerováno ${list.length} konstrukčních hypotéz.`);
});
$('ai-repair-btn').onclick=()=>run(async()=>{
 const family=$('analysis-family').value;
 const currentParams={};
 for(const k of parameterKeys(family)){
  const inp=$('value-'+k);
  if(inp)currentParams[k]=Number(inp.value);
 }
 if(!Object.keys(currentParams).length){
  if(family==='COAXIAL_THROUGH_BORE_SLEEVE')Object.assign(currentParams,{outer_radius:15,bore_radius:6,height:16});
  else Object.assign(currentParams,{length:80,width:40,thickness:5,hole_diameter:5,pitch_x:50,pitch_y:24});
 }
 const rep=await api('/ai/repair','POST',{family,parameters:currentParams});
 $('ai-report').textContent=JSON.stringify(rep,null,2);
 if(rep.repaired_parameters){
  for(const [k,v] of Object.entries(rep.repaired_parameters)){
   const inp=$('value-'+k);
   if(inp)inp.value=v;
  }
 }
 report(rep.valid?'Parametry jsou v souladu s mechanickými pravidly.':`Provedeno ${rep.corrections_made.length} geometrických oprav.`);
});
if($('const-add'))$('const-add').onclick=()=>run(async()=>{
 if(!state.project)throw Error('Vytvořte nebo načtěte projekt.');
 const type=$('const-type').value;
 const target=$('const-target').value.trim();
 const operator=$('const-op').value;
 let value=$('const-val').value.trim();
 if(!isNaN(Number(value))&&value!=='')value=Number(value);
 const description=$('const-desc').value.trim();
 const res=await api(`/projects/${state.project.id}/constraints`,'POST',{type,target,operator,value,description});
 $('const-report').textContent=JSON.stringify(res,null,2);
 report(`Vazba ${res.id} přidána.`);
});
if($('const-list'))$('const-list').onclick=()=>run(async()=>{
 if(!state.project)throw Error('Vytvořte nebo načtěte projekt.');
 const list=await api(`/projects/${state.project.id}/constraints`);
 $('const-report').textContent=JSON.stringify(list,null,2);
 report(`Načteno ${list.length} vazeb projektu.`);
});
if($('const-solve'))$('const-solve').onclick=()=>run(async()=>{
 if(!state.project)throw Error('Vytvořte nebo načtěte projekt.');
 const sol=await api(`/projects/${state.project.id}/constraints/solve`,'POST');
 $('const-report').textContent=JSON.stringify(sol,null,2);
 report(`Vazby vyřešeny: stav ${sol.status}.`);
});
if($('compiler-build'))$('compiler-build').onclick=()=>run(async()=>{
 if(!state.project)throw Error('Vytvořte nebo načtěte projekt.');
 if(!$('compiler-confirm').checked)throw Error('Výslovně potvrďte sestavení CAD modelu.');
 const raw=$('compiler-ir-json').value.trim();
 const cad_ir=JSON.parse(raw);
 const res=await api(`/projects/${state.project.id}/cad/compile`,'POST',{
  expected_revision:revision(),
  cad_ir,
  user_confirmed:true
 });
 updateRevision(res.revision);
 $('compiler-validation').textContent=JSON.stringify(res.validation,null,2);
 const links=$('compiler-downloads');links.replaceChildren();
 for(const [name,meta] of Object.entries(res.artifacts||{})){
  const a=document.createElement('a');
  a.href='/api/v1'+meta.url;
  a.textContent=name+' ('+meta.sha256.slice(0,8)+')';
  links.appendChild(a);
 }
 report(`CAD model ${res.candidate_id} úspěšně zkompilován a ověřen.`);
});

let termWs=null;
function termConnect(){
 const tok=$('token').value.trim();
 if(!tok){report('Pro připojení terminálu zadejte nejdříve session token.');return;}
 if(termWs){termWs.close();termWs=null;}
 const proto=location.protocol==='https:'?'wss:':'ws:';
 const url=`${proto}//${location.host}/api/v1/terminal/ws?token=${encodeURIComponent(tok)}`;
 $('terminal-status').textContent='Připojování…';
 $('terminal-status').style.borderColor='#e2b340';
 termWs=new WebSocket(url);
 termWs.onopen=()=>{
  $('terminal-status').textContent='Připojeno';
  $('terminal-status').style.borderColor='#33ff66';
  $('terminal-connect-btn').textContent='Odpojit terminál';
  $('terminal-screen').textContent='';
 };
 termWs.onmessage=(e)=>{
  const screen=$('terminal-screen');
  screen.textContent+=e.data;
  screen.scrollTop=screen.scrollHeight;
 };
 termWs.onclose=()=>{
  $('terminal-status').textContent='Odpojeno';
  $('terminal-status').style.borderColor='#7eb3e9';
  $('terminal-connect-btn').textContent='Připojit terminál';
  termWs=null;
 };
 termWs.onerror=()=>{
  $('terminal-status').textContent='Chyba připojení';
  $('terminal-status').style.borderColor='#f55';
 };
}

function termSend(){
 if(!termWs||termWs.readyState!==WebSocket.OPEN){
  report('Terminál není připojen.');
  return;
 }
 const inp=$('terminal-input');
 const val=inp.value;
 if(val){
  termWs.send(val+'\n');
  inp.value='';
 }
}

if($('terminal-connect-btn'))$('terminal-connect-btn').onclick=()=>{
 if(termWs)termWs.close();
 else termConnect();
};
if($('terminal-clear-btn'))$('terminal-clear-btn').onclick=()=>{
 $('terminal-screen').textContent='';
};
if($('terminal-send-btn'))$('terminal-send-btn').onclick=termSend;
if($('terminal-input'))$('terminal-input').onkeydown=(e)=>{
 if(e.key==='Enter')termSend();
};

controls();
