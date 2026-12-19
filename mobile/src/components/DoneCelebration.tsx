import { memo, useCallback, useEffect, useRef, useState, type RefObject } from 'react';
import { AccessibilityInfo, findNodeHandle, Modal, Platform, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { Image } from 'expo-image';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import * as Haptics from 'expo-haptics';
import Animated, {
  cancelAnimation,
  Easing,
  ReduceMotion,
  runOnJS,
  useAnimatedProps,
  useAnimatedStyle,
  useSharedValue,
  withDelay,
  withRepeat,
  withSequence,
  withSpring,
  withTiming,
  type SharedValue,
} from 'react-native-reanimated';
import Svg, { Circle, Defs, Ellipse, LinearGradient, Path, RadialGradient, Rect, Stop } from 'react-native-svg';

import {
  fireTier,
  fireBefore,
  milestoneFor,
  SPAN_WORDS,
  startsFire,
  yearsWords,
  type FireTier,
  type Milestone,
} from '../data/fireTiers';
import { Object3D } from '../ui/art';
import { useReduceMotionSetting } from './Flame';
import { useStreakSounds } from './streakSounds';

/**
 * The streak moment after "Mark as done". Meant to be felt, not glanced at.
 *
 * The user's call (2026-12-03): after the launch, this is the one other place
 * motion is allowed to be a show (`09-design-principles.md`). In order:
 *
 *  1. The screen goes dark and warm; the flame drops in on a spring over its
 *     coals, under "DONE FOR TODAY".
 *  2. Once the streak is known, the number COUNTS UP from 0 to today's streak:
 *     fast, then slowing for the last few, each tick a pulse of the number and
 *     a light haptic, the flame and its glow growing as the count climbs.
 *  3. On the last number it slams in: a heavy haptic, the screen shakes, the
 *     flame flares, sparks burst out and two shockwaves roll away.
 *  4. "day streak", this week's days (today's circle catches fire), a line for
 *     the milestone, and Continue rise into place. Embers keep drifting up.
 *
 * It stays until Continue (or Android's back). A tap during the count skips
 * to the landing. If the streak has not arrived after a few seconds it says
 * done without a number, and still counts and lands if the streak comes later. With "reduce motion" on there is no count, shake, burst or
 * spring: the final state fades in with a still flame, and the one success
 * haptic stays.
 *
 * The fire's colour follows the streak (`data/fireTiers.ts`). Every 10th day
 * is a milestone: on a day that reaches a new colour the flame lands in its
 * old colour and bursts into the new one, wings unfurl round it and the new
 * fire is named; on the other tens a trophy rises beside it. A whole year
 * (365, 730 …) has its own: the sky fills with stars, and twelve stars, one
 * for each month, light round the flame one by one, each with a rising tick
 * and a tap of haptics, then turn slowly together. One month (30) waxes a
 * moon from crescent to full beside the flame, a tick a week; three months
 * (90) draw a ring round the flame in three arcs, a tick a month; six months
 * (180) fan six rays of a rising sun over it, a tick a month.
 *
 * Sound (`streakSounds.ts`): a rising tick for each step of the count and a
 * whoosh-and-chime on landing. It respects the silent switch, and stays quiet
 * while a talk is playing.
 */

const EASE_OUT = Easing.out(Easing.cubic);
const EASE_IN_OUT = Easing.inOut(Easing.sin);
/**
 * Reanimated's default (`ReduceMotion.System`) also cuts animation on any
 * Android phone in battery saver. Motion here is gated by the person's own
 * setting (`still`) instead.
 */
const NEVER = ReduceMotion.Never;
const TIMING = { easing: EASE_OUT, reduceMotion: NEVER } as const;
const POP_SPRING = { damping: 9, stiffness: 170, mass: 0.9, reduceMotion: NEVER } as const;

/** The count waits for the flame to land, then runs for longer the higher it goes (ms). */
const COUNT_START = 520;
const countDuration = (n: number) => Math.min(1800, 700 + n * 110);
/** If the streak never arrives, stop waiting and just say done. */
const GIVE_UP_MS = 4500;
const LEAVE_MS = 260;

const FLAME = 176;
const STAGE_W = 320;
const STAGE_H = 230;
const GLOW = 340;
const GLOW_CY = STAGE_H - FLAME * 0.42;
/** Where embers and sparks leave the flame. */
const FLAME_CY = STAGE_H - FLAME * 0.45;

const MILESTONES = new Set([7, 14, 30, 60, 100, 365]);

/** The line under the week, in the voice of `11-content-strategy.md`. */
function message(days: number, milestone: Milestone, unlocked: boolean): string {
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
}

// ─── Haptics ───────────────────────────────────────────────────────────────

/** Haptics on phones; `navigator.vibrate` where the PWA has it (Android browsers). */
function buzz(kind: 'tick' | 'land') {
  if (Platform.OS === 'web') {
    const nav = typeof navigator !== 'undefined' ? navigator : undefined;
    nav?.vibrate?.(kind === 'tick' ? 6 : [40, 50, 70]);
    return;
  }
  if (kind === 'tick') {
    Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light).catch(() => {});
  } else {
    Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success).catch(() => {});
    setTimeout(() => Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Heavy).catch(() => {}), 130);
  }
}

// ─── Small pieces ──────────────────────────────────────────────────────────

/** A 0 → 1 value that starts after `delay` ms and takes `duration` ms. */
function useEntrance(delay: number, duration: number): SharedValue<number> {
  const progress = useSharedValue(0);
  useEffect(() => {
    progress.value = withDelay(delay, withTiming(1, { duration, ...TIMING }), NEVER);
  }, [progress, delay, duration]);
  return progress;
}

function dot(size: number, color: string) {
  return {
    position: 'absolute' as const,
    left: STAGE_W / 2 - size / 2,
    top: FLAME_CY - size / 2,
    width: size,
    height: size,
    borderRadius: size / 2,
    backgroundColor: color,
    // A touch of bloom on iOS; Android ignores coloured shadows on views.
    shadowColor: color,
    shadowOpacity: 0.9,
    shadowRadius: 4,
    shadowOffset: { width: 0, height: 0 },
  };
}

type EmberSpec = {
  x: number;
  rise: number;
  sway: number;
  phase: number;
  size: number;
  delay: number;
  duration: number;
};

const EMBERS: EmberSpec[] = Array.from({ length: 10 }, (_, i) => ({
  x: ((i * 37) % 70) - 35,
  rise: 140 + ((i * 53) % 70),
  sway: 7 + ((i * 5) % 9),
  phase: i * 1.3,
  size: 3 + (i % 3),
  delay: 300 + i * 170,
  duration: 1300 + ((i * 211) % 700),
}));

