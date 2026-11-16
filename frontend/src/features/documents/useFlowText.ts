import { useCallback, useState } from 'react';

/** Key of the viewer's "Flow text" choice in this browser's storage (`'0'`: original lines). */
export const FLOW_TEXT_STORAGE_KEY = 'verdictum.viewer.flowText';

function storedChoice(): boolean {
  try {
    return window.localStorage.getItem(FLOW_TEXT_STORAGE_KEY) !== '0';
  } catch {
    return true; // storage blocked (private window, site data off): the default
  }
}

/**
 * The document viewer's "Flow text" choice for PDF pages: on by default, remembered on this device. A blocked or
 * empty storage gives the default; a failed write keeps the choice for this page view only.
 */
export function useFlowText(): [boolean, (value: boolean) => void] {
  const [flow, setFlowState] = useState(storedChoice);
  const setFlow = useCallback((value: boolean): void => {
    setFlowState(value);
    try {
      window.localStorage.setItem(FLOW_TEXT_STORAGE_KEY, value ? '1' : '0');
    } catch {
      // not remembered on this device
    }
  }, []);
  return [flow, setFlow];
}
