import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { AnimatePresence, m, useIsPresent, useMotionValue, useReducedMotion, useTransform } from 'framer-motion';
import trophyImg from '../../assets/site/objects/trophy.webp';
import {
    fireBefore,
    fireStyle,
    fireTier,
    milestoneFor,
    SPAN_WORDS,
    startsFire,
    yearsWords,
    type FireTier,
    type Milestone,
} from './fireTiers';
import { EASE_OUT } from './motion';
import { playLand, playTick, warmStreakSounds } from './streakSounds';

/*
  The streak moment after "Mark as read". Meant to be felt, not glanced at.
  The same moment as the app's (mobile/src/components/DoneCelebration.tsx); the
  user's call (2026-12-03) that it may be a show, as 09-design-principles.md
  now records.

    1. The screen goes dark and warm; the flame drops in on a spring over its
       coals, under "DONE FOR TODAY".
    2. The number COUNTS UP from 0 to today's streak, fast then slowing, each
       step a pulse, a rising tick sound and (on Android) a buzz, the flame and
       glow growing as it climbs.
    3. On the last number it slams in: the screen shakes, the flame flares,
       sparks burst, two shockwaves roll away, a whoosh-and-chime plays.
    4. "day streak", this week's days (today's catches fire), a line for the
       milestone, and Continue rise into place.

  The fire's colour follows the streak (fireTiers.ts). Every 10th day is a
  milestone: on a day that reaches a new colour the flame lands in its old
  colour and bursts into the new one, wings unfurl round it and the new fire
  is named; on the other tens a trophy rises beside it. A whole year (365,
  730 …) has its own: the sky fills with stars, and twelve stars, one for each
  month, light round the flame one by one, each with a rising tick, then turn
  slowly together. One month (30) waxes a moon from crescent to full beside
  the flame, a tick a week; three months (90) draw a ring round the flame in
  three arcs, a tick a month; six months (180) fan six rays of a rising sun
  over it, a tick a month.

  It stays until Continue or Escape. A click during the count skips to the
  landing. With "reduce motion" on there is no count, shake, burst or spring;
  the final state fades in with a still flame. That is decided here from
  useReducedMotion, not left to MotionRoot, so it holds wherever this is used.

  It is a modal dialog: rendered into <body>, with the app root `inert` behind
  it (as ConsoleLayout does for its drawer), focus moved into it on open and
  given back on close. If what opened it is gone or disabled (Mark as read is,
  once the day is read), focus goes to the page's <main>.
*/

const FIRE = '/img/fire-celebrate.webp';
const FIRE_STILL = '/img/fire-celebrate-still.webp';

const COUNT_START = 520;
const countDuration = (n: number) => Math.min(1800, 700 + n * 110);
const POP = { type: 'spring', damping: 9, stiffness: 170, mass: 0.9 } as const;

const FLAME = 176;
const STAGE_W = 320;
const STAGE_H = 230;
const GLOW = 340;
const GLOW_CY = STAGE_H - FLAME * 0.42;
const FLAME_CY = STAGE_H - FLAME * 0.45;

const MILESTONES = new Set([7, 14, 30, 60, 100, 365]);

const message = (days: number, milestone: Milestone, unlocked: boolean) => {
    if (days === 1) return 'Day one. Every fire starts with a spark.';
    if (days === 7) return 'A whole week! God sees it. 🌱';
    if (milestone?.kind === 'year') {
        const fire = unlocked ? ` And a new fire: ${milestone.tier.name}.` : '';
        return milestone.years === 1
            ? `365 days. A whole year of showing up.${fire} God sees it. 🌱`
            : `${days} days. ${milestone.years} whole years of showing up.${fire} God sees it. 🌱`;
    }
    if (milestone?.kind === 'month') return '30 days. A whole month of showing up. God sees it. 🌱';
    if (milestone?.kind === 'quarter') return '90 days. Three months, a whole season of showing up. God sees it. 🌱';
    if (milestone?.kind === 'half') return '180 days. Half a year of showing up. God sees it. 🌱';
    if (milestone?.kind === 'new-fire') return `${days} days in a row. Your fire burns a new colour. God sees it. 🌱`;
    if (milestone || MILESTONES.has(days)) return `${days} days of showing up. God sees it. 🌱`;
    return 'Come back tomorrow to keep it burning.';
};

const vibrate = (pattern: number | number[]) => {
    if (typeof navigator !== 'undefined') navigator.vibrate?.(pattern);
};

const EMBERS = Array.from({ length: 10 }, (_, i) => ({
    x: ((i * 37) % 70) - 35,
    rise: 140 + ((i * 53) % 70),
    sway: 7 + ((i * 5) % 9),
    phase: i * 1.3,
    size: 3 + (i % 3),
    delay: 0.3 + i * 0.17,
    duration: 1.3 + ((i * 211) % 700) / 1000,
}));