/** Embers off the flame, looping for as long as the moment stays. */
const Ember = memo(function Ember({
  x,
  rise,
  sway,
  phase,
  size,
  color,
  delay,
  duration,
}: EmberSpec & { color: string }) {
  const t = useSharedValue(0);
  useEffect(() => {
    t.value = withDelay(
      delay,
      withRepeat(
        withTiming(1, { duration, easing: Easing.out(Easing.quad), reduceMotion: NEVER }),
        -1,
        false,
        undefined,
        NEVER,
      ),
      NEVER,
    );
    return () => cancelAnimation(t);
  }, [t, delay, duration]);
  const style = useAnimatedStyle(() => {
    const p = t.value;
    return {
      opacity: p < 0.12 ? p / 0.12 : p < 0.5 ? 1 : Math.max(0, 1 - (p - 0.5) / 0.5),
      transform: [
        { translateX: x + Math.sin(p * Math.PI * 2 + phase) * sway },
        { translateY: -rise * p },
        { scale: 1 - 0.55 * p },
      ],
    };
  });
  return <Animated.View pointerEvents="none" style={[dot(size, color), style]} />;
});

/** The burst on landing: sparks thrown out from the flame, falling as they go. */
const BURST = Array.from({ length: 22 }, (_, i) => ({
  angle: (i / 22) * Math.PI * 2 + (i % 2 ? 0.12 : -0.1),
  distance: 110 + ((i * 47) % 70),
  size: 4 + (i % 4),
}));

const Spark = memo(function Spark({
  angle,
  distance,
  size,
  color,
  burst,
}: (typeof BURST)[number] & { color: string; burst: SharedValue<number> }) {
  const style = useAnimatedStyle(() => {
    const p = burst.value;
    return {
      opacity: p === 0 ? 0 : p < 0.7 ? 1 : 1 - (p - 0.7) / 0.3,
      transform: [
        { translateX: Math.cos(angle) * distance * p },
        // Thrown out, then pulled down a little.
        { translateY: Math.sin(angle) * distance * p + 60 * p * p },
        { scale: 1.2 - 0.7 * p },
      ],
    };
  });
  return <Animated.View pointerEvents="none" style={[dot(size, color), style]} />;
});

/** A shockwave ring out from the flame. */
function Shockwave({ t, size, color }: { t: SharedValue<number>; size: number; color: string }) {
  const style = useAnimatedStyle(() => ({
    opacity: t.value === 0 ? 0 : 0.7 * (1 - t.value),
    transform: [{ scale: 0.4 + 1.6 * t.value }],
  }));
  return (
    <Animated.View
      pointerEvents="none"
      style={[
        {
          position: 'absolute',
          left: STAGE_W / 2 - size / 2,
          top: GLOW_CY - size / 2,
          width: size,
          height: size,
          borderRadius: size / 2,
          borderWidth: 3,
          borderColor: color,
        },
        style,
      ]}
    />
  );
}

// ─── Milestones ────────────────────────────────────────────────────────────

/** One wing, drawn reaching right from its root at (0, 70). */
const WING =
  'M0 70 C14 34 54 6 112 4 C100 14 94 19 88 25 C104 24 114 27 120 32 C104 38 94 42 86 46 C100 48 108 53 112 60 C96 62 84 63 74 66 C84 72 88 79 88 88 C72 85 58 82 48 82 C52 90 52 98 48 106 C30 96 14 86 0 70 Z';
const WING_W = 124;
const WING_H = 110;
/** The wings' roots sit either side of the flame, a little above its middle. */
const WING_GAP = 34;
const WING_TOP = STAGE_H - FLAME * 0.62 - 70;

/** One wing. `dir` 1 reaches right; -1 is the same wing mirrored about its root. */
function Wing({
  dir,
  open,
  beat,
  tier,
}: {
  dir: 1 | -1;
  open: SharedValue<number>;
  beat: SharedValue<number>;
  tier: FireTier;
}) {
  const style = useAnimatedStyle(() => ({
    opacity: Math.min(1, open.value * 1.6),
    transform: [
      { scaleX: dir * (0.2 + 0.8 * open.value) },
      { scaleY: 0.4 + 0.6 * open.value },
      // Folded up into the flame, opening out, then a slow beat.
      { rotate: `${dir * (-(1 - open.value) * 40 - beat.value * 10)}deg` },
    ],
  }));
  const id = `wing-${dir > 0 ? 'r' : 'l'}`;
  return (
    <Animated.View
      pointerEvents="none"
      style={[
        {
          position: 'absolute',
          left: STAGE_W / 2 + dir * WING_GAP,
          top: WING_TOP,
          width: WING_W,
          height: WING_H,
          // Hinge at the root, where the wing meets the flame.
          transformOrigin: '0px 70px',
        },
        style,
      ]}
    >
      <Svg width={WING_W} height={WING_H}>
        <Defs>
          <LinearGradient id={id} x1="0" y1="1" x2="1" y2="0">
            <Stop offset="0" stopColor={tier.accent} />
            <Stop offset="1" stopColor="#FFFFFF" />
          </LinearGradient>
        </Defs>
        <Path d={WING} fill={`url(#${id})`} />
      </Svg>
    </Animated.View>
  );
}

/**
 * Wings for a new colour of fire: they unfurl out of the flame on landing,
 * then beat slowly for as long as the moment stays.
 */
function Wings({ open, still, tier }: { open: SharedValue<number>; still: boolean; tier: FireTier }) {
  const beat = useSharedValue(0);
  useEffect(() => {
    if (still) return;
    beat.value = withDelay(
      900,
      withRepeat(
        withTiming(1, { duration: 1100, easing: EASE_IN_OUT, reduceMotion: NEVER }),
        -1,
        true,
        undefined,
        NEVER,
      ),
      NEVER,
    );
    return () => cancelAnimation(beat);
  }, [beat, still]);
  return (
    <>
      <Wing dir={1} open={open} beat={beat} tier={tier} />
      <Wing dir={-1} open={open} beat={beat} tier={tier} />
    </>
  );
}

/** A four-pointed star, in a 16 × 16 box. */
const STAR = 'M8 0 C9 5 11 7 16 8 C11 9 9 11 8 16 C7 11 5 9 0 8 C5 7 7 5 8 0 Z';
const MONTHS = 12;
const RING_R = 88;
const RING_CY = FLAME_CY - 16;
const RING_BOX = RING_R * 2 + 20;
/** When the first month's star lights after the landing (ms), and the gap between months. */
const MONTH_START = 350;
const MONTH_GAP = 140;

/** The night sky behind a year. */
const SKY = Array.from({ length: 26 }, (_, i) => ({
  // A low-discrepancy (R2) spread: even, but with no rows or diagonals.
  x: -30 + ((i * 0.7548777) % 1) * 380,
  y: -50 + ((i * 0.5698403) % 1) * 250,
  size: 2 + (i % 3),
  delay: 100 + ((i * 7) % 13) * 60,
  period: 1400 + ((i * 13) % 9) * 200,
}));

