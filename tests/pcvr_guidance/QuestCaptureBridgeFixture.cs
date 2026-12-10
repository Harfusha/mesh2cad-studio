namespace Scan2CAD.PCVR
{
    public sealed class QuestCaptureBridge
    {
        public string? Token { get; private set; }
        public string? ProjectId { get; private set; }
        public string? AssetId { get; private set; }
        public int? ProjectRevision { get; private set; }
        public int? AssetRevision { get; private set; }
        internal string? DesktopCandidateId { get; set; }

        public void ConfigureConnection(string token) => Token = token;

        public void SelectProject(string projectId, int revision)
        {
            ProjectId = projectId;
            ProjectRevision = revision;
        }

        public void SelectCaptureSource(string assetId, int revision)
        {
            AssetId = assetId;
            AssetRevision = revision;
        }
    }
}
