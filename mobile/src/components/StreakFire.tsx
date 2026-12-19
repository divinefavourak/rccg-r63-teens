import { memo } from 'react';
import { Image } from 'expo-image';

import { fireTier } from '../data/fireTiers';
import { useReduceMotionPreference } from './Flame';

/**
 * The 3D fire, in the colour the streak has reached (`data/fireTiers.ts`).
 * Decorative, like every 3D object: the number beside it does the talking.
 * Glory and Eternal are animated; with reduce motion on they hold still.
 */
export const StreakFire = memo(function StreakFire({ days, size }: { days: number | null | undefined; size: number }) {
  const reduceMotion = useReduceMotionPreference();
  return (
    <Image
      source={fireTier(days).icon}
      autoplay={!reduceMotion}
      contentFit="contain"
      cachePolicy="memory-disk"
      transition={0}
      accessible={false}
      style={{ width: size, height: size }}
    />
  );
});
