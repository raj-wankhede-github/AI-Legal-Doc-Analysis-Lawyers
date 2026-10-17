import type { CaseRole } from '../../api/types';

export interface QATabProps {
  caseId: string;
  myRole: CaseRole | null;
}

/** Placeholder for the case "qa" tab; replaced by the feature implementation. */
export function QATab(props: QATabProps) {
  return <div data-testid="qa-tab" data-case-id={props.caseId} data-role={props.myRole ?? ''} />;
}
