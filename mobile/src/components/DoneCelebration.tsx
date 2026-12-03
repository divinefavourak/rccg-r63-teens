import { memo, useEffect, useMemo, useRef, useState } from 'react';
import { AccessibilityInfo, Pressable, StyleSheet, Text, View } from 'react-native';
import { Image } from 'expo-image';
import Animated, {
  cancelAnimation,
  Easing,
  ReduceMotion,
  runOnJS,
  useAnimatedStyle,
  useSharedValue,
  withDelay,
  withRepeat,
  withSequence,
  withTiming,
  type SharedValue,
} from 'react-native-reanimated';
import Svg, { Circle, Defs, Ellipse, RadialGradient, Stop } from 'react-native-svg';

import { useReduceMotionPreference } from './Flame';

/**
 * The moment after "Mark as done": the flame catches.
 *
 * `06-user-flows.md` flow 5 and the celebration rules in
 * `09-design-principles.md`: warm amber, eased with no springs, never blocking
 * (any tap ends it), and no confetti storms. In order:
 *
 *  1. A warm glow blooms on the dark scrim, over a soft bed of coals.
 *  2. The flame catches: it grows up from its base (not from its centre), the
 *     way a real fire takes, and keeps burning (an animated WebP loop).
 *  3. "Done for today" rises into place, then the streak pill.
 *  4. The streak rolls over, yesterday's day sliding up and out as today's
 *     comes in, and at that moment the flame flares once and a ring breathes
 *     out of it. The growth the teen just earned is what the motion shows.
 *  5. Embers drift up for as long as it stays; the glow breathes with the fire.
 *
 * It leaves by itself after about 3.5 seconds, or at a tap. With "reduce
 * motion" on, the same card fades in and out with a still flame and no embers.
 *
 * The artwork is the design kit's animated fire (`assets/fire-celebrate.webp`,
 * 240px, 26 frames at 24fps, real alpha), the same flame `Flame.tsx` shows at
 * streak size.
 */
const FIRE = require('../../assets/fire-celebrate.webp');

const EASE_OUT = Easing.out(Easing.cubic);
const EASE_IN_OUT = Easing.inOut(Easing.sin);

/** How long it stays before leaving by itself. */
const HOLD_MS = 3400;
/** If the streak turns up late, it still gets this long on screen after rolling. */
const AFTER_ROLL_MS = 1700;
const LEAVE_MS = 280;
/** The number rolls over (and the flame flares) no sooner than this after opening… */
const ROLL_AT = 1000;
/** …and never sooner than this after the streak pill appears. */
const ROLL_AFTER_PILL = 560;

/** The flame is drawn into the bottom of its square frame, so it grows from there. */
const FLAME = 168;
const STAGE_W = 300;
const STAGE_H = 236;
/** The glow sits on the body of the flame, a little below the middle of its frame. */
const GLOW = 300;
const GLOW_CY = STAGE_H - FLAME * 0.42;
/** Where embers leave the flame. */
const EMBER_Y = STAGE_H - FLAME * 0.5;

/**
 * Reanimated's default (`ReduceMotion.System`) finishes a timing at once when
 * the system asks for less motion, and on Android that is also any phone in
 * battery saver, which would cut even the fades. Motion here is gated by the
 * person's own setting instead (`still`): transforms are switched off there,
 * and the fades always run.
 */
const TIMING = { easing: EASE_OUT, reduceMotion: ReduceMotion.Never } as const;

/** A 0 → 1 value that starts after `delay` ms and takes `duration` ms. */
function useEntrance(delay: number, duration: number): SharedValue<number> {
  const progress = useSharedValue(0);
  useEffect(() => {
    progress.value = withDelay(delay, withTiming(1, { duration, ...TIMING }), ReduceMotion.Never);
  }, [progress, delay, duration]);
  return progress;
}

/** A value that sweeps 0 → 1 → 0 forever, for the glow's breathing. */
function useBreath(delay: number, period: number, run: boolean): SharedValue<number> {
  const breath = useSharedValue(0);
  useEffect(() => {
    if (!run) return;
    breath.value = withDelay(
      delay,
      withRepeat(
        withTiming(1, { duration: period / 2, easing: EASE_IN_OUT, reduceMotion: ReduceMotion.Never }),
        -1,
        true,
        undefined,
        ReduceMotion.Never,
      ),
      ReduceMotion.Never,
    );
    return () => cancelAnimation(breath);
  }, [breath, delay, period, run]);
  return breath;
}

// ─── Embers ────────────────────────────────────────────────────────────────

type EmberSpec = {
  /** Start, across from the flame's centre line (dp). */
  x: number;
  /** How far up it drifts before it is gone. */
  rise: number;
  /** Side-to-side wander, and where in that wander it starts. */
  sway: number;
  phase: number;
  size: number;
  color: string;
  delay: number;
  duration: number;
};

