import { useEffect } from 'react';
import { AnimatePresence, m, useReducedMotion } from 'framer-motion';
import { X } from 'lucide-react';
import { EASE_OUT } from './motion';

/*
  The moment after "Mark as read": the flame catches.
  The same choreography as the app's (mobile/src/components/DoneCelebration.tsx),
  to 06-user-flows.md flow 5 and the celebration rules in 09-design-principles.md
  (warm amber, eased with no springs, never blocking, always skippable):

    1. a warm glow blooms on the dark scrim, over a soft bed of coals;
    2. the flame grows up from its base, the way a fire takes, and keeps burning;
    3. "Done for today" rises, then the streak pill;
    4. yesterday's number rolls up and out as today's comes in, and at that
       moment the flame flares once and a ring breathes out of it;
    5. embers drift up while it stays, and the glow breathes with the fire.

  It leaves by itself after about 3.5 seconds, or at a click or Escape. With
  "reduce motion" on, MotionRoot drops the transforms and only the fades remain;
  the embers, the ring and the roll are left out altogether.

  The flame is the design kit's animated fire (240px animated WebP with alpha),
  the same artwork the app uses. An <img> cannot pause an animated WebP the
  way the app's expo-image can, so with "reduce motion" on it shows one still
  frame of the same flame instead.
*/

const FIRE = '/img/fire-celebrate.webp';
const FIRE_STILL = '/img/fire-celebrate-still.webp';

const HOLD_MS = 3400;
/** When the number rolls over and the flame flares, in seconds from opening. */
const ROLL_AT = 1;

const FLAME = 168;
const STAGE_W = 300;
const STAGE_H = 236;
const GLOW = 300;
/** The glow sits on the body of the flame, a little below the middle of its frame. */
const GLOW_CY = STAGE_H - FLAME * 0.42;
const EMBER_Y = STAGE_H - FLAME * 0.5;
const RING = 150;

/** Fire colours only: sparks off the flame, not party confetti. */
const EMBERS = [
    { x: -14, rise: 170, sway: 10, phase: 0.0, size: 5, color: '#FFD166', delay: 0.38, duration: 1.7 },
    { x: 18, rise: 150, sway: 12, phase: 2.1, size: 4, color: '#FF9F43', delay: 0.52, duration: 1.5 },
    { x: -30, rise: 130, sway: 8, phase: 4.0, size: 3, color: '#FFE8A3', delay: 0.7, duration: 1.4 },
    { x: 4, rise: 190, sway: 14, phase: 1.2, size: 4, color: '#FFB347', delay: 0.86, duration: 1.9 },
    { x: 32, rise: 140, sway: 9, phase: 3.3, size: 3, color: '#FFD166', delay: 1.0, duration: 1.55 },
    { x: -22, rise: 175, sway: 13, phase: 5.1, size: 4, color: '#FF8C42', delay: 1.18, duration: 1.8 },
    { x: 12, rise: 125, sway: 7, phase: 0.7, size: 3, color: '#FFE8A3', delay: 1.34, duration: 1.35 },
    { x: -6, rise: 160, sway: 11, phase: 2.8, size: 5, color: '#FFB347', delay: 1.5, duration: 1.65 },
];

/** The ember's path, sampled: up and away, wandering side to side as it goes. */
const STEPS = [0, 0.25, 0.5, 0.75, 1];
const emberPath = ({ x, rise, sway, phase }: (typeof EMBERS)[number]) => ({
    x: STEPS.map((p) => x + Math.sin(p * Math.PI * 2 + phase) * sway),
    y: STEPS.map((p) => -rise * p),
});

let warmed = false;
/** Fetch the flame ahead of time, so it is decoded before the moment comes. */
const warmFire = () => {
    if (warmed || typeof window === 'undefined') return;
    warmed = true;
    const img = new Image();
    img.decoding = 'async';
    img.src = FIRE;
};

type Props = {
    open: boolean;
    /** The streak after this reading; hidden when unknown. */
    streak: number | null;
    onClose: () => void;
    /** True where the moment can come (a signed-in reader): fetch the flame now. */
    warm?: boolean;
};

