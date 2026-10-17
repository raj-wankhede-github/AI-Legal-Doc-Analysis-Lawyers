import { Group } from '@mantine/core';
import type { Sourced } from '../../api/analysis';
import { SourceChip, SupportBadge } from '../../components';

export interface SourcesLineProps {
  item: Sourced;
  caseId: string;
}

/** Grounding status of one AI statement followed by its source chips (each opens the passage). */
export function SourcesLine({ item, caseId }: SourcesLineProps) {
  return (
    <Group gap={6} wrap="wrap" data-testid="sources-line" data-support={item.support}>
      <SupportBadge support={item.support} size="xs" />
      {item.sources.map((source, index) => (
        <SourceChip key={`${source.ref}-${source.chunk_id ?? 'x'}-${index}`} source={source} caseId={caseId} />
      ))}
    </Group>
  );
}
