import { Group } from '@mantine/core';
import { useContext } from 'react';
import type { Sourced } from '../../api/analysis';
import { SourceChip, SupportBadge } from '../../components';
import { CaseDocumentIdsContext, isDeletedSource } from './deletedSources';

export interface SourcesLineProps {
  item: Sourced;
  caseId: string;
}

/**
 * Grounding status of one AI statement followed by its source chips (each opens the passage). A source whose
 * document was deleted from the case since the run gets a grey chip, and its drawer shows the stored quote.
 */
export function SourcesLine({ item, caseId }: SourcesLineProps) {
  const documentIds = useContext(CaseDocumentIdsContext);
  return (
    <Group gap={6} wrap="wrap" data-testid="sources-line" data-support={item.support}>
      <SupportBadge support={item.support} size="xs" />
      {item.sources.map((source, index) => (
        <SourceChip
          key={`${source.ref}-${source.chunk_id ?? 'x'}-${index}`}
          source={source}
          caseId={caseId}
          deleted={isDeletedSource(source, documentIds)}
        />
      ))}
    </Group>
  );
}