const BURST = Array.from({ length: 22 }, (_, i) => ({
    angle: (i / 22) * Math.PI * 2 + (i % 2 ? 0.12 : -0.1),
    distance: 110 + ((i * 47) % 70),
    size: 4 + (i % 4),
}));

const STEPS = [0, 0.25, 0.5, 0.75, 1];

const dotStyle = (size: number, color: string) => ({
    left: STAGE_W / 2 - size / 2,
    top: FLAME_CY - size / 2,
    width: size,
    height: size,
    backgroundColor: color,
    boxShadow: `0 0 6px 1px ${color}`,
});

/** One wing, drawn reaching right from its root at (0, 70). */
const WING =
    'M0 70 C14 34 54 6 112 4 C100 14 94 19 88 25 C104 24 114 27 120 32 C104 38 94 42 86 46 C100 48 108 53 112 60 C96 62 84 63 74 66 C84 72 88 79 88 88 C72 85 58 82 48 82 C52 90 52 98 48 106 C30 96 14 86 0 70 Z';
const WING_W = 124;
const WING_H = 110;
/** The wings' roots sit either side of the flame, a little above its middle. */
const WING_GAP = 34;
const WING_TOP = STAGE_H - FLAME * 0.62 - 70;

const WING_SPRING = { type: 'spring', damping: 11, stiffness: 120, delay: 0.12 } as const;

/** Wings for a new colour of fire: they unfurl out of the flame, then beat slowly. */
const Wings = ({ tier, still }: { tier: FireTier; still: boolean }) => (
    <>
        {([1, -1] as const).map((dir) => (
            // Both are the same wing reaching right; the left one is mirrored
            // by its negative scaleX about the same root.
            <m.div
                key={dir}
                className="absolute"
                style={{
                    left: STAGE_W / 2 + dir * WING_GAP,
                    top: WING_TOP,
                    width: WING_W,
                    height: WING_H,
                    // Hinge at the root, where the wing meets the flame.
                    transformOrigin: '0px 70px',
                }}
                initial={
                    still
                        ? { opacity: 0, scaleX: dir }
                        : { opacity: 0, scaleX: dir * 0.2, scaleY: 0.4, rotate: dir * -40 }
                }
                animate={{ opacity: 1, scaleX: dir, scaleY: 1, rotate: 0 }}
                transition={still ? { duration: 0.24 } : { ...WING_SPRING, opacity: { duration: 0.2, delay: 0.12 } }}
            >
                <m.div
                    className="h-full w-full"
                    style={{ transformOrigin: '0px 70px' }}
                    animate={still ? undefined : { rotate: [0, -10, 0] }}
                    transition={{ duration: 2.2, ease: 'easeInOut', repeat: Infinity, delay: 0.9 }}
                >
                    <svg width={WING_W} height={WING_H} aria-hidden>
                        <defs>
                            <linearGradient id={`wing-${dir}`} x1="0" y1="1" x2="1" y2="0">
                                <stop offset="0" stopColor={tier.accent} />
                                <stop offset="1" stopColor="#FFFFFF" />
                            </linearGradient>
                        </defs>
                        <path d={WING} fill={`url(#wing-${dir})`} />
                    </svg>
                </m.div>
            </m.div>
        ))}
    </>
);

/** A four-pointed star, in a 16 × 16 box. */
const STAR = 'M8 0 C9 5 11 7 16 8 C11 9 9 11 8 16 C7 11 5 9 0 8 C5 7 7 5 8 0 Z';
const MONTHS = 12;
const RING_R = 88;
const RING_CY = FLAME_CY - 16;
/** When the first month's star lights, after the landing (s), and the gap between months. */
const MONTH_START = 0.35;
const MONTH_GAP = 0.14;

/** The night sky behind a year: small stars that fade in and twinkle. */
const SKY = Array.from({ length: 26 }, (_, i) => ({
    // A low-discrepancy (R2) spread: even, but with no rows or diagonals.
    x: -30 + ((i * 0.7548777) % 1) * 380,
    y: -50 + ((i * 0.5698403) % 1) * 250,
    size: 2 + (i % 3),
    delay: 0.1 + ((i * 7) % 13) * 0.06,
    period: 1.4 + ((i * 13) % 9) * 0.2,
}));

/**
 * A whole year: the sky fills with stars, then twelve stars, one for each
 * month, light round the flame one by one and turn slowly together.
 */
