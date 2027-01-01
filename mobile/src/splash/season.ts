import AsyncStorage from '@react-native-async-storage/async-storage';

/**
 * Whether this launch opens with the New Year animation.
 *
 * The first opening of each day from 1 to 7 January 2027: long enough for
 * everyone to meet it, and never twice in a day, because it runs about three
 * seconds longer than the usual one. After that it retires by itself. The
 * year is fixed because the artwork is: a 6 that turns into a 7.
 */
const KEY = 'faithtribe.newyear2027';
const LAST_DAY = 7;

/** "2027-01-03" in the season, by the phone's own calendar, or null outside it. */
function seasonDay(now = new Date()): string | null {
  const inSeason = now.getFullYear() === 2027 && now.getMonth() === 0 && now.getDate() <= LAST_DAY;
  return inSeason ? `2027-01-0${now.getDate()}` : null;
}

/** False at once outside the season, so an ordinary launch waits for nothing. */
export function mayGreetNewYear(): boolean {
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
