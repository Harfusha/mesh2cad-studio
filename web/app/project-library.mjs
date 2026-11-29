/** Read everything needed to open a project before changing the working session. */
export async function readProjectSnapshot(read, projectId) {
  const base = `/projects/${encodeURIComponent(projectId)}`;
  const [project, assets, candidates, photos, workflows, questions] = await Promise.all([
    read(base), read(`${base}/assets`), read(`${base}/cad/candidates`),
    read(`${base}/reference-photos`), read(`${base}/workflows`), read(`${base}/questions`),
  ]);
  const reconstruction = workflows
    .filter(item => item.type === 'SMART_GPU_RECONSTRUCTION'
      && ['RUNNING', 'PAUSE_REQUESTED', 'CANCEL_REQUESTED', 'PAUSED', 'INTERRUPTED'].includes(item.status))
    .sort((a, b) => Date.parse(b.updated_at) - Date.parse(a.updated_at))[0];
  const job = reconstruction
    ? await read(`${base}/smart-gpu/reconstruction-jobs/${encodeURIComponent(reconstruction.id)}`)
    : null;
  return { project, assets, candidates, photos, workflows, questions, reconstruction, job };
}

/** Search user names without changing their spelling or sending them anywhere. */
export function filterProjects(projects, query) {
  const normalize = value => String(value ?? '').normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '').toLocaleLowerCase().trim();
  const terms = normalize(query).split(/\s+/).filter(Boolean);
  return projects.filter(project => terms.every(term => normalize(project.name).includes(term)));
}
