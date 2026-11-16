import { auditExportUrl, downloadAuditCsv, type AuditFilters } from '../../api/admin';
import { saveBlob } from '../../api/client';
import { CsvExportLink } from './CsvExportLink';

export interface AuditExportLinkProps {
  filters: AuditFilters;
  /** False while the filters are invalid (e.g. from > to). */
  enabled?: boolean;
}

/** "Export CSV" of the audit log: `GET /api/admin/audit/export.csv?<filters>`. */
export function AuditExportLink({ filters, enabled = true }: AuditExportLinkProps) {
  return (
    <CsvExportLink
      section="audit"
      href={auditExportUrl(filters)}
      download={() => downloadAuditCsv(filters, saveBlob)}
      enabled={enabled}
      testId="audit-export-link"
    />
  );
}