/** One star of the night sky: fades in, then twinkles. */
const SkyStar = memo(function SkyStar({
  x,
  y,
  size,
  delay,
  period,
  still,
}: (typeof SKY)[number] & { still: boolean }) {
  const t = useSharedValue(0);
  useEffect(() => {
    t.value = still
      ? withTiming(0.6, { duration: 240, ...TIMING })
      : withDelay(
          delay,
          withSequence(
            withTiming(0.9, { duration: period / 2, ...TIMING }),
            withRepeat(withTiming(0.25, { duration: period, easing: EASE_IN_OUT, reduceMotion: NEVER }), -1, true, undefined, NEVER),
          ),
          NEVER,
        );
    return () => cancelAnimation(t);
  }, [t, delay, period, still]);
  const style = useAnimatedStyle(() => ({ opacity: t.value }));
  return (
    <Animated.View
      pointerEvents="none"
      style={[
        { position: 'absolute', left: x, top: y, width: size, height: size, borderRadius: size / 2, backgroundColor: '#FFFFFF' },
        style,
      ]}
    />
  );
});

/** One month's star on the ring. January at the top, round clockwise. */
const MonthStar = memo(function MonthStar({ i, tier, still }: { i: number; tier: FireTier; still: boolean }) {
  const t = useSharedValue(0);
  useEffect(() => {
    t.value = still
      ? withTiming(1, { duration: 240, ...TIMING })
      : withDelay(MONTH_START + i * MONTH_GAP, withSpring(1, POP_SPRING), NEVER);
  }, [t, i, still]);
  const angle = (i / MONTHS) * Math.PI * 2 - Math.PI / 2;
  const size = i % 3 === 0 ? 20 : 15;
  const style = useAnimatedStyle(() => ({
    opacity: Math.min(1, t.value * 2),
    transform: [{ scale: t.value }, { rotate: `${still ? 0 : t.value * 90}deg` }],
  }));
  const color = i % 3 === 0 ? '#FFFFFF' : tier.accent;
  return (
    <Animated.View
      pointerEvents="none"
      style={[
        {
          position: 'absolute',
          left: RING_BOX / 2 + Math.cos(angle) * RING_R - size / 2,
          top: RING_BOX / 2 + Math.sin(angle) * RING_R - size / 2,
          width: size,
          height: size,
        },
        style,
      ]}
    >
      <Svg width={size} height={size} viewBox="0 0 16 16">
        <Path d={STAR} fill={color} />
      </Svg>
    </Animated.View>
  );
});

/**
 * A whole year: the sky fills with stars, then twelve stars, one for each
 * month, light round the flame one by one and turn slowly together.
 */
function YearRing({ tier, still }: { tier: FireTier; still: boolean }) {
  const turn = useSharedValue(0);
  useEffect(() => {
    if (still) return;
    turn.value = withDelay(
      MONTH_START + MONTHS * MONTH_GAP,
      withRepeat(withTiming(1, { duration: 60_000, easing: Easing.linear, reduceMotion: NEVER }), -1, false, undefined, NEVER),
      NEVER,
    );
    return () => cancelAnimation(turn);
  }, [turn, still]);
  const ringStyle = useAnimatedStyle(() => ({ transform: [{ rotate: `${turn.value * 360}deg` }] }));
  return (
    <>
      {SKY.map((star, i) => (
        <SkyStar key={i} {...star} still={still} />
      ))}
      <Animated.View
        pointerEvents="none"
        style={[
          {
            position: 'absolute',
            left: STAGE_W / 2 - RING_BOX / 2,
            top: RING_CY - RING_BOX / 2,
            width: RING_BOX,
            height: RING_BOX,
          },
          ringStyle,
        ]}
      >
        {Array.from({ length: MONTHS }, (_, i) => (
          <MonthStar key={i} i={i} tier={tier} still={still} />
        ))}
      </Animated.View>
    </>
  );
}

/** The beats of each stretch of time: how many, when the first falls after the landing (ms), and the gap. */
const BEATS = {
  month: { n: 4, start: 350, gap: 320 },
  quarter: { n: 3, start: 300, gap: 450 },
  half: { n: 6, start: 300, gap: 200 },
  year: { n: MONTHS, start: MONTH_START, gap: MONTH_GAP },
} as const;
type Span = keyof typeof BEATS;

const MOON = 64;

/** One month: a moon beside the flame waxes from a thin crescent to full, a week at a time. */
function Moon({ still }: { still: boolean }) {
  const { n, start, gap } = BEATS.month;
  const rise = useSharedValue(0);
  const wax = useSharedValue(still ? 1 : 0);
  useEffect(() => {
    rise.value = still ? withTiming(1, { duration: 240, ...TIMING }) : withDelay(100, withSpring(1, POP_SPRING), NEVER);
    // With reduce motion (also switched on part-way), the moon is simply full.
    wax.value = still
      ? 1
      : withDelay(start, withTiming(1, { duration: n * gap, easing: EASE_IN_OUT, reduceMotion: NEVER }), NEVER);
  }, [rise, wax, still, n, start, gap]);
  const moonStyle = useAnimatedStyle(() => ({
    opacity: Math.min(1, rise.value * 1.5),
    transform: still ? [] : [{ translateY: (1 - rise.value) * 20 }, { scale: 0.6 + 0.4 * rise.value }],
  }));
  const haloStyle = useAnimatedStyle(() => ({ opacity: 0.2 + 0.8 * wax.value }));
  // The night's shadow, slid off a week at a time: crescent, half, gibbous, full.
  const shadowStyle = useAnimatedStyle(() => ({ transform: [{ translateX: -12 - (MOON - 8) * wax.value }] }));
  const crater = (left: number, top: number, size: number) => ({
    position: 'absolute' as const,
    left,
    top,
    width: size,
    height: size,
    borderRadius: size / 2,
    backgroundColor: 'rgba(0,0,0,0.07)',
  });
  return (
    <Animated.View
      pointerEvents="none"
      style={[{ position: 'absolute', left: STAGE_W / 2 - 150, top: 8, width: MOON, height: MOON }, moonStyle]}
    >
      <Animated.View style={[{ position: 'absolute', left: -24, top: -24 }, haloStyle]}>
        <Svg width={MOON + 48} height={MOON + 48}>
          <Defs>
            <RadialGradient id="moon-halo" cx="50%" cy="50%" r="50%">
              <Stop offset="0" stopColor="#FFF6D6" stopOpacity={0.45} />
              <Stop offset="1" stopColor="#FFF6D6" stopOpacity={0} />
            </RadialGradient>
          </Defs>
          <Circle cx={(MOON + 48) / 2} cy={(MOON + 48) / 2} r={(MOON + 48) / 2} fill="url(#moon-halo)" />
        </Svg>
      </Animated.View>
      <View style={styles.moon}>
        <View style={crater(14, 18, 12)} />
        <View style={crater(34, 36, 18)} />
        <View style={crater(38, 12, 8)} />
        <Animated.View style={[styles.moonShadow, shadowStyle]} />
      </View>
    </Animated.View>
  );
}

const AnimatedPath = Animated.createAnimatedComponent(Path);