/** Fire colours only: these are sparks off the flame, not party confetti. */
const EMBERS: EmberSpec[] = [
  { x: -14, rise: 170, sway: 10, phase: 0.0, size: 5, color: '#FFD166', delay: 380, duration: 1700 },
  { x: 18, rise: 150, sway: 12, phase: 2.1, size: 4, color: '#FF9F43', delay: 520, duration: 1500 },
  { x: -30, rise: 130, sway: 8, phase: 4.0, size: 3, color: '#FFE8A3', delay: 700, duration: 1400 },
  { x: 4, rise: 190, sway: 14, phase: 1.2, size: 4, color: '#FFB347', delay: 860, duration: 1900 },
  { x: 32, rise: 140, sway: 9, phase: 3.3, size: 3, color: '#FFD166', delay: 1000, duration: 1550 },
  { x: -22, rise: 175, sway: 13, phase: 5.1, size: 4, color: '#FF8C42', delay: 1180, duration: 1800 },
  { x: 12, rise: 125, sway: 7, phase: 0.7, size: 3, color: '#FFE8A3', delay: 1340, duration: 1350 },
  { x: -6, rise: 160, sway: 11, phase: 2.8, size: 5, color: '#FFB347', delay: 1500, duration: 1650 },
];

const Ember = memo(function Ember({ x, rise, sway, phase, size, color, delay, duration }: EmberSpec) {
  const t = useSharedValue(0);
  useEffect(() => {
    t.value = withDelay(
      delay,
      withRepeat(
        withTiming(1, { duration, easing: Easing.out(Easing.quad), reduceMotion: ReduceMotion.Never }),
        -1,
        false,
        undefined,
        ReduceMotion.Never,
      ),
      ReduceMotion.Never,
    );
    return () => cancelAnimation(t);
  }, [t, delay, duration]);

  const style = useAnimatedStyle(() => {
    const p = t.value;
    // In quickly, burn for a while, then cool away well before the top.
    const opacity = p < 0.12 ? p / 0.12 : p < 0.5 ? 1 : Math.max(0, 1 - (p - 0.5) / 0.5);
    return {
      opacity,
      transform: [
        { translateX: x + Math.sin(p * Math.PI * 2 + phase) * sway },
        { translateY: -rise * p },
        { scale: 1 - 0.55 * p },
      ],
    };
  });

  return (
    <Animated.View
      pointerEvents="none"
      style={[
        {
          position: 'absolute',
          left: STAGE_W / 2 - size / 2,
          top: EMBER_Y - size / 2,
          width: size,
          height: size,
          borderRadius: size / 2,
          backgroundColor: color,
          // A touch of bloom on iOS; Android ignores coloured shadows on views.
          shadowColor: color,
          shadowOpacity: 0.9,
          shadowRadius: 4,
          shadowOffset: { width: 0, height: 0 },
        },
        style,
      ]}
    />
  );
});

// ─── The streak ────────────────────────────────────────────────────────────

const NUMBER_H = 26;
/** The pill's height: the number line, its padding and its border. */
const PILL_H = NUMBER_H + 2 * 6 + 2 * 1;

/**
 * "Day 12 🌱" in a warm pill. Mounted only once the streak is known, so it
 * fades in on its own; then yesterday's number rolls up and out as today's
 * comes in. Day one has nothing to roll from and simply appears.
 */
function StreakPill({ days, still, rollDelay }: { days: number; still: boolean; rollDelay: number }) {
  const shown = useEntrance(still ? 0 : 80, 340);
  const roll = useEntrance(still ? 0 : rollDelay, 380);
  const rolls = !still && days > 1;

  const pillStyle = useAnimatedStyle(() => ({
    opacity: shown.value,
    transform: [{ translateY: still ? 0 : (1 - shown.value) * 6 }],
  }));
  const nextStyle = useAnimatedStyle(() =>
    rolls
      ? { opacity: roll.value, transform: [{ translateY: (1 - roll.value) * NUMBER_H }] }
      : { opacity: 1, transform: [{ translateY: 0 }] },
  );
  const prevStyle = useAnimatedStyle(() => ({
    opacity: 1 - roll.value,
    transform: [{ translateY: -roll.value * NUMBER_H }],
  }));

  return (
    <Animated.View style={[styles.pill, pillStyle]}>
      <Text style={styles.pillText}>Day </Text>
      <View style={styles.numberWindow}>
        <Animated.Text style={[styles.pillText, styles.number, nextStyle]}>{days}</Animated.Text>
        {rolls ? (
          <Animated.Text style={[styles.pillText, styles.number, styles.numberPrev, prevStyle]}>
            {days - 1}
          </Animated.Text>
        ) : null}
      </View>
      <Text style={styles.pillText}> 🌱</Text>
    </Animated.View>
  );
}

