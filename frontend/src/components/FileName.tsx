import { Fragment } from 'react';

export interface FileNameProps {
  name: string;
}

/**
 * A file name that wraps only after "_", "-" or ".": a `<wbr>` follows each of them, except the dot before the
 * extension, so a long name such as `02_atadas_atveteli_jegyzokonyv.docx` breaks between its words
 * (`02_atadas_atveteli_` / `jegyzokonyv.docx`) instead of before its last letters or its extension. The text (and so
 * the accessible name of a link or heading around it) is exactly the file name. A name without these characters gets
 * no break opportunity; the caller's `overflow-wrap` decides whether it may break elsewhere.
 */
export function FileName({ name }: FileNameProps) {
  // Splitting after each separator keeps it at the end of its part: "a_b.pdf" -> "a_", "b.", "pdf".
  const parts = name.split(/(?<=[_.-])/);
  // The extension stays with the word before it ("b.pdf").
  if (parts.length > 1 && parts[parts.length - 2]!.endsWith('.')) {
    const extension = parts.pop()!;
    parts[parts.length - 1] += extension;
  }
  return (
    <>
      {parts.map((part, index) => (
        <Fragment key={index}>
          {index > 0 && <wbr />}
          {part}
        </Fragment>
      ))}
    </>
  );
}
