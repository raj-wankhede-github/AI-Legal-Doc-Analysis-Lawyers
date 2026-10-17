import type { CaseRole } from '../../api/types';

export interface DraftsTabProps {
  caseId: string;
  myRole: CaseRole | null;
}

/** Placeholder for the case "drafts" tab; replaced by the feature implementation. */
export function DraftsTab(props: DraftsTabProps) {
  return <div data-testid="drafts-tab" data-case-id={props.caseId} data-role={props.myRole ?? ''} />;
}
