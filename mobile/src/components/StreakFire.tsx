import { memo } from 'react';
import { Image } from 'expo-image';

import { fireTier } from '../data/fireTiers';

/**
 * The 3D fire, in the colour the streak has reached (`data/fireTiers.ts`).
 * Decorative, like every 3D object: the number beside it does the talking.
 */
export const StreakFire = memo(function StreakFire({ days, size }: { days: number | null | undefined; size: number }) {
  return (
    <Image
      source={fireTier(days).icon}
      contentFit="contain"
      cachePolicy="memory-disk"
      transition={0}
      accessible={false}
      style={{ width: size, height: size }}
    />
  );
});