/** "Day 12 🌱", with yesterday's number rolling up and out as today's comes in. */
const StreakPill = ({ days, still }: { days: number; still: boolean }) => {
    const rolls = !still && days > 1;
    const roll = { duration: 0.38, delay: ROLL_AT, ease: EASE_OUT };
    return (
        <m.p
            className="inline-flex items-center rounded-full border border-[rgba(255,200,87,0.32)] bg-[rgba(255,200,87,0.14)] px-4 py-1.5 text-body-md-strong leading-[26px] text-[#FFE3A3]"
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.34, delay: 0.46, ease: EASE_OUT }}
        >
            Day&nbsp;
            <span className="relative inline-block h-[26px] overflow-hidden text-center font-extrabold tabular-nums text-white">
                <m.span
                    className="block"
                    initial={rolls ? { opacity: 0, y: 26 } : false}
                    animate={{ opacity: 1, y: 0 }}
                    transition={roll}
                >
                    {days}
                </m.span>
                {rolls && (
                    <m.span
                        aria-hidden
                        className="absolute inset-x-0 top-0 block"
                        initial={{ opacity: 1, y: 0 }}
                        animate={{ opacity: 0, y: -26 }}
                        transition={roll}
                    >
                        {days - 1}
                    </m.span>
                )}
            </span>
            &nbsp;🌱
        </m.p>
    );
};

