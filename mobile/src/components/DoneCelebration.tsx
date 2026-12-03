import { memo, useEffect, useMemo } from 'react';
import { AccessibilityInfo, Pressable, StyleSheet, Text, View } from 'react-native';
import Animated, {
  Easing,
  ReduceMotion,
  runOnJS,
  useAnimatedStyle,
  useSharedValue,
  withDelay,
  withTiming,
  type SharedValue,
} from 'react-native-reanimated';

import { POP } from '../theme/tokens';
import { Object3D } from '../ui/art';
import { useReduceMotionPreference } from './Flame';

/**
 * The moment after "Mark as done": a short, quiet celebration over the reading.
 *
 * `06-user-flows.md` flow 5 ("gentle streak animation, Day 12 🌱, no confetti
 * storms") and the celebration rules in `09-design-principles.md`: warm amber,
 * 300–400ms movements, eased with no springs, never blocking (any tap ends
 * it) and always skippable. An amber disc settles in,
 * one soft ring breathes out from it, a few sparks drift away, and the words
 * rise into place. It leaves by itself after a few seconds, or at a tap.
 *
 * With "reduce motion" on, the same card simply fades in and out.
 */

const EASE_OUT = Easing.out(Easing.cubic);
/** How long it stays before leaving by itself. */
const HOLD_MS = 2800;
const LEAVE_MS = 260;
const DISC = 168;

/** Sparks around the disc: an angle (degrees), how far it drifts, a colour. */
const SPARKS: { angle: number; distance: number; color: string; size: number; delay: number }[] = [
  { angle: -90, distance: 96, color: POP.lime, size: 10, delay: 0 },
  { angle: -40, distance: 104, color: POP.pink, size: 8, delay: 60 },
  { angle: 10, distance: 92, color: POP.sky, size: 9, delay: 30 },
  { angle: 55, distance: 100, color: POP.lime, size: 7, delay: 90 },
  { angle: 110, distance: 94, color: POP.pink, size: 9, delay: 20 },
  { angle: 160, distance: 102, color: POP.sky, size: 8, delay: 70 },
  { angle: 205, distance: 96, color: POP.lime, size: 9, delay: 40 },
  { angle: 250, distance: 90, color: POP.pink, size: 7, delay: 100 },
];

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

const Spark = memo(function Spark({
  angle,
  distance,
  color,
  size,
  delay,
}: (typeof SPARKS)[number]) {
  const t = useEntrance(220 + delay, 400);
  const rad = (angle * Math.PI) / 180;
  const style = useAnimatedStyle(() => ({
    // Out from the edge of the disc, fading as it goes.
    opacity: t.value < 0.15 ? t.value / 0.15 : 1 - (t.value - 0.15) / 0.85,
    transform: [
      { translateX: Math.cos(rad) * (DISC / 2 - 8 + distance * t.value * 0.6) },
      { translateY: Math.sin(rad) * (DISC / 2 - 8 + distance * t.value * 0.6) },
      { scale: 1 - t.value * 0.4 },
    ],
  }));
  return (
    <Animated.View
      pointerEvents="none"
      style={[
        { position: 'absolute', width: size, height: size, borderRadius: size / 2, backgroundColor: color },
        style,
      ]}
    />
  );
});

/** The streak line. Mounted only once the streak is known, so it fades in on its own. */
function StreakLine({ days, still }: { days: number; still: boolean }) {
  const t = useEntrance(still ? 0 : 120, 360);
  const style = useAnimatedStyle(() => ({
    opacity: t.value,
    transform: [{ translateY: still ? 0 : (1 - t.value) * 6 }],
  }));
  return (
    <Animated.Text
      style={[
        { fontFamily: 'Inter_600SemiBold', fontSize: 16, lineHeight: 24, color: 'rgba(255,255,255,0.86)' },
        style,
      ]}
    >
      {`Day ${days} 🌱`}
    </Animated.Text>
  );
}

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
  const disc = useEntrance(still ? 0 : 40, still ? 240 : 380);
  const ring = useEntrance(160, 400);
  const words = useEntrance(still ? 0 : 260, 360);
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

  useEffect(() => {
    const timer = setTimeout(dismiss, HOLD_MS);
    return () => clearTimeout(timer);
  }, [dismiss]);

  const scrimStyle = useAnimatedStyle(() => ({ opacity: scrim.value * leave.value }));
  const discStyle = useAnimatedStyle(() => ({
    opacity: disc.value,
    transform: [{ scale: still ? 1 : 0.86 + 0.14 * disc.value }],
  }));
  const ringStyle = useAnimatedStyle(() => ({
    opacity: still ? 0 : 0.45 * (1 - ring.value),
    transform: [{ scale: 1 + 0.5 * ring.value }],
  }));
  const fireStyle = useAnimatedStyle(() => ({
    opacity: disc.value,
    transform: [{ translateY: still ? 0 : (1 - disc.value) * 14 }],
  }));
  const wordsStyle = useAnimatedStyle(() => ({
    opacity: words.value,
    transform: [{ translateY: still ? 0 : (1 - words.value) * 8 }],
  }));

  return (
    <Animated.View style={[StyleSheet.absoluteFill, styles.scrim, scrimStyle]}>
      <Pressable
        onPress={dismiss}
        accessibilityRole="button"
        accessibilityLabel={`Done for today.${streak ? ` Day ${streak} of your streak.` : ''} Tap to close.`}
        style={styles.fill}
      >
        <View style={styles.stage}>
          <Animated.View
            pointerEvents="none"
            style={[styles.disc, { backgroundColor: POP.amber, position: 'absolute' }, ringStyle]}
          />
          <Animated.View style={[styles.disc, { backgroundColor: POP.amber }, discStyle]}>
            <Animated.View style={fireStyle}>
              <Object3D name="fire" size={96} />
            </Animated.View>
          </Animated.View>
          {!still && SPARKS.map((spark, i) => <Spark key={i} {...spark} />)}
        </View>

        <Animated.View style={[styles.words, wordsStyle]}>
          <Text
            accessibilityRole="header"
            style={{
              fontFamily: 'Inter_800ExtraBold',
              fontSize: 28,
              lineHeight: 34,
              letterSpacing: -0.4,
              color: '#FFFFFF',
              textAlign: 'center',
            }}
          >
            Done for today
          </Text>
          {streak ? <StreakLine days={streak} still={still} /> : null}
        </Animated.View>
      </Pressable>
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  scrim: { backgroundColor: 'rgba(14,12,10,0.82)', zIndex: 50 },
  fill: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: 28, padding: 24 },
  stage: { width: DISC, height: DISC, alignItems: 'center', justifyContent: 'center' },
  disc: {
    width: DISC,
    height: DISC,
    borderRadius: DISC / 2,
    alignItems: 'center',
    justifyContent: 'center',
  },
  words: { alignItems: 'center', gap: 6 },
});
