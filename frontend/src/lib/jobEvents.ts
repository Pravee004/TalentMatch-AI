/**
 * Minimal cross-component signal for "the jobs list may be stale, refetch."
 *
 * Why not React Context: Sidebar and Jobs.tsx aren't nested under a shared
 * provider in a way that makes prop-drilling clean here, and pulling in a
 * state library for one boolean flag is overkill. A window CustomEvent is a
 * few lines and does exactly what's needed: fire-and-forget, any mounted
 * listener picks it up, no coupling between NewChat/Sidebar/Jobs.
 */
const JOBS_CHANGED_EVENT = "talentmind:jobs-changed";

export function notifyJobsChanged() {
  window.dispatchEvent(new CustomEvent(JOBS_CHANGED_EVENT));
}

export function onJobsChanged(callback: () => void): () => void {
  window.addEventListener(JOBS_CHANGED_EVENT, callback);
  return () => window.removeEventListener(JOBS_CHANGED_EVENT, callback);
}