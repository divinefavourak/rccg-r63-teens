import { useCallback, useEffect, useState } from 'react';
import { AppState } from 'react-native';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { useFocusEffect } from 'expo-router';

/**
 * The New Year season: 1 to 7 January 2027. All week Today is dressed for it
 * (`components/NewYear.tsx`), and the first opening of each day plays the
 * launch animation: never twice in a day, because it runs about three seconds
 * longer than the usual one. On the 8th everything retires by itself. The year
 * is fixed because the artwork is: a 6 that turns into a 7.
 */
const KEY = 'faithtribe.newyear2027';
const LAST_DAY = 7;

/** "2027-01-03" in the season, by the phone's own calendar, or null outside it. */
function seasonDay(now = new Date()): string | null {
  const inSeason = now.getFullYear() === 2027 && now.getMonth() === 0 && now.getDate() <= LAST_DAY;
  return inSeason ? `2027-01-0${now.getDate()}` : null;
}

/** Known at once, so an ordinary launch waits for nothing. */
export function isNewYearSeason(): boolean {
  return seasonDay() !== null;
}

export async function shouldGreetNewYear(): Promise<boolean> {
  const day = seasonDay();
  if (!day) return false;
  try {
    return (await AsyncStorage.getItem(KEY)) !== day;
  } catch {
    return false;
  }
}

export function markNewYearGreeted(): void {
  const day = seasonDay();
  if (!day) return;
  AsyncStorage.setItem(KEY, day).catch(() => {
    // Worst case it plays once more today.
  });
}

/**
 * The season, for a screen. Asked again whenever the screen or the app comes
 * back to the front, so an app left open over the 7th takes its bunting down.
 */
export function useNewYearSeason(): boolean {
  const [season, setSeason] = useState(isNewYearSeason);
  const check = useCallback(() => setSeason(isNewYearSeason()), []);
  useFocusEffect(check);
  useEffect(() => {
    const subscription = AppState.addEventListener('change', (state) => {
      if (state === 'active') check();
    });
    return () => subscription.remove();
  }, [check]);
  return season;
}
