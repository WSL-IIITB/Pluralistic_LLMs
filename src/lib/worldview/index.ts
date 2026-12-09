/**
 * Public surface of the Worldview data layer — one import for the UI.
 */

export * from "./types";
export * from "./palette";
export * from "./selectors";
export {
  useWorldviewStore,
  type WorldviewStore,
  type RunState,
  type StatusSnapshot,
  type LayerToggles,
  type Selection,
  type RunSnapshot,
  type SavedRunData,
} from "./store";
export { useQueryStream, type QueryStreamApi, type RunOptions } from "./useQueryStream";
export { STREAM_SOURCE } from "./stream";
export { saveRun, listSavedRuns, fetchSavedRun, deleteSavedRun } from "./runHistory";
export * from "./karnataka";
export * from "./explorer";
export { STATIC_DATA, assetUrl } from "./api";
export {
  useDistrictProfiles,
  type DistrictProfile,
  type DistrictNitiFactor,
} from "./districtProfiles";
export { usePersonaProfile, type PersonaProfile } from "./personaProfiles";
export {
  personaCard,
  studyLens,
  stuntingLens,
  type PersonaStudyLens,
  type PersonaStuntingLens,
  type IntroScene,
  type PersonaCard,
  type PersonaCardTopic,
  type PersonaIntro,
  type PersonaIntroLine,
} from "./personaCards";
export * from "./personaLibrary";
export * from "./personaExtras";
export * from "./stunting";
export * from "./stuntingResearch";
export * from "./districtMocha";
export * from "./districtIncome";
export * from "./heatmap";
export * from "./analysis";
export * from "./incomeResearch";
export * from "./districtResearch";
export * from "./nitiData";
export * from "./newsVsData";
export * from "./nitiPrescriptive";
export { loadDefaultRun, runTopic } from "./defaultRun";
export { CATEGORY_LABEL, CATEGORY_EMOJI } from "./reasonCategories";
export * from "./aggregate";