// ─── The moment ────────────────────────────────────────────────────────────

export function DoneCelebration({
  streak,
  onDone,
}: {
  /** The streak after this reading, once the server has it; null hides the line. */
  streak: number | null;
  onDone: () => void;
}) {
  const still = useReduceMotionPreference();

  const scrim = useEntrance(0, 240);
  const glow = useEntrance(still ? 0 : 40, still ? 240 : 420);
  const flame = useEntrance(still ? 0 : 140, still ? 240 : 420);
  const words = useEntrance(still ? 0 : 380, 360);
  const breath = useBreath(700, 2400, !still);
  /** 0 at rest; the flare runs 0 → 1 → 0 when the streak rolls over. */
  const flare = useSharedValue(0);
  const ring = useSharedValue(0);
  const leave = useSharedValue(1);

  useEffect(() => {
    AccessibilityInfo.announceForAccessibility('Done for today.');
  }, []);

  const dismiss = useMemo(
    () => () => {
      leave.value = withTiming(0, { duration: LEAVE_MS, ...TIMING }, (finished) => {
        if (finished) runOnJS(onDone)();
      });
    },
    [leave, onDone],
  );

  // The streak usually arrives a moment after opening (Today is fetched again
  // once the reading is marked). When it does, fix when the number rolls over:
  // late enough to be read, counted from the pill's own appearance.
  const openedAt = useRef(Date.now());
  const known = streak != null;
  const [rollDelay, setRollDelay] = useState<number | null>(null);
  useEffect(() => {
    if (known) setRollDelay((d) => d ?? Math.max(ROLL_AFTER_PILL, ROLL_AT - (Date.now() - openedAt.current)));
  }, [known]);

  // Leave by itself, but give a late roll-over time to be seen.
  useEffect(() => {
    const elapsed = Date.now() - openedAt.current;
    const wait = rollDelay == null ? HOLD_MS - elapsed : Math.max(HOLD_MS - elapsed, rollDelay + AFTER_ROLL_MS);
    const timer = setTimeout(dismiss, Math.max(0, wait));
    return () => clearTimeout(timer);
  }, [dismiss, rollDelay]);

  // The flare and the ring land with the roll-over. Day one has nothing to
  // roll from, so it flares as the number would have turned.
  useEffect(() => {
    if (rollDelay == null || still) return;
    flare.value = withDelay(
      rollDelay,
      withSequence(
        withTiming(1, { duration: 180, ...TIMING }),
        withTiming(0, { duration: 420, easing: EASE_IN_OUT, reduceMotion: ReduceMotion.Never }),
      ),
      ReduceMotion.Never,
    );
    ring.value = withDelay(rollDelay, withTiming(1, { duration: 640, ...TIMING }), ReduceMotion.Never);
  }, [rollDelay, still, flare, ring]);

  const scrimStyle = useAnimatedStyle(() => ({ opacity: scrim.value * leave.value }));
  const glowStyle = useAnimatedStyle(() => ({
    opacity: glow.value * (0.82 + 0.18 * breath.value) + 0.25 * flare.value,
    transform: [{ scale: still ? 1 : 0.55 + 0.45 * glow.value + 0.05 * breath.value + 0.12 * flare.value }],
  }));
  const bedStyle = useAnimatedStyle(() => ({
    opacity: glow.value * (0.75 + 0.25 * breath.value),
  }));
  const flameStyle = useAnimatedStyle(() => ({
    opacity: flame.value,
    transform: still
      ? []
      : [
          { translateY: (1 - flame.value) * 18 },
          { scaleX: 0.5 + 0.5 * flame.value + 0.05 * flare.value },
          { scaleY: 0.2 + 0.8 * flame.value + 0.1 * flare.value },
        ],
  }));
  const ringStyle = useAnimatedStyle(() => ({
    opacity: ring.value === 0 ? 0 : 0.6 * (1 - ring.value),
    transform: [{ scale: 0.55 + 1.1 * ring.value }],
  }));
  const wordsStyle = useAnimatedStyle(() => ({
    opacity: words.value,
    transform: [{ translateY: still ? 0 : (1 - words.value) * 10 }],
  }));

  return (
    <Animated.View style={[StyleSheet.absoluteFill, styles.scrim, scrimStyle]}>
      <Pressable
        onPress={dismiss}
        accessibilityRole="button"
        accessibilityLabel={`Done for today.${streak ? ` Day ${streak} of your streak.` : ''} Tap to close.`}
        style={styles.fill}
      >
        <View style={styles.stage} pointerEvents="none">
          {/* The warmth the flame throws on the dark. */}
          <Animated.View style={[styles.glow, glowStyle]}>
            <Svg width={GLOW} height={GLOW}>
              <Defs>
                <RadialGradient id="done-glow" cx="50%" cy="50%" r="50%">
                  <Stop offset="0" stopColor="#FFB347" stopOpacity={0.55} />
                  <Stop offset="0.38" stopColor="#FF8A1F" stopOpacity={0.24} />
                  <Stop offset="1" stopColor="#FF6A00" stopOpacity={0} />
                </RadialGradient>
              </Defs>
              <Circle cx={GLOW / 2} cy={GLOW / 2} r={GLOW / 2} fill="url(#done-glow)" />
            </Svg>
          </Animated.View>

          {/* Coals: a low ember-red pool the flame stands on. */}
          <Animated.View style={[styles.bed, bedStyle]}>
            <Svg width={180} height={36}>
              <Defs>
                <RadialGradient id="done-bed" cx="50%" cy="50%" r="50%">
                  <Stop offset="0" stopColor="#FF7A1A" stopOpacity={0.7} />
                  <Stop offset="0.55" stopColor="#E0480F" stopOpacity={0.25} />
                  <Stop offset="1" stopColor="#E0480F" stopOpacity={0} />
                </RadialGradient>
              </Defs>
              <Ellipse cx={90} cy={18} rx={90} ry={18} fill="url(#done-bed)" />
            </Svg>
          </Animated.View>

          {/* The breath of the flare, out from the body of the flame. */}
          {!still && <Animated.View style={[styles.ring, ringStyle]} />}

          <Animated.View style={[styles.flame, flameStyle]}>
            <Image
              source={FIRE}
              autoplay={!still}
              cachePolicy="memory"
              contentFit="contain"
              transition={0}
              accessible={false}
              style={{ width: FLAME, height: FLAME }}
            />
          </Animated.View>

          {!still && EMBERS.map((ember, i) => <Ember key={i} {...ember} />)}
        </View>

        <Animated.View style={[styles.words, wordsStyle]}>
          <Text accessibilityRole="header" style={styles.title}>
            Done for today
          </Text>
          {/* The streak usually lands a moment after opening; its space is kept
              from the start so the flame and title do not jump when it does. */}
          {streak && rollDelay != null ? (
            <StreakPill days={streak} still={still} rollDelay={rollDelay} />
          ) : (
            <View style={{ height: PILL_H }} />
          )}
        </Animated.View>
      </Pressable>
    </Animated.View>
  );
}

