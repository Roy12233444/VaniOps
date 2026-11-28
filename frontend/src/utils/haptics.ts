export type HapticPatternName = 'tap' | 'success' | 'warning' | 'error';

export const HAPTIC_PATTERNS: Record<HapticPatternName, number | number[]> = {
  tap: 12,
  success: [16, 40, 24],
  warning: [25, 35, 25],
  error: [35, 30, 35, 30, 45],
};

export interface VibrateCapableNavigator {
  vibrate?: (pattern: number | number[]) => boolean;
}

/**
 * Triggers tactile haptic feedback via the Web Vibration API (`navigator.vibrate`).
 * Fails silently and returns `false` on unsupported browsers or desktop devices.
 */
export function triggerHaptic(
  kind: HapticPatternName,
  nav: VibrateCapableNavigator | undefined = typeof navigator !== 'undefined'
    ? navigator
    : undefined
): boolean {
  if (!nav || typeof nav.vibrate !== 'function') {
    return false;
  }
  const pattern = HAPTIC_PATTERNS[kind];
  try {
    return Boolean(nav.vibrate(pattern));
  } catch {
    return false;
  }
}
