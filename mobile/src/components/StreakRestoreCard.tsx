import { Text, View } from 'react-native';

import { useRestoreStreak, useStreakRestore } from '../api/queries';
import { Button } from '../ui/Button';
import { PopCard, PopEyebrow } from '../ui/cards';
import { StreakFire } from './StreakFire';

/**
 * "Your streak is waiting": shown on Today to a teen whose run ended on a day
 * no devotional went out, and to nobody else. The server decides who that is
 * (`progress.services.restore_offer`).
 *
 * The words put the missing day on us, never on the teen (12-gamification.md).
 */
export function StreakRestoreCard() {
  const offer = useStreakRestore();
  const restore = useRestoreStreak();
  const length = offer.data?.length ?? null;

  if (restore.data?.restored) {
    const now = restore.data.current_length;
    return (
      <PopCard colour="lime" className="w-full flex-row items-center gap-3">
        <StreakFire days={now} size={56} />
        <View className="flex-1 gap-1" accessibilityLiveRegion="polite">
          <Text className="font-ui-b text-[17px] leading-6 text-pop-on">
            Your {now}-day streak is back
          </Text>
          <Text className="font-ui text-[14px] leading-5 text-pop-on">Right where you left it.</Text>
        </View>
      </PopCard>
    );
  }
  if (length === null) return null;

  return (
    <PopCard colour="lime" className="w-full gap-3">
      <View className="flex-row items-center gap-3">
        <StreakFire days={length} size={56} />
        <View className="flex-1 gap-1">
          <PopEyebrow>Streak restore</PopEyebrow>
          <Text className="font-ui-b text-[17px] leading-6 text-pop-on">
            Your {length}-day streak is waiting
          </Text>
        </View>
      </View>
      <Text className="font-ui text-[14px] leading-5 text-pop-on">
        {restore.isError
          ? 'That didn’t go through. Check your connection, then try again.'
          : `We had no devotional on ${dayNames(offer.data?.days ?? [])}. That’s on us, so it doesn’t count.`}
      </Text>
      <Button label="Restore my streak" onPress={() => restore.mutate()} loading={restore.isPending} />
    </PopCard>
  );
}

/** "31 December", or "31 December and 1 January". */
function dayNames(days: string[]): string {
  return days
    .map((iso) =>
      new Date(`${iso}T00:00:00`).toLocaleDateString('en-GB', { day: 'numeric', month: 'long' }),
    )
    .join(' and ');
}
