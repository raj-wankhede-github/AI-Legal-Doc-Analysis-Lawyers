import { Group, Text, ThemeIcon } from '@mantine/core';
import { IconScale } from '@tabler/icons-react';

export interface WordmarkProps {
  /** Light text for dark (navy) backgrounds. */
  inverted?: boolean;
  size?: 'sm' | 'md' | 'lg';
}

const SIZES = {
  sm: { icon: 28, glyph: 16, text: 'lg' },
  md: { icon: 34, glyph: 20, text: 'xl' },
  lg: { icon: 44, glyph: 26, text: '28px' },
} as const;

/** "Verdictum" wordmark with the scales-of-justice mark in brand gold. */
export function Wordmark({ inverted = false, size = 'md' }: WordmarkProps) {
  const dimensions = SIZES[size];
  return (
    <Group gap={10} wrap="nowrap" role="img" aria-label="Verdictum">
      <ThemeIcon
        size={dimensions.icon}
        radius="md"
        variant={inverted ? 'light' : 'filled'}
        color={inverted ? 'gold' : 'navy'}
        aria-hidden="true"
      >
        <IconScale size={dimensions.glyph} stroke={1.8} color="var(--vd-brand-gold)" />
      </ThemeIcon>
      <Text
        component="span"
        fz={dimensions.text}
        fw={700}
        lts={0.3}
        c={inverted ? 'white' : undefined}
        aria-hidden="true"
      >
        Verdictum
      </Text>
    </Group>
  );
}
