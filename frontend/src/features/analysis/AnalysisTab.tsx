import type { CaseRole } from '../../api/types';

export interface AnalysisTabProps {
  caseId: string;
  myRole: CaseRole | null;
}

/** Placeholder for the case "analysis" tab; replaced by the feature implementation. */
export function AnalysisTab(props: AnalysisTabProps) {
  return <div data-testid="analysis-tab" data-case-id={props.caseId} data-role={props.myRole ?? ''} />;
}
