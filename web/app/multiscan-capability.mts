export interface MultiscanCapabilityState {
  project: { id: string } | null;
  cadReconstructionAvailable: boolean | null;
  smartReconstructionAvailable: boolean | null;
  smartGpuReconstructionAvailable: boolean | null;
}

export interface MultiscanCapabilityDependencies {
  getVersion(): Promise<unknown>;
  state: MultiscanCapabilityState;
  element(id: string): HTMLElement | null;
  bindText(element: Element | null, render: () => string): Element | null;
  translate(key: string): string;
  report(render: () => string): void;
  updateWizardRunAvailability(): void;
}

function readCapabilities(response: unknown): Record<string, unknown> {
  if (typeof response !== "object" || response === null) throw new TypeError("Invalid server version response.");
  const capabilities = (response as Record<string, unknown>)["capabilities"];
  return typeof capabilities === "object" && capabilities !== null
    ? capabilities as Record<string, unknown>
    : {};
}

export function createMultiscanCapabilityChecker(dependencies: MultiscanCapabilityDependencies): () => Promise<void> {
  return async function checkMultiscanCapability(): Promise<void> {
    const notice = dependencies.element("wizard-multiscan-capability");
    const cadNotice = dependencies.element("wizard-cad-capability");
    if (!notice && !cadNotice) return;

    try {
      const capabilities = readCapabilities(await dependencies.getVersion());
      dependencies.state.cadReconstructionAvailable = capabilities["cad_reconstruction"] === true;
      dependencies.state.smartReconstructionAvailable = capabilities["smart_reconstruction"] === true;
      dependencies.state.smartGpuReconstructionAvailable = capabilities["smart_gpu_reconstruction"] === true;
      if (cadNotice) {
        if (dependencies.state.cadReconstructionAvailable) {
          cadNotice.hidden = true;
        } else if (capabilities["cad_reconstruction"] === false) {
          dependencies.bindText(cadNotice, () => dependencies.translate("app.checkMultiscanCapability.model.creation.is.unavailable.you.can.save.and"));
          cadNotice.hidden = false;
        } else {
          dependencies.bindText(cadNotice, () => dependencies.translate("app.checkMultiscanCapability.model.creation.availability.could.not.be.verified.you"));
          cadNotice.hidden = false;
        }
      }

      if (capabilities["multiscan_registration"] === true) {
        if (notice) notice.hidden = true;
        if (!dependencies.state.project) {
          dependencies.report(() => dependencies.translate("app.checkMultiscanCapability.ready.choose.a.scan.or.project"));
        }
        dependencies.updateWizardRunAvailability();
        return;
      }
      dependencies.bindText(notice, () => dependencies.translate("app.checkMultiscanCapability.this.server.cannot.merge.multiple.scans.you.can"));
      dependencies.report(() => dependencies.translate("app.checkMultiscanCapability.the.server.does.not.support.multiple.scan.alignment"));
    } catch {
      dependencies.state.cadReconstructionAvailable = null;
      dependencies.state.smartReconstructionAvailable = null;
      dependencies.state.smartGpuReconstructionAvailable = null;
      if (cadNotice) {
        dependencies.bindText(cadNotice, () => dependencies.translate("app.checkMultiscanCapability.model.creation.availability.could.not.be.verified.you"));
        cadNotice.hidden = false;
      }
      dependencies.bindText(notice, () => dependencies.translate("app.checkMultiscanCapability.multiple.scan.support.could.not.be.verified.check"));
      dependencies.report(() => dependencies.translate("app.checkMultiscanCapability.multiple.scan.support.could.not.be.verified"));
    }

    if (notice) notice.hidden = false;
    dependencies.updateWizardRunAvailability();
  };
}
