type JsonRecord = Record<string, unknown>;
type Project = JsonRecord & { name: string };
type Workflow = JsonRecord & { id: string; type: string; status: string; updated_at: string };
type ProjectRead = (path: string) => Promise<unknown>;

export interface ProjectSnapshot {
  project: JsonRecord;
  assets: unknown[];
  candidates: unknown[];
  photos: unknown;
  workflows: Workflow[];
  questions: unknown;
  reconstruction: Workflow | null;
  job: unknown;
}

function asRecord(value: unknown, label: string): JsonRecord {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    throw new TypeError(`Project ${label} response must be an object.`);
  }
  return value as JsonRecord;
}

function asArray(value: unknown, label: string): unknown[] {
  if (!Array.isArray(value)) throw new TypeError(`Project ${label} response must be an array.`);
  return value;
}

function asWorkflow(value: unknown): Workflow {
  const workflow = asRecord(value, "workflow item");
  if (typeof workflow["id"] !== "string" || typeof workflow["type"] !== "string"
    || typeof workflow["status"] !== "string" || typeof workflow["updated_at"] !== "string") {
    throw new TypeError("Project workflow response is missing required fields.");
  }
  return workflow as Workflow;
}

/** Read all prerequisites before changing the working session. */
export async function readProjectSnapshot(read: ProjectRead, projectId: string): Promise<ProjectSnapshot> {
  const base = `/projects/${encodeURIComponent(projectId)}`;
  const [projectValue, assetsValue, candidatesValue, photos, workflowsValue, questions] = await Promise.all([
    read(base), read(`${base}/assets`), read(`${base}/cad/candidates`),
    read(`${base}/reference-photos`), read(`${base}/workflows`), read(`${base}/questions`),
  ]);
  const project = asRecord(projectValue, "detail");
  const assets = asArray(assetsValue, "assets");
  const candidates = asArray(candidatesValue, "candidates");
  const workflows = asArray(workflowsValue, "workflows").map(asWorkflow);
  const reconstruction = workflows
    .filter(item => item.type === "SMART_GPU_RECONSTRUCTION"
      && ["RUNNING", "PAUSE_REQUESTED", "CANCEL_REQUESTED", "PAUSED", "INTERRUPTED"].includes(item.status))
    .sort((a, b) => Date.parse(b.updated_at) - Date.parse(a.updated_at))[0] ?? null;
  const job = reconstruction
    ? await read(`${base}/smart-gpu/reconstruction-jobs/${encodeURIComponent(reconstruction.id)}`)
    : null;
  return { project, assets, candidates, photos, workflows, questions, reconstruction, job };
}

/** Search project names without changing spelling or sending them anywhere. */
export function filterProjects(projectsValue: unknown, query: string): Project[] {
  const normalize = (value: string): string => value.normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();
  if (!Array.isArray(projectsValue)) throw new TypeError("Project list response must be an array.");
  const projects = projectsValue.map((value: unknown): Project => {
    const project = asRecord(value, "list item");
    if (typeof project["name"] !== "string") throw new TypeError("Project list item is missing its name.");
    return project as Project;
  });
  const terms = normalize(query).split(/\s+/).filter(Boolean);
  return projects.filter(project => terms.every(term => normalize(project.name).includes(term)));
}
