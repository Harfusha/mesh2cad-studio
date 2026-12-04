export interface ProjectChoice {
  id: string;
  name?: string;
  revision?: number;
  created_at?: string;
}

interface ProjectChoiceDependencies {
  projects(): readonly ProjectChoice[];
  intlLocale(): string;
  translate(key: string, values?: { p1: string; p2: number }): string;
}

export function createProjectChoiceLabeler(deps: ProjectChoiceDependencies) {
  function projectChoiceName(project: ProjectChoice): string {
    const current = deps.projects().find(item => item.id === project.id) ?? project;
    const sameName = deps.projects().filter(item => item.name === current.name);
    const name = current.name ?? current.id;
    if (sameName.length < 2) return name;
    const createdAt = current.created_at ? Date.parse(current.created_at) : Number.NaN;
    const date = Number.isFinite(createdAt)
      ? new Intl.DateTimeFormat(deps.intlLocale(), { dateStyle: "short", timeStyle: "medium" }).format(createdAt)
      : deps.translate("app.projectChoiceName.unknown.date");
    const ordinal = sameName.findIndex(item => item.id === current.id) + 1;
    return `${name}${deps.translate("app.projectChoiceName.created.project", { p1: date, p2: ordinal })}`;
  }

  function projectChoiceLabel(project: ProjectChoice): string {
    return `${projectChoiceName(project)} · rev ${project.revision}`;
  }

  return { projectChoiceName, projectChoiceLabel };
}
