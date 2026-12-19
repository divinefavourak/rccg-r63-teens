import { fireStyle, fireTier } from './fireTiers';

/** The still fire, in the colour the streak has reached (fireTiers.ts). Decorative. */
const StreakFire = ({ days, size }: { days: number; size: number }) => {
    const fire = fireStyle(fireTier(days));
    return (
        <img
            src="/img/fire-celebrate-still.webp"
            alt=""
            aria-hidden
            width={size}
            height={size}
            className={`shrink-0 select-none ${fire.className ?? ''}`}
            style={fire.filter ? { filter: fire.filter } : undefined}
            draggable={false}
        />
    );
};

export default StreakFire;
