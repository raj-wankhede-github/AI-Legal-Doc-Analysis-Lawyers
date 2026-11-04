/** Shared UI building blocks. Import from `'../components'` (or `'@/components'`-style relative path). */
export { AccountLines, type AccountLinesProps } from './AccountLines';
export { STATUS_COLORS, SUPPORT_COLORS } from './colors';
export { ConfirmButton, type ConfirmButtonProps } from './ConfirmButton';
export { CopyTextButton, type CopyTextButtonProps } from './CopyTextButton';
export { EmptyState, type EmptyStateProps } from './EmptyState';
export { ErrorAlert, type ErrorAlertProps } from './ErrorAlert';
export { describeError, useErrorMessage, type ErrorDescription } from './errorMessages';
export { FileName, type FileNameProps } from './FileName';
export {
  buildHighlightSegments,
  decodeBasicEntities,
  findQuoteRanges,
  highlightQuote,
  normalizeForMatch,
  normalizeWithMap,
  type HighlightSegment,
  type TextRange,
} from './highlight';
export { LanguageSwitch, type LanguageSwitchProps } from './LanguageSwitch';
export { LoadingState, type LoadingStateProps } from './LoadingState';
export { notifySuccess, notifyWarning, useNotifyError } from './notify';
export { PageHeader, type BreadcrumbItem, type PageHeaderProps } from './PageHeader';
export { RoleGate, type RoleGateProps } from './RoleGate';
export { SourceChip, type SourceChipProps } from './SourceChip';
export { SourceDrawer, type SourceDrawerProps } from './SourceDrawer';
export {
  documentPagePath,
  shortenFilename,
  toSourceView,
  truncateText,
  type SourceLike,
  type SourceView,
} from './sourceView';
export { StatusBadge, type StatusBadgeProps } from './StatusBadge';
export { StatusPage, type StatusPageProps } from './StatusPage';
export { SupportBadge, type SupportBadgeProps } from './SupportBadge';
export { documentTitle, useDocumentTitle } from './useDocumentTitle';
export { Wordmark, type WordmarkProps } from './Wordmark';
