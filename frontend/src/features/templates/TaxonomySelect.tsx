import { NativeSelect, type NativeSelectProps } from '@mantine/core';
import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import { taxonomyLabel, useTaxonomy } from '../../api/auth';
import type { Tax, Taxonomy, TaxonomyKind } from '../../api/types';

const TAXONOMY_FIELD: Record<TaxonomyKind, keyof Taxonomy> = {
  case_type: 'case_types',
  procedural_stage: 'procedural_stages',
  objective: 'objectives',
};

export interface TaxonomySelectProps
  extends Omit<NativeSelectProps, 'data' | 'value' | 'onChange' | 'children'> {
  kind: TaxonomyKind;
  /** Selected key; '' = any / not restricted. */
  value: string;
  onChange: (value: string) => void;
  /** Label of the empty option ("Bármely"). */
  emptyLabel: string;
}

/**
 * Native select over the firm taxonomy (active items, localised labels). A stored key that is no
 * longer active stays selectable and is labelled "(inaktív)" so editing never silently drops it.
 */
export function TaxonomySelect({ kind, value, onChange, emptyLabel, ...props }: TaxonomySelectProps) {
  const { t, i18n } = useTranslation('templates');
  const { data: taxonomy } = useTaxonomy();
  const language = i18n.resolvedLanguage ?? i18n.language;

  const options = useMemo(() => {
    const items: Tax[] = taxonomy?.[TAXONOMY_FIELD[kind]] ?? [];
    const data = [
      { value: '', label: emptyLabel },
      ...items.map((item) => ({ value: item.key, label: taxonomyLabel(item, language) ?? item.key })),
    ];
    if (value && !items.some((item) => item.key === value)) {
      data.push({ value, label: t('editor.inactive_option', { key: value }) });
    }
    return data;
  }, [taxonomy, kind, emptyLabel, language, value, t]);

  return (
    <NativeSelect
      {...props}
      data={options}
      value={value}
      onChange={(event) => onChange(event.currentTarget.value)}
    />
  );
}
