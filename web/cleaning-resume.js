export function mergeCleaningResumeResult(result, storedProposal) {
 const merged = {...result};
 const question = storedProposal?.question ?? storedProposal?.mesh_review?.question;
 const currentReason = result?.reason || result?.proposal_reason || result?.mesh_review?.reason;
 const storedReason = storedProposal?.reason || storedProposal?.proposal_reason || storedProposal?.mesh_review?.reason;
 const sameReason = !currentReason || !storedReason || currentReason === storedReason;
 const currentHash = result?.asset_sha256 || result?.source_sha256;
 const storedHash = storedProposal?.asset_sha256 || storedProposal?.source_sha256;
 const sameSource = !currentHash || !storedHash || currentHash === storedHash;
 if (merged.status === 'NEEDS_CLARIFICATION' && !merged.question &&
     typeof question === 'string' && question.trim() && sameReason && sameSource) {
  merged.question = question;
 }
 return merged;
}
