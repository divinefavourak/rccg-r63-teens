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
  useAnimatedStyle,
  useSharedValue,
  withDelay,
  withRepeat,
  withSequence,
  withSpring,
  withTiming,
  type SharedValue,
} from 'react-native-reanimated';
import Svg, { Circle, Defs, Ellipse, Path, RadialGradient, Stop } from 'react-native-svg';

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
 * Sound (`streakSounds.ts`): a rising tick for each step of the count and a
 * whoosh-and-chime on landing. It respects the silent switch, and stays quiet
 * while a talk is playing.
 */
const FIRE = require('../../assets/fire-celebrate.webp');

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

const FIRE_COLOURS = ['#FFD166', '#FFB347', '#FF8C42', '#FFE8A3', '#FF6B35'];
const MILESTONES = new Set([7, 14, 30, 60, 100, 365]);

/** The line under the week, in the voice of `11-content-strategy.md`. */
function message(days: number): string {
  if (days === 1) return 'Day one. Every fire starts with a spark.';
  if (days === 7) return 'A whole week! God sees it. 🌱';
  if (MILESTONES.has(days)) return `${days} days of showing up. God sees it. 🌱`;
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
  color: string;
  delay: number;
  duration: number;
};

const EMBERS: EmberSpec[] = Array.from({ length: 10 }, (_, i) => ({
  x: ((i * 37) % 70) - 35,
  rise: 140 + ((i * 53) % 70),
  sway: 7 + ((i * 5) % 9),
  phase: i * 1.3,
  size: 3 + (i % 3),
  color: FIRE_COLOURS[i % FIRE_COLOURS.length],
  delay: 300 + i * 170,
  duration: 1300 + ((i * 211) % 700),
}));

/** Embers off the flame, looping for as long as the moment stays. */
const Ember = memo(function Ember({ x, rise, sway, phase, size, color, delay, duration }: EmberSpec) {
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
  color: FIRE_COLOURS[i % FIRE_COLOURS.length],
}));

const Spark = memo(function Spark({
  angle,
  distance,
  size,
  color,
  burst,
}: (typeof BURST)[number] & { burst: SharedValue<number> }) {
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
function Shockwave({ t, size }: { t: SharedValue<number>; size: number }) {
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
          borderColor: '#FFC857',
        },
        style,
      ]}
    />
  );
}

// ─── The week ──────────────────────────────────────────────────────────────

const DAY_LETTERS = ['S', 'M', 'T', 'W', 'T', 'F', 'S'];
const DAY = 36;

/**
 * This week, Sunday first. A streak of N ending today covers today and the
 * N − 1 days before it, so the ticked days follow from the number alone.
 */
function Week({ days, ignite, still }: { days: number; ignite: SharedValue<number>; still: boolean }) {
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
            <Text style={[styles.weekLetter, isToday && styles.weekLetterToday]}>{letter}</Text>
            <View style={[styles.dayCircle, done && styles.dayDone]}>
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
                <Animated.View style={[styles.dayToday, todayStyle]}>
                  <Image
                    source={FIRE}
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
  onDone,
  returnFocusTo,
}: {
  /** The streak after this reading, once the server has it; null until then. */
  streak: number | null;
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
  onDone,
  still,
  stillNow,
  controls,
}: {
  streak: number | null;
  onDone: () => void;
  still: boolean;
  stillNow: boolean;
  controls: React.MutableRefObject<{ back: () => void } | null>;
}) {
  const sounds = useStreakSounds();
  const days = streak != null && streak > 0 ? streak : null;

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
      AccessibilityInfo.announceForAccessibility(`Done for today. ${days}-day streak.`);
      if (!still) {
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
      } else {
        ignite.value = withTiming(1, { duration: 240, ...TIMING });
      }
    } else if (phase === 'fallback') {
      AccessibilityInfo.announceForAccessibility('Done for today.');
    } else {
      return;
    }
    after.value = withDelay(still ? 0 : 260, withTiming(1, { duration: 380, ...TIMING }), NEVER);
    // Runs on each change of phase; the shared values are stable.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [phase]);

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
                  <Stop offset="0" stopColor="#FFB347" stopOpacity={0.62} />
                  <Stop offset="0.4" stopColor="#FF8A1F" stopOpacity={0.26} />
                  <Stop offset="1" stopColor="#FF6A00" stopOpacity={0} />
                </RadialGradient>
              </Defs>
              <Circle cx={GLOW / 2} cy={GLOW / 2} r={GLOW / 2} fill="url(#streak-glow)" />
            </Svg>
          </Animated.View>
          <Animated.View style={[styles.bed, bedStyle]}>
            <Svg width={200} height={40}>
              <Defs>
                <RadialGradient id="streak-bed" cx="50%" cy="50%" r="50%">
                  <Stop offset="0" stopColor="#FF7A1A" stopOpacity={0.75} />
                  <Stop offset="0.55" stopColor="#E0480F" stopOpacity={0.25} />
                  <Stop offset="1" stopColor="#E0480F" stopOpacity={0} />
                </RadialGradient>
              </Defs>
              <Ellipse cx={100} cy={20} rx={100} ry={20} fill="url(#streak-bed)" />
            </Svg>
          </Animated.View>

          {!still && <Shockwave t={wave1} size={170} />}
          {!still && <Shockwave t={wave2} size={170} />}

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

          {!still && EMBERS.map((e, i) => <Ember key={i} {...e} />)}
          {!still && BURST.map((b, i) => <Spark key={i} {...b} burst={burst} />)}
        </Animated.View>

        {/* The count. Its space is kept from the start so nothing jumps. */}
        <View style={styles.numberSlot}>
          {days != null ? (
            <Animated.Text style={[styles.number, numberStyle]} accessibilityLabel={`${days}-day streak`}>
              {shown}
            </Animated.Text>
          ) : null}
        </View>

        <Animated.View style={[styles.after, afterStyle]} pointerEvents={done ? 'auto' : 'none'}>
          {days != null ? (
            <>
              <Text style={styles.label}>day streak</Text>
              <Week days={days} ignite={ignite} still={still} />
              <Text style={styles.message}>{message(days)}</Text>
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
  weekLetterToday: { color: '#FFC857' },
  dayCircle: {
    width: DAY,
    height: DAY,
    borderRadius: DAY / 2,
    borderWidth: 2,
    borderColor: 'rgba(255,255,255,0.16)',
    alignItems: 'center',
    justifyContent: 'center',
  },
  dayDone: { backgroundColor: '#FFC857', borderColor: '#FFC857' },
  dayToday: {
    position: 'absolute',
    left: -2,
    top: -2,
    width: DAY,
    height: DAY,
    borderRadius: DAY / 2,
    backgroundColor: 'rgba(255,138,31,0.28)',
    borderWidth: 2,
    borderColor: '#FF8C42',
    alignItems: 'center',
    justifyContent: 'center',
  },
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
