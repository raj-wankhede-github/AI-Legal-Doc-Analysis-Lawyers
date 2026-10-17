import { ThemeIcon } from '@mantine/core';
import type { ReactNode } from 'react';

export interface SectionIconProps {
  children: ReactNode;
  color?: string;
}

/** Small decorative icon next to a result section title. */
export function SectionIcon({ children, color = 'navy' }: SectionIconProps) {
  return (
    <ThemeIcon variant="light" color={color} size="md" radius="md" aria-hidden="true">
      {children}
    </ThemeIcon>
  );
}