/** An arc of a circle centred on (c, c), from angle a0 to a1 (degrees, 0 = up, clockwise). */
function arc(c: number, r: number, a0: number, a1: number): string {
  const point = (a: number) => {
    const t = ((a - 90) * Math.PI) / 180;
    return `${c + r * Math.cos(t)} ${c + r * Math.sin(t)}`;
  };
  return `M ${point(a0)} A ${r} ${r} 0 ${a1 - a0 > 180 ? 1 : 0} 1 ${point(a1)}`;
}
const ARC_LEN = (RING_R * 108 * Math.PI) / 180;

/** One month's arc of the season ring, drawn on its beat. */
function SeasonArc({ i, tier, still }: { i: number; tier: FireTier; still: boolean }) {
  const { n, start, gap } = BEATS.quarter;
  const t = useSharedValue(still ? 1 : 0);
  useEffect(() => {
    if (still) {
      t.value = 1;
      return;
    }
    t.value = withDelay(start + i * gap, withTiming(1, { duration: gap * 0.9, ...TIMING }), NEVER);
  }, [t, i, still, start, gap]);
  const props = useAnimatedProps(() => ({ strokeDashoffset: ARC_LEN * (1 - t.value) }));
  return (
    <AnimatedPath
      d={arc(RING_BOX / 2, RING_R, i * 120 + 6, i * 120 + 114)}
      fill="none"
      stroke={i === n - 1 ? '#FFFFFF' : tier.accent}
      strokeWidth={6}
      strokeLinecap="round"
      strokeDasharray={[ARC_LEN, ARC_LEN]}
      animatedProps={props}
    />
  );
}

/** Three months: a ring drawn round the flame in three arcs, one a month, that pulses once whole. */
function SeasonRing({ tier, still }: { tier: FireTier; still: boolean }) {
  const { n, start, gap } = BEATS.quarter;
  const pulse = useSharedValue(0);
  useEffect(() => {
    if (still) return;
    pulse.value = withDelay(
      start + n * gap,
      withRepeat(
        withSequence(
          withTiming(1, { duration: 800, easing: EASE_IN_OUT, reduceMotion: NEVER }),
          withTiming(0, { duration: 800, easing: EASE_IN_OUT, reduceMotion: NEVER }),
          withTiming(0, { duration: 600, reduceMotion: NEVER }),
        ),
        -1,
        false,
        undefined,
        NEVER,
      ),
      NEVER,
    );
    return () => cancelAnimation(pulse);
  }, [pulse, still, n, start, gap]);
  const style = useAnimatedStyle(() => ({ transform: [{ scale: 1 + 0.06 * pulse.value }] }));
  return (
    <Animated.View
      pointerEvents="none"
      style={[
        { position: 'absolute', left: STAGE_W / 2 - RING_BOX / 2, top: RING_CY - RING_BOX / 2, width: RING_BOX, height: RING_BOX },
        style,
      ]}
    >
      <Svg width={RING_BOX} height={RING_BOX}>
        <Circle cx={RING_BOX / 2} cy={RING_BOX / 2} r={RING_R} fill="none" stroke="rgba(255,255,255,0.1)" strokeWidth={6} />
        {Array.from({ length: n }, (_, i) => (
          <SeasonArc key={i} i={i} tier={tier} still={still} />
        ))}
      </Svg>
    </Animated.View>
  );
}

const RAY_D = 84;
const RAY_LEN = 46;
const RAY_CY = FLAME_CY - 10;

/** One ray of the half-year sun, grown out on its month's beat, then shining. */
function SunRay({ i, tier, still }: { i: number; tier: FireTier; still: boolean }) {
  const { n, start, gap } = BEATS.half;
  const grow = useSharedValue(still ? 1 : 0);
  const shine = useSharedValue(0);
  useEffect(() => {
    if (still) {
      grow.value = 1;
      shine.value = 0;
      return;
    }
    grow.value = withDelay(start + i * gap, withSpring(1, POP_SPRING), NEVER);
    shine.value = withDelay(
      start + n * gap,
      withRepeat(withTiming(1, { duration: 1000, easing: EASE_IN_OUT, reduceMotion: NEVER }), -1, true, undefined, NEVER),
      NEVER,
    );
    return () => cancelAnimation(shine);
  }, [grow, shine, i, still, n, start, gap]);
  const style = useAnimatedStyle(() => ({
    opacity: still ? 1 : 1 - 0.45 * shine.value,
    transform: [{ scaleY: grow.value }],
  }));
  // Left to right across the top half: -75° … 75°.
  const angle = -75 + i * 30;
  const id = `ray-${i}`;
  return (
    <View
      pointerEvents="none"
      style={{ position: 'absolute', left: STAGE_W / 2, top: RAY_CY, width: 0, height: 0, transform: [{ rotate: `${angle}deg` }] }}
    >
      <Animated.View
        style={[
          { position: 'absolute', left: -5, top: -(RAY_D + RAY_LEN), width: 10, height: RAY_LEN, transformOrigin: 'bottom' },
          style,
        ]}
      >
        <Svg width={10} height={RAY_LEN}>
          <Defs>
            <LinearGradient id={id} x1="0" y1="1" x2="0" y2="0">
              <Stop offset="0" stopColor={tier.accent} />
              <Stop offset="1" stopColor="#FFFFFF" />
            </LinearGradient>
          </Defs>
          {/* A rect, not a stroked line: a line has no width, so a gradient over its box paints nothing. */}
          <Rect x={0} y={0} width={10} height={RAY_LEN} rx={5} fill={`url(#${id})`} />
        </Svg>
      </Animated.View>
    </View>
  );
}

/** Six months: six rays of a rising sun fan out over the flame, one a month, then shine. */
function SunRays({ tier, still }: { tier: FireTier; still: boolean }) {
  return (
    <>
      {Array.from({ length: BEATS.half.n }, (_, i) => (
        <SunRay key={i} i={i} tier={tier} still={still} />
      ))}
    </>
  );
}

/** A trophy that rises beside the flame on the other tens. */
function Trophy({ t, still }: { t: SharedValue<number>; still: boolean }) {
  const style = useAnimatedStyle(() => ({
    opacity: Math.min(1, t.value * 1.5),
    transform: still
      ? []
      : [{ translateY: (1 - t.value) * 40 }, { scale: 0.4 + 0.6 * t.value }, { rotate: `${(1 - t.value) * -20}deg` }],
  }));
  return (
    <Animated.View pointerEvents="none" style={[styles.trophy, style]}>
      <Object3D name="trophy" size={84} />
    </Animated.View>
  );
}

// ─── The week ──────────────────────────────────────────────────────────────

const DAY_LETTERS = ['S', 'M', 'T', 'W', 'T', 'F', 'S'];
const DAY = 36;

/**
 * This week, Sunday first. A streak of N ending today covers today and the
 * N − 1 days before it, so the ticked days follow from the number alone.
 */
