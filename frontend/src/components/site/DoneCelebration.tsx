import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { AnimatePresence, m, useMotionValue, useReducedMotion, useTransform } from 'framer-motion';
import trophyImg from '../../assets/site/objects/trophy.webp';
import { fireStyle, fireTier, milestoneFor, type FireTier, type Milestone } from './fireTiers';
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
  is named; on the other tens a trophy rises beside it.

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

const message = (days: number, milestone: Milestone) => {
    if (days === 1) return 'Day one. Every fire starts with a spark.';
    if (days === 7) return 'A whole week! God sees it. 🌱';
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

const Moment = ({ streak, onClose, still }: { streak: number | null; onClose: () => void; still: boolean }) => {
    const days = streak && streak > 0 ? streak : null;
    const tier = fireTier(days);
    const milestone = milestoneFor(days);
    /** On a new-fire day the flame starts in the old colour and changes on landing. */
    const before = milestone?.kind === 'new-fire' && days ? fireTier(days - 1) : tier;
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
                                        {milestone.kind === 'new-fire' ? 'NEW FIRE UNLOCKED' : `${days}-DAY MILESTONE`}
                                    </span>
                                    <span className="mt-0.5 text-lg font-extrabold leading-6 text-white">
                                        {tier.emoji} {tier.name}
                                    </span>
                                </m.div>
                            )}
                            <Week days={days} lit={landed} tier={tier} />
                            <p className="mt-[18px] text-center text-base font-semibold leading-[23px] text-white/80">
                                {message(days, milestone)}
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

const DoneCelebration = ({ open, streak, onClose, warm }: Props) => {
    const still = useReducedMotion() ?? false;

    useEffect(() => {
        if (!warm && !open) return;
        warmFire();
        warmStreakSounds();
    }, [warm, open]);

    if (typeof document === 'undefined') return null;
    return createPortal(
        <AnimatePresence>{open && <Moment streak={streak} onClose={onClose} still={still} />}</AnimatePresence>,
        document.body,
    );
};

export default DoneCelebration;
