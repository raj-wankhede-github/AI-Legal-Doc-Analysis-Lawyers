/** Colour maps for analysis badges (Mantine colour names). Keys are allow-listed enum values. */
import type { EvidenceStatus, PositionStrength, Priority } from '../../api/analysis';
import type { StepState } from './runs';

export const STRENGTH_COLORS: Record<PositionStrength, string> = {
  strong: 'green',
  moderate: 'yellow',
  weak: 'red',
  unclear: 'gray',
};

export const EVIDENCE_STATUS_COLORS: Record<EvidenceStatus, string> = {
  supported: 'green',
  partially_supported: 'yellow',
  unsupported: 'red',
  contradicted: 'grape',
};

export const PRIORITY_COLORS: Record<Priority, string> = {
  high: 'red',
  medium: 'orange',
  low: 'gray',
};

/** Stepper colour per step state (`undefined` = theme primary). */
export const STEP_STATE_COLORS: Record<StepState, string | undefined> = {
  none: undefined,
  active: 'blue',
  succeeded: 'teal',
  failed: 'red',
};