function Week({
  days,
  ignite,
  still,
  tier,
}: {
  days: number;
  ignite: SharedValue<number>;
  still: boolean;
  tier: FireTier;
}) {
  const today = new Date().getDay();
  const todayStyle = useAnimatedStyle(() => ({
    opacity: ignite.value > 0 ? Math.min(1, ignite.value * 2) : 0,
    transform: [{ scale: still ? 1 : ignite.value }],
  }));
  return (
    <View style={styles.week}>
      {DAY_LETTERS.map((letter, i) => {
        const isToday = i === today;
        const done = i < today && today - i < days;
        return (
          <View key={i} style={styles.weekDay}>
            <Text style={[styles.weekLetter, isToday && { color: tier.accent }]}>{letter}</Text>
            <View style={[styles.dayCircle, done && { backgroundColor: tier.accent, borderColor: tier.accent }]}>
              {done ? (
                <Svg width={16} height={16} viewBox="0 0 16 16">
                  <Path
                    d="M3.5 8.5l3 3 6-7"
                    stroke="#1C1916"
                    strokeWidth={2.4}
                    fill="none"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                </Svg>
              ) : null}
              {isToday ? (
                <Animated.View style={[styles.dayToday, { borderColor: tier.accent }, todayStyle]}>
                  <Image
                    source={tier.celebrate}
                    autoplay={!still}
                    cachePolicy="memory"
                    contentFit="contain"
                    transition={0}
                    accessible={false}
                    style={{ width: 24, height: 24 }}
                  />
                </Animated.View>
              ) : null}
            </View>
          </View>
        );
      })}
    </View>
  );
}

// ─── The moment ────────────────────────────────────────────────────────────

type Phase = 'waiting' | 'counting' | 'landed' | 'fallback';

/**
 * A real `Modal`, so screen readers stay inside it (iOS and Android both treat
 * it as its own window) and Android's back goes to `onRequestClose`. Nothing
 * moves until the reduce-motion setting has been read, so someone who asked
 * for less motion never sees the spring first. The setting is then fixed for
 * this moment's life; switching it on mid-count only finishes the count.
 */
/** Put a screen reader's focus on a view (iOS VoiceOver, Android TalkBack). */
function focusFor(view: View | Text | null) {
  if (Platform.OS === 'web' || !view) return;
  const tag = findNodeHandle(view);
  if (tag != null) AccessibilityInfo.setAccessibilityFocus(tag);
}

export function DoneCelebration({
  streak,
  previous,
  onDone,
  returnFocusTo,
}: {
  /** The streak after this reading, once the server has it; null until then. */
  streak: number | null;
  /**
   * The streak before this reading, when known. It decides what the reading
   * achieved: 9 → 11 after a Grace Day still unlocks Golden Fire, and a reading
   * on a day already counted (10 → 10) celebrates nothing again.
   */
  previous?: number | null;
  onDone: () => void;
  /**
   * Where a screen reader's focus goes once it closes: the reader's "Done for
   * today" pill, which replaces the Mark as done button. (On the web, the
   * Modal gives focus back by itself.)
   */
  returnFocusTo?: RefObject<View | null>;
}) {
  const setting = useReduceMotionSetting();
  const stillAtOpen = useRef<boolean | null>(null);
  if (stillAtOpen.current == null && setting != null) stillAtOpen.current = setting;
  const controls = useRef<{ back: () => void } | null>(null);

  const close = useCallback(() => {
    onDone();
    // After the Modal's window has gone, or the focus lands on nothing.
    setTimeout(() => focusFor(returnFocusTo?.current ?? null), 350);
  }, [onDone, returnFocusTo]);

  return (
    <Modal
      visible
      transparent
      animationType="none"
      statusBarTranslucent
      navigationBarTranslucent
      onRequestClose={() => controls.current?.back()}
    >
      {stillAtOpen.current == null ? null : (
        <Moment
          streak={streak}
          previous={previous}
          onDone={close}
          still={stillAtOpen.current}
          stillNow={setting ?? stillAtOpen.current}
          controls={controls}
        />
      )}
    </Modal>
  );
}

