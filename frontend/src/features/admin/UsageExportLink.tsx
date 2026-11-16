import { downloadUsageCsv, usageExportUrl, type UsagePeriodParams } from '../../api/admin';
import { saveBlob } from '../../api/client';
import { CsvExportLink } from './CsvExportLink';

export interface UsageExportLinkProps {
  period: UsagePeriodParams;
}

/**
 * "Export CSV" of the usage page: every AI call of the selected period, amounts in US$
 * (`GET /api/admin/usage/export.csv?from=&to=`).
 */
export function UsageExportLink({ period }: UsageExportLinkProps) {
  return (
    <CsvExportLink
      section="usage"
      href={usageExportUrl(period)}
      download={() => downloadUsageCsv(period, saveBlob)}
      testId="usage-export-link"
    />
  );
}