const DoneCelebration = ({ open, streak, onClose, warm }: Props) => {
    const still = useReducedMotion() ?? false;

    useEffect(() => {
        if (warm || open) warmFire();
    }, [warm, open]);

    useEffect(() => {
        if (!open) return;
        const timer = window.setTimeout(onClose, HOLD_MS);
        const onKey = (event: KeyboardEvent) => event.key === 'Escape' && onClose();
        window.addEventListener('keydown', onKey);
        return () => {
            window.clearTimeout(timer);
            window.removeEventListener('keydown', onKey);
        };
    }, [open, onClose]);

    return (
        <AnimatePresence>
            {open && (
                <m.div
                    role="status"
                    aria-live="polite"
                    onClick={onClose}
                    className="fixed inset-0 z-[60] flex cursor-pointer flex-col items-center justify-center gap-[22px] bg-[rgba(14,10,8,0.88)] p-6"
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    exit={{ opacity: 0, transition: { duration: 0.28, ease: EASE_OUT } }}
                    transition={{ duration: 0.24, ease: EASE_OUT }}
                >
                    {/* Clicking anywhere closes it too; this is the control a
                        keyboard or screen reader can find by name. */}
                    <button
                        type="button"
                        onClick={(event) => {
                            event.stopPropagation();
                            onClose();
                        }}
                        aria-label="Close celebration"
                        className="absolute right-4 top-4 inline-flex h-11 w-11 items-center justify-center rounded-full text-white/80 transition-colors hover:bg-white/10 hover:text-white focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white"
                    >
                        <X size={22} aria-hidden />
                    </button>

                    <div aria-hidden className="pointer-events-none relative" style={{ width: STAGE_W, height: STAGE_H }}>
                        {/* The warmth the flame throws on the dark: blooms, breathes, flares. */}
                        <m.div
                            className="absolute"
                            style={{ left: (STAGE_W - GLOW) / 2, top: GLOW_CY - GLOW / 2, width: GLOW, height: GLOW }}
                            initial={{ opacity: 0, scale: 0.55 }}
                            animate={{ opacity: 1, scale: 1 }}
                            transition={{ duration: 0.42, delay: 0.04, ease: EASE_OUT }}
                        >
                            <m.div
                                className="h-full w-full rounded-full"
                                style={{
                                    background:
                                        'radial-gradient(closest-side, rgba(255,179,71,0.55) 0%, rgba(255,138,31,0.24) 38%, rgba(255,106,0,0) 100%)',
                                }}
                                animate={still ? undefined : { opacity: [0.82, 1], scale: [1, 1.05] }}
                                transition={{ duration: 1.2, delay: 0.7, repeat: Infinity, repeatType: 'mirror', ease: 'easeInOut' }}
                            />
                            {!still && (
                                <m.div
                                    className="absolute inset-0 rounded-full"
                                    style={{
                                        background:
                                            'radial-gradient(closest-side, rgba(255,200,87,0.45) 0%, rgba(255,138,31,0) 80%)',
                                    }}
                                    initial={{ opacity: 0, scale: 1 }}
                                    animate={{ opacity: [0, 1, 0], scale: [1, 1.12, 1] }}
                                    transition={{ duration: 0.6, delay: ROLL_AT, times: [0, 0.3, 1], ease: 'easeInOut' }}
                                />
                            )}
                        </m.div>

                        {/* Coals: a low ember-red pool the flame stands on. */}
                        <m.div
                            className="absolute"
                            style={{
                                left: (STAGE_W - 180) / 2,
                                top: STAGE_H - 26,
                                width: 180,
                                height: 36,
                                background:
                                    'radial-gradient(closest-side, rgba(255,122,26,0.7) 0%, rgba(224,72,15,0.25) 55%, rgba(224,72,15,0) 100%)',
                            }}
                            initial={{ opacity: 0 }}
                            animate={{ opacity: 1 }}
                            transition={{ duration: 0.42, delay: 0.04, ease: EASE_OUT }}
                        />

                        {/* The breath of the flare, out from the body of the flame. */}
                        {!still && (
                            <m.div
                                className="absolute rounded-full border-2 border-[#FFC857]"
                                style={{ left: (STAGE_W - RING) / 2, top: GLOW_CY - RING / 2, width: RING, height: RING }}
                                initial={{ opacity: 0, scale: 0.55 }}
                                animate={{ opacity: [0, 0.6, 0], scale: [0.55, 0.62, 1.65] }}
                                transition={{ duration: 0.64, delay: ROLL_AT, times: [0, 0.05, 1], ease: EASE_OUT }}
                            />
                        )}

                        {/* The flame: catches from its base, then flares with the roll-over. */}
                        <m.div
                            className="absolute origin-bottom"
                            style={{ left: (STAGE_W - FLAME) / 2, top: STAGE_H - FLAME, width: FLAME, height: FLAME }}
                            initial={{ opacity: 0, y: 18, scaleX: 0.5, scaleY: 0.2 }}
                            animate={{ opacity: 1, y: 0, scaleX: 1, scaleY: 1 }}
                            transition={{ duration: 0.42, delay: 0.14, ease: EASE_OUT }}
                        >
                            <m.img
                                src={still ? FIRE_STILL : FIRE}
                                alt=""
                                width={FLAME}
                                height={FLAME}
                                draggable={false}
                                className="h-full w-full origin-bottom select-none"
                                animate={still ? undefined : { scaleX: [1, 1.05, 1], scaleY: [1, 1.1, 1] }}
                                transition={{ duration: 0.6, delay: ROLL_AT, times: [0, 0.3, 1], ease: 'easeInOut' }}
                            />
                        </m.div>

                        {!still &&
                            EMBERS.map((ember, i) => {
                                const path = emberPath(ember);
                                return (
                                    <m.span
                                        key={i}
                                        className="absolute rounded-full"
                                        style={{
                                            left: STAGE_W / 2 - ember.size / 2,
                                            top: EMBER_Y - ember.size / 2,
                                            width: ember.size,
                                            height: ember.size,
                                            backgroundColor: ember.color,
                                            boxShadow: `0 0 6px 1px ${ember.color}`,
                                        }}
                                        initial={{ opacity: 0, x: path.x[0], y: 0 }}
                                        animate={{
                                            opacity: [0, 1, 1, 0],
                                            x: path.x,
                                            y: path.y,
                                            scale: [1, 0.45],
                                        }}
                                        transition={{
                                            duration: ember.duration,
                                            delay: ember.delay,
                                            ease: 'easeOut',
                                            repeat: Infinity,
                                            opacity: {
                                                duration: ember.duration,
                                                delay: ember.delay,
                                                times: [0, 0.12, 0.5, 1],
                                                repeat: Infinity,
                                            },
                                        }}
                                    />
                                );
                            })}
                    </div>

                    <m.div
                        className="flex flex-col items-center gap-3 text-center"
                        initial={{ opacity: 0, y: 10 }}
                        animate={{ opacity: 1, y: 0 }}
                        transition={{ duration: 0.36, delay: 0.38, ease: EASE_OUT }}
                    >
                        <p className="text-[28px] font-extrabold leading-[34px] tracking-[-0.4px] text-white">Done for today</p>
                        {streak ? <StreakPill days={streak} still={still} /> : null}
                    </m.div>
                </m.div>
            )}
        </AnimatePresence>
    );
};

export default DoneCelebration;