const YearRing = ({ tier, still }: { tier: FireTier; still: boolean }) => (
    <>
        {SKY.map((star, i) => (
            <m.span
                key={`sky-${i}`}
                className="absolute rounded-full bg-white"
                style={{ left: star.x, top: star.y, width: star.size, height: star.size }}
                initial={{ opacity: 0 }}
                animate={still ? { opacity: 0.6 } : { opacity: [0, 0.9, 0.25, 0.9] }}
                transition={
                    still
                        ? { duration: 0.24 }
                        : { duration: star.period, delay: star.delay, repeat: Infinity, repeatType: 'mirror' }
                }
            />
        ))}
        <m.div
            className="absolute"
            style={{ left: STAGE_W / 2 - RING_R - 10, top: RING_CY - RING_R - 10, width: RING_R * 2 + 20, height: RING_R * 2 + 20 }}
            animate={still ? undefined : { rotate: 360 }}
            transition={{ duration: 60, ease: 'linear', repeat: Infinity, delay: MONTH_START + MONTHS * MONTH_GAP }}
        >
            {Array.from({ length: MONTHS }, (_, i) => {
                // January at the top, round clockwise.
                const angle = (i / MONTHS) * Math.PI * 2 - Math.PI / 2;
                const size = i % 3 === 0 ? 20 : 15;
                return (
                    <m.svg
                        key={i}
                        width={size}
                        height={size}
                        viewBox="0 0 16 16"
                        aria-hidden
                        className="absolute"
                        style={{
                            left: RING_R + 10 + Math.cos(angle) * RING_R - size / 2,
                            top: RING_R + 10 + Math.sin(angle) * RING_R - size / 2,
                            filter: `drop-shadow(0 0 6px ${tier.accent})`,
                        }}
                        initial={{ opacity: 0, scale: still ? 1 : 0 }}
                        animate={{ opacity: 1, scale: 1, rotate: still ? 0 : [0, 90] }}
                        transition={
                            still
                                ? { duration: 0.24 }
                                : { ...POP, delay: MONTH_START + i * MONTH_GAP, rotate: { duration: 0.5, delay: MONTH_START + i * MONTH_GAP } }
                        }
                    >
                        <path d={STAR} fill={i % 3 === 0 ? '#FFFFFF' : tier.accent} />
                    </m.svg>
                );
            })}
        </m.div>
    </>
);

/** The beats of each stretch of time: how many, when the first falls after the landing (s), and the gap. */
const BEATS = {
    month: { n: 4, start: 0.35, gap: 0.32 },
    quarter: { n: 3, start: 0.3, gap: 0.45 },
    half: { n: 6, start: 0.3, gap: 0.2 },
    year: { n: MONTHS, start: MONTH_START, gap: MONTH_GAP },
} as const;
type Span = keyof typeof BEATS;

const MOON = 64;