const RING = 150;

const styles = StyleSheet.create({
  scrim: { backgroundColor: 'rgba(14,10,8,0.88)', zIndex: 50 },
  fill: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: 22, padding: 24 },
  stage: { width: STAGE_W, height: STAGE_H },
  glow: {
    position: 'absolute',
    left: (STAGE_W - GLOW) / 2,
    top: GLOW_CY - GLOW / 2,
    width: GLOW,
    height: GLOW,
  },
  bed: { position: 'absolute', left: (STAGE_W - 180) / 2, top: STAGE_H - 26, width: 180, height: 36 },
  ring: {
    position: 'absolute',
    left: (STAGE_W - RING) / 2,
    top: GLOW_CY - RING / 2,
    width: RING,
    height: RING,
    borderRadius: RING / 2,
    borderWidth: 2,
    borderColor: '#FFC857',
  },
  flame: {
    position: 'absolute',
    left: (STAGE_W - FLAME) / 2,
    top: STAGE_H - FLAME,
    width: FLAME,
    height: FLAME,
    // Grow up from the coals rather than out from the middle.
    transformOrigin: 'bottom',
  },
  words: { alignItems: 'center', gap: 12 },
  title: {
    fontFamily: 'Inter_800ExtraBold',
    fontSize: 28,
    lineHeight: 34,
    letterSpacing: -0.4,
    color: '#FFFFFF',
    textAlign: 'center',
  },
  pill: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: 16,
    paddingVertical: 6,
    borderRadius: 999,
    backgroundColor: 'rgba(255,200,87,0.14)',
    borderWidth: 1,
    borderColor: 'rgba(255,200,87,0.32)',
  },
  pillText: {
    fontFamily: 'Inter_600SemiBold',
    fontSize: 16,
    lineHeight: NUMBER_H,
    color: '#FFE3A3',
  },
  numberWindow: { height: NUMBER_H, overflow: 'hidden', justifyContent: 'center' },
  number: { fontFamily: 'Inter_800ExtraBold', fontVariant: ['tabular-nums'], color: '#FFFFFF', textAlign: 'center' },
  numberPrev: { position: 'absolute', left: 0, right: 0, top: 0 },
});
