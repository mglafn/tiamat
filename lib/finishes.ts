export const FINISHES = ['normal', 'foil', 'etched'] as const
export type Finish = (typeof FINISHES)[number]

export const FINISH_FILTER_OPTIONS = ['all', ...FINISHES] as const
export type FinishFilter = (typeof FINISH_FILTER_OPTIONS)[number]