/** One month: a moon beside the flame waxes from a thin crescent to full, a week at a time. */
const Moon = ({ still }: { still: boolean }) => {
    const { n, start, gap } = BEATS.month;
    return (
        <m.div
            className="absolute"
            style={{ left: STAGE_W / 2 - 150, top: 8, width: MOON, height: MOON }}
            initial={{ opacity: 0, scale: still ? 1 : 0.6, y: still ? 0 : 20 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            transition={still ? { duration: 0.24 } : { ...POP, delay: 0.1 }}
        >
            <m.div
                className="absolute -inset-6 rounded-full"
                style={{ background: 'radial-gradient(closest-side, rgba(255,246,214,0.45), rgba(255,246,214,0))' }}
                initial={{ opacity: 0.2 }}
                animate={{ opacity: 1 }}
                transition={{ duration: still ? 0.24 : n * gap, delay: still ? 0 : start }}
            />
            <div className="absolute inset-0 overflow-hidden rounded-full bg-[#FFF6D6]">
                <span className="absolute left-[14px] top-[18px] size-3 rounded-full bg-black/[0.07]" />
                <span className="absolute left-[34px] top-[36px] size-[18px] rounded-full bg-black/[0.06]" />
                <span className="absolute left-[38px] top-[12px] size-2 rounded-full bg-black/[0.07]" />
                {/* The night's shadow, slid off a week at a time: crescent, half, gibbous, full. */}
                <m.span
                    className="absolute inset-0 rounded-full bg-[#110B07]"
                    initial={{ x: still ? -MOON - 4 : -12 }}
                    animate={{ x: -MOON - 4 }}
                    transition={still ? { duration: 0 } : { duration: n * gap, delay: start, ease: 'easeInOut' }}
                />
            </div>
        </m.div>
    );
};

/** An arc of a circle centred on (c, c), from angle a0 to a1 (degrees, 0 = up, clockwise). */
const arc = (c: number, r: number, a0: number, a1: number) => {
    const point = (a: number) => {
        const t = ((a - 90) * Math.PI) / 180;
        return `${c + r * Math.cos(t)} ${c + r * Math.sin(t)}`;
    };
    return `M ${point(a0)} A ${r} ${r} 0 ${a1 - a0 > 180 ? 1 : 0} 1 ${point(a1)}`;
};

/** Three months: a ring drawn round the flame in three arcs, one a month, that pulses once whole. */
const SeasonRing = ({ tier, still }: { tier: FireTier; still: boolean }) => {
    const { n, start, gap } = BEATS.quarter;
    const box = RING_R * 2 + 20;
    const c = box / 2;
    return (
        <m.svg
            width={box}
            height={box}
            aria-hidden
            className="absolute"
            style={{ left: STAGE_W / 2 - c, top: RING_CY - c, filter: `drop-shadow(0 0 8px ${tier.accent})` }}
            animate={still ? undefined : { scale: [1, 1.06, 1] }}
            transition={{ duration: 1.6, delay: start + n * gap, repeat: Infinity, repeatDelay: 0.6, ease: 'easeInOut' }}
        >
            <circle cx={c} cy={c} r={RING_R} fill="none" stroke="rgba(255,255,255,0.1)" strokeWidth={6} />
            {Array.from({ length: n }, (_, i) => (
                <m.path
                    key={i}
                    d={arc(c, RING_R, i * 120 + 6, i * 120 + 114)}
                    fill="none"
                    stroke={i === n - 1 ? '#FFFFFF' : tier.accent}
                    strokeWidth={6}
                    strokeLinecap="round"
                    initial={{ pathLength: still ? 1 : 0, opacity: still ? 0 : 1 }}
                    animate={{ pathLength: 1, opacity: 1 }}
                    transition={
                        still
                            ? { duration: 0.24 }
                            : { duration: gap * 0.9, delay: start + i * gap, ease: 'easeOut' }
                    }
                />
            ))}
        </m.svg>
    );
};

const RAY_D = 84;
const RAY_LEN = 46;
const RAY_CY = FLAME_CY - 10;

/** Six months: six rays of a rising sun fan out over the flame, one a month, then shine. */
const SunRays = ({ tier, still }: { tier: FireTier; still: boolean }) => {
    const { n, start, gap } = BEATS.half;
    return (
        <>
            {Array.from({ length: n }, (_, i) => {
                // Left to right across the top half: -75° … 75°.
                const angle = -75 + i * 30;
                return (
                    <div
                        key={i}
                        className="absolute"
                        style={{ left: STAGE_W / 2, top: RAY_CY, width: 0, height: 0, transform: `rotate(${angle}deg)` }}
                    >
                        <m.div
                            className="absolute rounded-full"
                            style={{
                                left: -5,
                                top: -(RAY_D + RAY_LEN),
                                width: 10,
                                height: RAY_LEN,
                                transformOrigin: '50% 100%',
                                background: `linear-gradient(to top, ${tier.accent}, #FFFFFF)`,
                                boxShadow: `0 0 10px ${tier.accent}`,
                            }}
                            initial={{ scaleY: still ? 1 : 0, opacity: still ? 0 : 1 }}
                            animate={still ? { scaleY: 1, opacity: 1 } : { scaleY: 1, opacity: [1, 1, 0.55, 1] }}
                            transition={
                                still
                                    ? { duration: 0.24 }
                                    : {
                                          scaleY: { ...POP, delay: start + i * gap },
                                          opacity: {
                                              duration: 2,
                                              times: [0, 0.4, 0.7, 1],
                                              delay: start + n * gap,
                                              repeat: Infinity,
                                          },
                                      }
                            }
                        />
                    </div>
                );
            })}
        </>
    );
};

/** A trophy that rises beside the flame on the other tens. */
const Trophy = ({ still }: { still: boolean }) => (
    <m.img
        src={trophyImg}
        alt=""
        width={84}
        height={84}
        className="absolute select-none"
        style={{ left: STAGE_W / 2 + 46, top: 6 }}
        draggable={false}
        initial={still ? { opacity: 0 } : { opacity: 0, y: 40, scale: 0.4, rotate: -20 }}
        animate={{ opacity: 1, y: 0, scale: 1, rotate: 0 }}
        transition={still ? { duration: 0.24 } : { ...POP, delay: 0.18 }}
    />
);

const DAY_LETTERS = ['S', 'M', 'T', 'W', 'T', 'F', 'S'];

/** This week, Sunday first: a streak of N ending today covers today and the N − 1 days before. */
const Week = ({ days, lit, tier }: { days: number; lit: boolean; tier: FireTier }) => {
    const fire = fireStyle(tier);
    const today = new Date().getDay();
    return (
        <div className="mt-[22px] flex w-full justify-between rounded-[20px] border border-[rgba(255,200,87,0.18)] bg-white/[0.06] px-3.5 py-3">
            {DAY_LETTERS.map((letter, i) => {
                const isToday = i === today;
                const done = i < today && today - i < days;
                return (
                    <div key={i} className="flex flex-col items-center gap-1.5">
                        <span
                            className={`text-xs font-bold ${isToday ? '' : 'text-white/55'}`}
                            style={isToday ? { color: tier.accent } : undefined}
                        >
                            {letter}
                        </span>
                        <span
                            className={`relative flex h-9 w-9 items-center justify-center rounded-full border-2 ${
                                done ? '' : 'border-white/15'
                            }`}
                            style={done ? { borderColor: tier.accent, backgroundColor: tier.accent } : undefined}
                        >
                            {done && (
                                <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden>
                                    <path
                                        d="M3.5 8.5l3 3 6-7"
                                        stroke="#1C1916"
                                        strokeWidth="2.4"
                                        fill="none"
                                        strokeLinecap="round"
                                        strokeLinejoin="round"
                                    />
                                </svg>
                            )}
                            {isToday && (
                                <m.span
                                    className="absolute -inset-0.5 flex items-center justify-center rounded-full border-2 bg-white/[0.12]"
                                    style={{ borderColor: tier.accent }}
                                    initial={{ opacity: 0, scale: 0 }}
                                    animate={lit ? { opacity: 1, scale: 1 } : { opacity: 0, scale: 0 }}
                                    transition={{ ...POP, delay: 0.22 }}
                                >
                                    <img
                                        src={FIRE}
                                        alt=""
                                        width={24}
                                        height={24}
                                        className={fire.className}
                                        style={fire.filter ? { filter: fire.filter } : undefined}
                                    />
                                </m.span>
                            )}
                        </span>
                    </div>
                );
            })}
        </div>
    );
};

type Props = {
    open: boolean;
    /** The streak after this reading; when unknown, it just says done. */
    streak: number | null;
    /**
     * The streak before this reading, when known. It decides what the reading
     * achieved: 9 → 11 still unlocks Golden Fire, and a second reading on a day
     * already counted (10 → 10) celebrates nothing again.
     */
    previous?: number | null;
    onClose: () => void;
    /** True where the moment can come (a signed-in reader): fetch the flame and sounds now. */
    warm?: boolean;
};

let warmed = false;
const warmFire = () => {
    if (warmed || typeof window === 'undefined') return;
    warmed = true;
    const img = new Image();
    img.decoding = 'async';
    img.src = FIRE;
};

const Moment = ({
    streak,
    previous,
    onClose,
    still,
}: {
    streak: number | null;
    previous: number | null | undefined;
    onClose: () => void;
    still: boolean;
}) => {
    const days = streak && streak > 0 ? streak : null;
    const tier = fireTier(days);
    const milestone = milestoneFor(days, previous);
    const unlocked = startsFire(days, previous);
    /** On a new-fire day the flame starts in the old colour and changes on landing. */
    const before = fireBefore(days, previous);
    const [shown, setShown] = useState(still && days ? days : 0);
    const [landed, setLanded] = useState(still || !days);
    const skip = useRef<(() => void) | null>(null);
    const continueRef = useRef<HTMLButtonElement>(null);
    const dialogRef = useRef<HTMLDivElement>(null);

    // Modal: focus in, the page behind inert, focus back out on close.
    useEffect(() => {
        const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
        const root = document.getElementById('root');
        root?.setAttribute('inert', '');
        dialogRef.current?.focus({ preventScroll: true });
        return () => {
            root?.removeAttribute('inert');
            // <body> means nothing had focus (Mark as read disables itself first), so
            // it is no place to return to.
            const usable =
                opener && opener !== document.body && opener.isConnected && !(opener as HTMLButtonElement).disabled;
            if (usable) {
                opener.focus({ preventScroll: true });
                return;
            }
            const main = document.querySelector('main');
            if (main) {
                main.setAttribute('tabindex', '-1');
                main.focus({ preventScroll: true });
            }
        };
    }, []);

    const build = useMotionValue(still ? 1 : 0);
    const flameScale = useTransform(build, (b) => 0.92 + 0.12 * b);
    const glowOpacity = useTransform(build, (b) => 0.6 + 0.4 * b);
    const glowScale = useTransform(build, (b) => 0.9 + 0.2 * b);

    // The count, from 0 up to today's streak.
    useEffect(() => {
        if (!days || still) return;
        let raf = 0;
        let start: number | null = null;
        let last = 0;
        let lastBuzz = 0;
        const duration = countDuration(days);
        const finish = () => {
            window.clearTimeout(timer);
            cancelAnimationFrame(raf);
            skip.current = null;
            build.set(1);
            setShown(days);
            setLanded(true);
        };
        const step = (now: number) => {
            if (start == null) start = now;
            const p = Math.min(1, (now - start) / duration);
            const eased = 1 - Math.pow(1 - p, 3);
            build.set(eased);
            const n = p >= 1 ? days : Math.min(days - 1, Math.floor(eased * days));
            if (n !== last) {
                last = n;
                setShown(n);
                if (n < days && now - lastBuzz > 45) {
                    lastBuzz = now;
                    playTick(eased);
                    vibrate(6);
                }
            }
            if (p < 1) raf = requestAnimationFrame(step);
            else finish();
        };
        const timer = window.setTimeout(() => {
            raf = requestAnimationFrame(step);
        }, COUNT_START);
        skip.current = finish;
        return () => {
            window.clearTimeout(timer);
            cancelAnimationFrame(raf);
            skip.current = null;
        };
    }, [days, still, build]);

    // The landing.
    useEffect(() => {
        if (!landed) return;
        if (days) {
            playLand();
            vibrate([40, 50, 70]);
        }
        continueRef.current?.focus({ preventScroll: true });
    }, [landed, days]);

    // A stretch of time: a rising tick on each beat (a week of the month, a
    // month of the season, the half year or the year).
    const span: Span | null = milestone && milestone.kind in BEATS ? (milestone.kind as Span) : null;
    // False once Continue or Escape starts the exit: no beat plays while it fades out.
    const present = useIsPresent();
    useEffect(() => {
        if (!landed || !span || still || !present) return;
        const { n, start, gap } = BEATS[span];
        const timers = Array.from({ length: n }, (_, i) =>
            window.setTimeout(
                () => {
                    playTick(i / (n - 1));
                    vibrate(8);
                },
                (start + i * gap) * 1000 + 120,
            ),
        );
        return () => timers.forEach((t) => window.clearTimeout(t));
    }, [landed, span, still, present]);

    useEffect(() => {
        const onKey = (event: KeyboardEvent) => {
            // Continue is the dialog's only control, so Tab stays on it (or on
            // the dialog itself while the count runs).
            if (event.key === 'Tab') {
                event.preventDefault();
                const button = continueRef.current;
                (button && !button.disabled ? button : dialogRef.current)?.focus({ preventScroll: true });
                return;
            }
            if (event.key !== 'Escape') return;
            if (skip.current) skip.current();
            else onClose();
        };
        window.addEventListener('keydown', onKey);
        return () => window.removeEventListener('keydown', onKey);
    }, [onClose]);

    const blast = landed && !!days && !still;
    /** The fire on screen: the old one until the landing on a new-fire day. */
    const lit = landed ? tier : before;
    const litFire = fireStyle(lit);

    return (
        <m.div
            ref={dialogRef}
            role="dialog"
            aria-modal="true"
            aria-label="Done for today"
            tabIndex={-1}
            onClick={() => skip.current?.()}
            className="fixed inset-0 z-[60] overflow-y-auto bg-[rgba(16,10,6,0.96)] outline-none"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0, transition: { duration: 0.26, ease: EASE_OUT } }}
            transition={{ duration: 0.22, ease: EASE_OUT }}
        >
            {/* Centred when there is room; scrolls (Continue still reachable) when there is not. */}
            <div className="flex min-h-full flex-col items-center justify-center px-6 py-8">
                <p className="mb-1 text-[13px] font-bold tracking-[2.4px] text-[rgba(255,227,163,0.85)]">
                    DONE FOR TODAY
                </p>

                <m.div
                    aria-hidden
                    className="pointer-events-none relative"
                    style={{ width: STAGE_W, height: STAGE_H }}
                    animate={blast ? { x: [0, 9, -9, 6, -5, 3, -2, 0] } : { x: 0 }}
                    transition={{ duration: 0.32, ease: 'linear' }}
                >
                    {/* Glow: grows with the count, breathes, flares on landing. */}
                    <m.div
                        className="absolute"
                        style={{
                            left: (STAGE_W - GLOW) / 2,
                            top: GLOW_CY - GLOW / 2,
                            width: GLOW,
                            height: GLOW,
                            opacity: glowOpacity,
                            scale: glowScale,
                        }}
                    >
                        <m.div
                            className="h-full w-full rounded-full"
                            style={{
                                background: `radial-gradient(closest-side, ${lit.glow[0]}9E 0%, ${lit.glow[1]}42 40%, ${lit.glow[2]}00 100%)`,
                                transition: 'background 0.3s',
                            }}
                            initial={{ opacity: 0, scale: 0.7 }}
                            animate={blast ? { opacity: 1, scale: [1, 1.18, 1] } : { opacity: 1, scale: 1 }}
                            transition={
                                blast ? { duration: 0.8, times: [0, 0.15, 1] } : { duration: 0.4, ease: EASE_OUT }
                            }
                        />
                    </m.div>

                    {/* Coals. */}
                    <m.div
                        className="absolute"
                        style={{
                            left: (STAGE_W - 200) / 2,
                            top: STAGE_H - 28,
                            width: 200,
                            height: 40,
                            background: `radial-gradient(closest-side, ${lit.glow[1]}BF 0%, ${lit.glow[2]}40 55%, ${lit.glow[2]}00 100%)`,
                            transition: 'background 0.3s',
                        }}
                        initial={{ opacity: 0 }}
                        animate={{ opacity: 1 }}
                        transition={{ duration: 0.3 }}
                    />

                    {blast &&
                        [0, 0.14].map((delay) => (
                            <m.div
                                key={delay}
                                className="absolute rounded-full border-[3px]"
                                style={{
                                    borderColor: tier.accent,
                                    left: STAGE_W / 2 - 85,
                                    top: GLOW_CY - 85,
                                    width: 170,
                                    height: 170,
                                }}
                                initial={{ opacity: 0.7, scale: 0.4 }}
                                animate={{ opacity: 0, scale: 2 }}
                                transition={{ duration: 0.75, delay, ease: EASE_OUT }}
                            />
                        ))}

                    {landed && days && milestone?.kind === 'year' && <YearRing tier={tier} still={still} />}
                    {landed && days && milestone?.kind === 'month' && <Moon still={still} />}
                    {landed && days && milestone?.kind === 'quarter' && <SeasonRing tier={tier} still={still} />}
                    {landed && days && milestone?.kind === 'half' && <SunRays tier={tier} still={still} />}
                    {landed && days && milestone?.kind === 'new-fire' && <Wings tier={tier} still={still} />}
                    {landed && days && milestone?.kind === 'ten' && <Trophy still={still} />}

                    {/* The flame: drops in on a spring, grows with the count, flares on landing. */}
                    <m.div
                        className="absolute origin-bottom"
                        style={{
                            left: (STAGE_W - FLAME) / 2,
                            top: STAGE_H - FLAME,
                            width: FLAME,
                            height: FLAME,
                        }}
                        initial={still ? { opacity: 0 } : { opacity: 0, y: -60, scale: 0.3 }}
                        animate={{ opacity: 1, y: 0, scale: 1 }}
                        transition={
                            still
                                ? { duration: 0.24, ease: EASE_OUT }
                                : {
                                      ...POP,
                                      delay: 0.08,
                                      opacity: { duration: 0.2, delay: 0.08 },
                                  }
                        }
                    >
                        <m.div className="h-full w-full origin-bottom" style={{ scale: flameScale }}>
                            <m.img
                                src={still ? FIRE_STILL : FIRE}
                                alt=""
                                width={FLAME}
                                height={FLAME}
                                draggable={false}
                                className={`h-full w-full origin-bottom select-none ${litFire.className ?? ''}`}
                                style={{ filter: litFire.filter, transition: 'filter 0.3s' }}
                                animate={blast ? { scale: [1, 1.16, 1] } : { scale: 1 }}
                                transition={{
                                    duration: 0.8,
                                    times: [0, 0.15, 1],
                                    ease: 'easeOut',
                                }}
                            />
                        </m.div>
                    </m.div>

                    {!still &&
                        EMBERS.map((e, i) => (
                            <m.span
                                key={i}
                                className="absolute rounded-full"
                                style={dotStyle(e.size, before.sparks[i % before.sparks.length])}
                                initial={{ opacity: 0 }}
                                animate={{
                                    opacity: [0, 1, 1, 0],
                                    x: STEPS.map((p) => e.x + Math.sin(p * Math.PI * 2 + e.phase) * e.sway),
                                    y: STEPS.map((p) => -e.rise * p),
                                    scale: [1, 0.45],
                                }}
                                transition={{
                                    duration: e.duration,
                                    delay: e.delay,
                                    ease: 'easeOut',
                                    repeat: Infinity,
                                    opacity: {
                                        duration: e.duration,
                                        delay: e.delay,
                                        times: [0, 0.12, 0.5, 1],
                                        repeat: Infinity,
                                    },
                                }}
                            />
                        ))}

                    {blast &&
                        BURST.map((b, i) => (
                            <m.span
                                key={i}
                                className="absolute rounded-full"
                                style={dotStyle(b.size, tier.sparks[i % tier.sparks.length])}
                                initial={{ opacity: 1, x: 0, y: 0, scale: 1.2 }}
                                animate={{
                                    opacity: [1, 1, 0],
                                    x: Math.cos(b.angle) * b.distance,
                                    y: [
                                        0,
                                        Math.sin(b.angle) * b.distance * 0.6 + 8,
                                        Math.sin(b.angle) * b.distance + 60,
                                    ],
                                    scale: 0.5,
                                }}
                                transition={{
                                    duration: 0.82,
                                    ease: 'easeOut',
                                    opacity: { times: [0, 0.7, 1], duration: 0.82 },
                                }}
                            />
                        ))}
                </m.div>

                {/* The count. Its space is kept from the start so nothing jumps. */}
                <div className="mt-1 flex h-[104px] items-center justify-center" aria-hidden={!days}>
                    {days ? (
                        <m.p
                            key={blast ? 'landed' : shown}
                            className="text-[96px] font-extrabold leading-[104px] tracking-[-2px] tabular-nums"
                            style={{ color: lit.accent, textShadow: `0 0 24px ${lit.glow[1]}A6` }}
                            initial={
                                still ? false : blast ? { scale: 1.6 } : { scale: 1.1, opacity: shown === 0 ? 0 : 1 }
                            }
                            animate={{ scale: 1, opacity: 1 }}
                            transition={
                                blast
                                    ? { type: 'spring', damping: 7, stiffness: 260 }
                                    : // The 0 shows as the count starts, once the flame has landed.
                                      {
                                          duration: 0.18,
                                          ease: EASE_OUT,
                                          delay: shown === 0 ? (COUNT_START - 160) / 1000 : 0,
                                      }
                            }
                            aria-label={`${days}-day streak`}
                        >
                            {shown}
                        </m.p>
                    ) : null}
                </div>

                <m.div
                    className="flex min-h-[252px] w-full max-w-[360px] flex-col items-center"
                    initial={{ opacity: 0, y: still ? 0 : 16 }}
                    animate={landed ? { opacity: 1, y: 0 } : { opacity: 0, y: still ? 0 : 16 }}
                    transition={{
                        duration: 0.38,
                        delay: still ? 0 : 0.26,
                        ease: EASE_OUT,
                    }}
                >
                    {days ? (
                        <>
                            <p className="-mt-1 text-[22px] font-extrabold leading-7 text-white">day streak</p>
                            {milestone && (
                                <m.div
                                    className="mt-3.5 flex flex-col items-center rounded-[18px] border-[1.5px] px-[18px] py-2"
                                    style={{ borderColor: tier.accent, backgroundColor: `${tier.accent}22` }}
                                    initial={{ opacity: 0, scale: still ? 1 : 0.6 }}
                                    animate={landed ? { opacity: 1, scale: 1 } : { opacity: 0, scale: still ? 1 : 0.6 }}
                                    transition={still ? { duration: 0.24 } : { ...POP, delay: 0.42 }}
                                >
                                    <span
                                        className="text-[11px] font-extrabold tracking-[1.8px]"
                                        style={{ color: tier.accent }}
                                    >
                                        {milestone.kind === 'year'
                                            ? yearsWords(milestone.years) + (unlocked ? ' · NEW FIRE' : '')
                                            : milestone.kind === 'month' ||
                                                milestone.kind === 'quarter' ||
                                                milestone.kind === 'half'
                                              ? SPAN_WORDS[milestone.kind]
                                              : milestone.kind === 'new-fire'
                                              ? 'NEW FIRE UNLOCKED'
                                              : `${days}-DAY MILESTONE`}
                                    </span>
                                    <span className="mt-0.5 text-lg font-extrabold leading-6 text-white">
                                        {tier.emoji} {tier.name}
                                    </span>
                                </m.div>
                            )}
                            <Week days={days} lit={landed} tier={tier} />
                            <p className="mt-[18px] text-center text-base font-semibold leading-[23px] text-white/80">
                                {message(days, milestone, unlocked)}
                            </p>
                        </>
                    ) : (
                        <p className="mt-[18px] text-center text-base font-semibold leading-[23px] text-white/80">
                            Your reading is marked. See you tomorrow.
                        </p>
                    )}
                    <button
                        ref={continueRef}
                        type="button"
                        disabled={!landed}
                        onClick={(event) => {
                            event.stopPropagation();
                            onClose();
                        }}
                        className="mt-[26px] h-[54px] w-full rounded-full bg-[#FFC857] text-[17px] font-extrabold tracking-[0.3px] text-[#1C1916] transition-transform hover:brightness-105 active:scale-[0.98] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white"
                    >
                        Continue
                    </button>
                </m.div>
            </div>
        </m.div>
    );
};

const DoneCelebration = ({ open, streak, previous, onClose, warm }: Props) => {
    const still = useReducedMotion() ?? false;

    useEffect(() => {
        if (!warm && !open) return;
        warmFire();
        warmStreakSounds();
    }, [warm, open]);

    if (typeof document === 'undefined') return null;
    return createPortal(
        <AnimatePresence>{open && <Moment streak={streak} previous={previous} onClose={onClose} still={still} />}</AnimatePresence>,
        document.body,
    );
};

export default DoneCelebration;