function Moment({
  streak,
  previous,
  onDone,
  still,
  stillNow,
  controls,
}: {
  streak: number | null;
  previous: number | null | undefined;
  onDone: () => void;
  still: boolean;
  stillNow: boolean;
  controls: React.MutableRefObject<{ back: () => void } | null>;
}) {
  const sounds = useStreakSounds();
  const days = streak != null && streak > 0 ? streak : null;
  const tier = fireTier(days);
  const milestone = milestoneFor(days, previous);
  /** A new colour of fire with this reading: the flame starts in the old one and changes on landing. */
  const unlocked = startsFire(days, previous);
  const before = fireBefore(days, previous);
  /**
   * Reduce motion as it is now. The milestone pieces follow it live, so
   * switching it on part-way settles them and stops their beats (the count
   * itself is finished by `stillNow` below).
   */
  const quiet = still || stillNow;

  /**
   * waiting → counting → landed, or waiting → fallback when the streak never
   * comes. A streak that arrives after the fallback still counts and lands.
   */
  const [phase, setPhase] = useState<Phase>('waiting');
  /** The number on screen while counting. */
  const [shown, setShown] = useState(0);
  const skip = useRef<(() => void) | null>(null);
  const done = phase === 'landed' || phase === 'fallback';
  const heading = useRef<Text>(null);

  // A screen reader starts inside the moment, on its heading. (The Modal keeps
  // it there; this only decides where it begins.)
  useEffect(() => {
    const timer = setTimeout(() => focusFor(heading.current), 300);
    return () => clearTimeout(timer);
  }, []);

  const scrim = useEntrance(0, 220);
  const flameIn = useSharedValue(0);
  const build = useSharedValue(0);
  const tick = useSharedValue(0);
  const slam = useSharedValue(0);
  const flare = useSharedValue(0);
  const shake = useSharedValue(0);
  const burst = useSharedValue(0);
  const wave1 = useSharedValue(0);
  const wave2 = useSharedValue(0);
  const ignite = useSharedValue(0);
  const after = useSharedValue(0);
  const numberIn = useSharedValue(0);
  const leave = useSharedValue(1);
  /** 0 = the old fire, 1 = the new one (only moves on a new-fire day). */
  const change = useSharedValue(unlocked ? 0 : 1);
  const wings = useSharedValue(0);
  const trophy = useSharedValue(0);
  const badge = useSharedValue(0);
  // The streak usually arrives after opening, and the initial value above
  // only counts once: when it comes, put the old fire back in front if this
  // day starts a new one, so the change still happens on the landing.
  useEffect(() => {
    if (days == null || phase === 'landed') return;
    change.value = unlocked ? 0 : 1;
    // Only when the streak arrives; the landing sets `change` itself.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [days, previous]);

  // 1. The flame drops in.
  useEffect(() => {
    flameIn.value = still
      ? withTiming(1, { duration: 240, ...TIMING })
      : withDelay(80, withSpring(1, POP_SPRING), NEVER);
  }, [flameIn, still]);

  // The streak usually arrives a moment after opening (Today is fetched again
  // once the reading is marked). If it has not come by now, say done anyway.
  useEffect(() => {
    if (days != null) return;
    const timer = setTimeout(() => setPhase((p) => (p === 'waiting' ? 'fallback' : p)), GIVE_UP_MS);
    return () => clearTimeout(timer);
  }, [days]);

  // When it does come, count — even if the fallback is already showing.
  useEffect(() => {
    if (days == null) return;
    setPhase((p) => (p === 'waiting' || p === 'fallback' ? 'counting' : p));
  }, [days]);

  // 2. The count, from 0 up. Runs only in the counting phase, so landing (or a
  //    later change of setting) never starts it again.
  useEffect(() => {
    if (phase !== 'counting' || days == null) return;
    const target = days;
    // Hide the fallback line while counting; the landing brings the rest back.
    after.value = withTiming(0, { duration: 160, ...TIMING });
    // The number shows as the count starts, once the flame has landed.
    numberIn.value = still
      ? withTiming(1, { duration: 200, ...TIMING })
      : withDelay(COUNT_START - 160, withTiming(1, { duration: 200, ...TIMING }), NEVER);
    let raf = 0;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const finish = () => {
      clearTimeout(timer);
      cancelAnimationFrame(raf);
      skip.current = null;
      build.value = 1;
      setShown(target);
      setPhase('landed');
    };
    if (still) {
      finish();
      return;
    }
    let start: number | null = null;
    let last = 0;
    let lastBuzz = 0;
    const duration = countDuration(target);
    const step = (now: number) => {
      if (start == null) start = now;
      const p = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - p, 3);
      build.value = eased;
      const n = p >= 1 ? target : Math.min(target - 1, Math.floor(eased * target));
      if (n !== last) {
        last = n;
        setShown(n);
        if (n < target) {
          tick.value = withSequence(
            withTiming(1, { duration: 40, ...TIMING }),
            withTiming(0, { duration: 160, ...TIMING }),
          );
          // Phones blur ticks closer than this into one long buzz (and the
          // sounds into a rattle).
          if (now - lastBuzz > 45) {
            lastBuzz = now;
            buzz('tick');
            sounds.tick(eased);
          }
        }
      }
      if (p < 1) raf = requestAnimationFrame(step);
      else finish();
    };
    timer = setTimeout(() => {
      raf = requestAnimationFrame(step);
    }, COUNT_START);
    skip.current = finish;
    return () => {
      clearTimeout(timer);
      cancelAnimationFrame(raf);
      skip.current = null;
    };
  }, [phase, days, still, after, build, tick, numberIn, sounds]);

  // Reduce motion switched on mid-count: finish it now.
  useEffect(() => {
    if (stillNow) skip.current?.();
  }, [stillNow]);

  // 3. The landing, or the quiet "done" of the fallback.
  useEffect(() => {
    if (phase === 'landed') {
      buzz('land');
      sounds.land();
      AccessibilityInfo.announceForAccessibility(
        `Done for today. ${days}-day streak.` +
          (milestone?.kind === 'year'
            ? ` ${milestone.years === 1 ? 'One whole year' : `${milestone.years} years`}.` +
              (unlocked ? ` New fire: ${milestone.tier.name}.` : '')
            : milestone?.kind === 'new-fire'
              ? ` New fire: ${milestone.tier.name}.`
              : milestone
                ? ` ${days}-day milestone.`
                : ''),
      );
      if (!quiet) {
        slam.value = withSequence(
          withTiming(1, { duration: 90, ...TIMING }),
          withSpring(0, { damping: 6, stiffness: 240, reduceMotion: NEVER }),
        );
        flare.value = withSequence(
          withTiming(1, { duration: 120, ...TIMING }),
          withTiming(0, { duration: 700, easing: EASE_IN_OUT, reduceMotion: NEVER }),
        );
        shake.value = withSequence(
          ...[1, -1, 0.7, -0.6, 0.35, -0.2, 0].map((v) =>
            withTiming(v, { duration: 45, easing: Easing.linear, reduceMotion: NEVER }),
          ),
        );
        burst.value = withTiming(1, { duration: 820, easing: Easing.out(Easing.quad), reduceMotion: NEVER });
        wave1.value = withTiming(1, { duration: 700, ...TIMING });
        wave2.value = withDelay(140, withTiming(1, { duration: 800, ...TIMING }), NEVER);
        ignite.value = withDelay(220, withSpring(1, POP_SPRING), NEVER);
        change.value = withTiming(1, { duration: 260, ...TIMING });
        if (milestone?.kind === 'new-fire') {
          wings.value = withDelay(120, withSpring(1, { damping: 11, stiffness: 120, reduceMotion: NEVER }), NEVER);
        } else if (milestone) {
          trophy.value = withDelay(180, withSpring(1, POP_SPRING), NEVER);
        }
        badge.value = withDelay(420, withSpring(1, POP_SPRING), NEVER);
      } else {
        ignite.value = withTiming(1, { duration: 240, ...TIMING });
        change.value = 1;
        wings.value = withTiming(1, { duration: 240, ...TIMING });
        trophy.value = withTiming(1, { duration: 240, ...TIMING });
        badge.value = withTiming(1, { duration: 240, ...TIMING });
      }
    } else if (phase === 'fallback') {
      AccessibilityInfo.announceForAccessibility('Done for today.');
    } else {
      return;
    }
    after.value = withDelay(quiet ? 0 : 260, withTiming(1, { duration: 380, ...TIMING }), NEVER);
    // Runs on each change of phase; the shared values are stable.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [phase]);

  // Reduce motion switched on after the landing: stop whatever is still
  // moving (the wings opening, the trophy's pop, the flare) at its end state.
  useEffect(() => {
    if (!stillNow || phase !== 'landed') return;
    const settle = (v: SharedValue<number>, to: number) => {
      cancelAnimation(v);
      v.value = to;
    };
    [slam, flare, shake].forEach((v) => settle(v, 0));
    [burst, wave1, wave2, ignite, change, wings, trophy, badge, after].forEach((v) => settle(v, 1));
    // The shared values are stable.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stillNow, phase]);

  // A stretch of time: a rising tick and a light tap on each beat (a week of
  // the month, a month of the season, the half year or the year).
  const span: Span | null = milestone && milestone.kind in BEATS ? (milestone.kind as Span) : null;
  useEffect(() => {
    if (phase !== 'landed' || !span || quiet) return;
    const { n, start, gap } = BEATS[span];
    const timers = Array.from({ length: n }, (_, i) =>
      setTimeout(
        () => {
          sounds.tick(i / (n - 1));
          buzz('tick');
        },
        start + i * gap + 120,
      ),
    );
    return () => timers.forEach(clearTimeout);
  }, [phase, span, quiet, sounds]);

  const dismiss = useCallback(() => {
    leave.value = withTiming(0, { duration: LEAVE_MS, ...TIMING }, (finished) => {
      if (finished) runOnJS(onDone)();
    });
  }, [leave, onDone]);

  // Android's back (via the Modal): skip the count first, then leave.
  useEffect(() => {
    controls.current = {
      back: () => {
        if (skip.current) skip.current();
        else if (done) dismiss();
      },
    };
    return () => {
      controls.current = null;
    };
  }, [controls, dismiss, done]);

  const scrimStyle = useAnimatedStyle(() => ({ opacity: scrim.value * leave.value }));
  const stageStyle = useAnimatedStyle(() => ({ transform: [{ translateX: shake.value * 9 }] }));
  const glowStyle = useAnimatedStyle(() => {
    const s = Math.min(1, flameIn.value);
    return {
      opacity: s * (0.6 + 0.4 * build.value) + 0.3 * flare.value,
      transform: [{ scale: still ? 1 : 0.6 + 0.3 * s + 0.2 * build.value + 0.18 * flare.value }],
    };
  });
  const bedStyle = useAnimatedStyle(() => ({ opacity: Math.min(1, flameIn.value) }));
  const flameStyle = useAnimatedStyle(() => {
    const s = flameIn.value;
    return {
      opacity: Math.min(1, s * 1.5),
      transform: still
        ? []
        : [{ translateY: (1 - s) * -60 }, { scale: 0.3 + 0.62 * s + 0.12 * build.value + 0.14 * flare.value }],
    };
  });
  const oldFireStyle = useAnimatedStyle(() => ({ opacity: 1 - change.value }));
  const newFireStyle = useAnimatedStyle(() => ({ opacity: change.value }));
  const badgeStyle = useAnimatedStyle(() => ({
    opacity: Math.min(1, badge.value * 1.5),
    transform: still ? [] : [{ scale: 0.6 + 0.4 * badge.value }],
  }));
  const numberStyle = useAnimatedStyle(() => ({
    opacity: numberIn.value,
    transform: [{ scale: still ? 1 : 1 + 0.1 * tick.value + 0.45 * slam.value }],
  }));
  // The moment draws behind the status and navigation bars (the Modal is
  // translucent), so its edges keep clear of them.
  const insets = useSafeAreaInsets();
  const afterStyle = useAnimatedStyle(() => ({
    opacity: after.value,
    transform: [{ translateY: still ? 0 : (1 - after.value) * 16 }],
  }));

  return (
    <Animated.View style={[StyleSheet.absoluteFill, styles.scrim, scrimStyle]}>
      {/* Centred when there is room; scrolls when there is not (a small phone,
          a larger display size or font, a split-screen pane). Continue is not
          in here: it is pinned below, so it is never under the fold or behind
          Android's navigation bar. */}
      <ScrollView
        bounces={false}
        style={styles.scrollArea}
        contentContainerStyle={[styles.scroll, { paddingTop: insets.top }]}
        showsVerticalScrollIndicator={false}
      >
      {/* A tap anywhere during the count skips to the landing. */}
      <Pressable onPress={() => skip.current?.()} accessible={false} style={styles.fill}>
        <Text ref={heading} style={styles.kicker} accessibilityRole="header">
          DONE FOR TODAY
        </Text>

        <Animated.View style={[styles.stage, stageStyle]} pointerEvents="none">
          <Animated.View style={[styles.glow, glowStyle]}>
            <Svg width={GLOW} height={GLOW}>
              <Defs>
                <RadialGradient id="streak-glow" cx="50%" cy="50%" r="50%">
                  <Stop offset="0" stopColor={tier.glow[0]} stopOpacity={0.62} />
                  <Stop offset="0.4" stopColor={tier.glow[1]} stopOpacity={0.26} />
                  <Stop offset="1" stopColor={tier.glow[2]} stopOpacity={0} />
                </RadialGradient>
              </Defs>
              <Circle cx={GLOW / 2} cy={GLOW / 2} r={GLOW / 2} fill="url(#streak-glow)" />
            </Svg>
          </Animated.View>
          <Animated.View style={[styles.bed, bedStyle]}>
            <Svg width={200} height={40}>
              <Defs>
                <RadialGradient id="streak-bed" cx="50%" cy="50%" r="50%">
                  <Stop offset="0" stopColor={tier.glow[1]} stopOpacity={0.75} />
                  <Stop offset="0.55" stopColor={tier.glow[2]} stopOpacity={0.25} />
                  <Stop offset="1" stopColor={tier.glow[2]} stopOpacity={0} />
                </RadialGradient>
              </Defs>
              <Ellipse cx={100} cy={20} rx={100} ry={20} fill="url(#streak-bed)" />
            </Svg>
          </Animated.View>

          {!still && <Shockwave t={wave1} size={170} color={tier.accent} />}
          {!still && <Shockwave t={wave2} size={170} color={tier.accent} />}

          {milestone?.kind === 'year' && phase === 'landed' && <YearRing tier={tier} still={quiet} />}
          {milestone?.kind === 'month' && phase === 'landed' && <Moon still={quiet} />}
          {milestone?.kind === 'quarter' && phase === 'landed' && <SeasonRing tier={tier} still={quiet} />}
          {milestone?.kind === 'half' && phase === 'landed' && <SunRays tier={tier} still={quiet} />}
          {milestone?.kind === 'new-fire' && <Wings open={wings} still={quiet} tier={tier} />}
          {milestone?.kind === 'ten' && <Trophy t={trophy} still={quiet} />}

          <Animated.View style={[styles.flame, flameStyle]}>
            {/* Both fires are loaded from the start, so the change on landing
                is a crossfade and never a blank frame while one decodes. */}
            {before !== tier && (
              <Animated.View style={[StyleSheet.absoluteFill, oldFireStyle]}>
                <Image
                  source={before.celebrate}
                  autoplay={!still}
                  cachePolicy="memory"
                  contentFit="contain"
                  transition={0}
                  accessible={false}
                  style={{ width: FLAME, height: FLAME }}
                />
              </Animated.View>
            )}
            <Animated.View style={[StyleSheet.absoluteFill, newFireStyle]}>
              <Image
                source={tier.celebrate}
                autoplay={!still}
                cachePolicy="memory"
                contentFit="contain"
                transition={0}
                accessible={false}
                style={{ width: FLAME, height: FLAME }}
              />
            </Animated.View>
          </Animated.View>

          {!still && EMBERS.map((e, i) => <Ember key={i} {...e} color={before.sparks[i % before.sparks.length]} />)}
          {!still &&
            BURST.map((b, i) => <Spark key={i} {...b} color={tier.sparks[i % tier.sparks.length]} burst={burst} />)}
        </Animated.View>

        {/* The count. Its space is kept from the start so nothing jumps. */}
        <View style={styles.numberSlot}>
          {days != null ? (
            <Animated.Text
              style={[
                styles.number,
                {
                  color: (phase === 'landed' ? tier : before).accent,
                  // All three together: react-native-web rebuilds text-shadow only from the full set.
                  textShadowColor: `${(phase === 'landed' ? tier : before).glow[1]}A6`,
                  textShadowRadius: 24,
                  textShadowOffset: { width: 0, height: 0 },
                },
                numberStyle,
              ]}
              accessibilityLabel={`${days}-day streak`}
            >
              {shown}
            </Animated.Text>
          ) : null}
        </View>

        <Animated.View style={[styles.after, afterStyle]} pointerEvents={done ? 'auto' : 'none'}>
          {days != null ? (
            <>
              <Text style={styles.label}>day streak</Text>
              {milestone ? (
                <Animated.View
                  style={[styles.badge, { borderColor: tier.accent, backgroundColor: `${tier.accent}22` }, badgeStyle]}
                >
                  <Text style={[styles.badgeKicker, { color: tier.accent }]}>
                    {milestone.kind === 'year'
                      ? yearsWords(milestone.years) + (unlocked ? ' · NEW FIRE' : '')
                      : milestone.kind === 'month' || milestone.kind === 'quarter' || milestone.kind === 'half'
                        ? SPAN_WORDS[milestone.kind]
                        : milestone.kind === 'new-fire'
                        ? 'NEW FIRE UNLOCKED'
                        : `${days}-DAY MILESTONE`}
                  </Text>
                  <Text style={styles.badgeName}>
                    {tier.emoji} {tier.name}
                  </Text>
                </Animated.View>
              ) : null}
              <Week days={days} ignite={ignite} still={still} tier={tier} />
              <Text style={styles.message}>{message(days, milestone, unlocked)}</Text>
            </>
          ) : (
            <Text style={styles.message}>Your reading is marked. See you tomorrow.</Text>
          )}
        </Animated.View>
      </Pressable>
      </ScrollView>
      <Animated.View
        style={[styles.footer, { paddingBottom: insets.bottom + 20 }, afterStyle]}
        pointerEvents={done ? 'auto' : 'none'}
      >
        <Pressable
          onPress={dismiss}
          disabled={!done}
          accessibilityRole="button"
          accessibilityLabel="Continue"
          style={({ pressed }) => [styles.button, pressed && styles.buttonPressed]}
        >
          <Text style={styles.buttonText}>Continue</Text>
        </Pressable>
      </Animated.View>
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  scrim: { backgroundColor: 'rgba(16,10,6,0.96)' },
  scrollArea: { flex: 1 },
  scroll: { flexGrow: 1 },
  fill: { flexGrow: 1, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 24, paddingVertical: 32 },
  kicker: {
    fontFamily: 'Inter_700Bold',
    fontSize: 13,
    letterSpacing: 2.4,
    color: 'rgba(255,227,163,0.85)',
    marginBottom: 4,
  },
  stage: { width: STAGE_W, height: STAGE_H },
  glow: { position: 'absolute', left: (STAGE_W - GLOW) / 2, top: GLOW_CY - GLOW / 2, width: GLOW, height: GLOW },
  bed: { position: 'absolute', left: (STAGE_W - 200) / 2, top: STAGE_H - 28, width: 200, height: 40 },
  flame: {
    position: 'absolute',
    left: (STAGE_W - FLAME) / 2,
    top: STAGE_H - FLAME,
    width: FLAME,
    height: FLAME,
    // Grow up from the coals rather than out from the middle.
    transformOrigin: 'bottom',
  },
  numberSlot: { height: 104, justifyContent: 'center', alignItems: 'center', marginTop: 4 },
  number: {
    fontFamily: 'Inter_800ExtraBold',
    fontSize: 96,
    lineHeight: 104,
    letterSpacing: -2,
    color: '#FFC857',
    fontVariant: ['tabular-nums'],
    textShadowColor: 'rgba(255,138,31,0.65)',
    textShadowRadius: 24,
    textShadowOffset: { width: 0, height: 0 },
  },
  // Tall enough for the label, week and message from the start, so the flame
  // and number do not jump when a late streak fills it in.
  after: { alignItems: 'center', width: '100%', maxWidth: 360, minHeight: 172 },
  footer: { alignSelf: 'center', width: '100%', maxWidth: 408, paddingHorizontal: 24, paddingTop: 12 },
  label: { fontFamily: 'Inter_800ExtraBold', fontSize: 22, lineHeight: 28, color: '#FFFFFF', marginTop: -4 },
  week: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignSelf: 'stretch',
    marginTop: 22,
    paddingHorizontal: 14,
    paddingVertical: 12,
    borderRadius: 20,
    backgroundColor: 'rgba(255,255,255,0.06)',
    borderWidth: 1,
    borderColor: 'rgba(255,200,87,0.18)',
  },
  weekDay: { alignItems: 'center', gap: 6 },
  weekLetter: { fontFamily: 'Inter_700Bold', fontSize: 12, color: 'rgba(255,255,255,0.55)' },
  dayCircle: {
    width: DAY,
    height: DAY,
    borderRadius: DAY / 2,
    borderWidth: 2,
    borderColor: 'rgba(255,255,255,0.16)',
    alignItems: 'center',
    justifyContent: 'center',
  },
  dayToday: {
    position: 'absolute',
    left: -2,
    top: -2,
    width: DAY,
    height: DAY,
    borderRadius: DAY / 2,
    backgroundColor: 'rgba(255,255,255,0.12)',
    borderWidth: 2,
    alignItems: 'center',
    justifyContent: 'center',
  },
  moon: {
    position: 'absolute',
    left: 0,
    top: 0,
    width: MOON,
    height: MOON,
    borderRadius: MOON / 2,
    overflow: 'hidden',
    backgroundColor: '#FFF6D6',
  },
  moonShadow: {
    position: 'absolute',
    left: 0,
    top: 0,
    width: MOON,
    height: MOON,
    borderRadius: MOON / 2,
    backgroundColor: '#110B07',
  },
  trophy: { position: 'absolute', left: STAGE_W / 2 + 46, top: 6 },
  badge: {
    marginTop: 14,
    paddingHorizontal: 18,
    paddingVertical: 8,
    borderRadius: 18,
    borderWidth: 1.5,
    alignItems: 'center',
  },
  badgeKicker: { fontFamily: 'Inter_800ExtraBold', fontSize: 11, letterSpacing: 1.8 },
  badgeName: { fontFamily: 'Inter_800ExtraBold', fontSize: 18, lineHeight: 24, color: '#FFFFFF', marginTop: 2 },
  message: {
    fontFamily: 'Inter_600SemiBold',
    fontSize: 16,
    lineHeight: 23,
    color: 'rgba(255,255,255,0.82)',
    textAlign: 'center',
    marginTop: 18,
  },
  button: {
    alignSelf: 'stretch',
    height: 54,
    borderRadius: 27,
    backgroundColor: '#FFC857',
    alignItems: 'center',
    justifyContent: 'center',
  },
  buttonPressed: { opacity: 0.85, transform: [{ scale: 0.98 }] },
  buttonText: { fontFamily: 'Inter_800ExtraBold', fontSize: 17, letterSpacing: 0.3, color: '#1C1916' },
});
