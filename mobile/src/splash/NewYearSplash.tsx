import { memo, useCallback } from 'react';
import { Pressable, StyleSheet, useWindowDimensions, View } from 'react-native';
import Animated, {
  interpolateColor,
  useAnimatedReaction,
  useAnimatedStyle,
  useSharedValue,
  type SharedValue,
} from 'react-native-reanimated';
import Svg, { Circle, Line, Path } from 'react-native-svg';
import { StatusBar } from 'expo-status-bar';

import { useTokens } from '../theme/ThemeProvider';
import { POP } from '../theme/tokens';
import { TAGLINE } from './artwork';
import { CAP, GLYPHS, type Glyph } from './newYearArt';
import { useNewYearSound } from './newYearSound';
import {
  BACK,
  Badge,
  BADGE,
  DISC,
  END,
  EXIT,
  EXPO,
  IN,
  IN_OUT,
  LAYER_FADE,
  Moving,
  OPEN,
  OUT,
  pop,
  sample,
  SETTLE,
  useSplashRun,
  type SplashAnimationProps,
  type Track,
  type Tracks,
} from './SplashAnimation';

/**
 * The launch animation for the New Year (`season.ts` says when).
 *
 * It starts from the same still as the usual one, a cream disc on green. Night
 * falls behind the disc while the tree grows on it; the badge then becomes the
 * 0 of 2026, the 6 drops away for a 7, and the sky goes off. The disc opens
 * into the first screen exactly as it always does.
 *
 * Two clocks: `time` is this animation's own, and it drives the shared `clock`,
 * which the badge and the first screen's entrance already follow.
 */

// ── Timing ──────────────────────────────────────────────────────────────────

/** The badge grows a little quicker than usual: there is more to come. */
const PACE = 1.25;
/** The badge sets off for its place as the 0. */
const MOVE = 1.95;
/** The 7 lands. Everything after is the celebration. */
const LAND = 3.3;
const REST = 5.7;
const FINISH = REST + (END - EXIT);

// ── Geometry, in design pixels from the middle of a 360-wide screen ─────────

const NIGHT = '#17153F';
const DIGIT = 150;
const LEFT = -76;
const RIGHT = 80;
const ROW_1 = -40;
const ROW_2 = 122;
const WIDTH = 306;

const HAPPY_TOP = -246;
const NEW_YEAR_TOP = -175;
const TAGLINE_TOP = 226;

const DIGIT_K = DIGIT / CAP;

interface Placed {
  glyph: Glyph;
  left: number;
  k: number;
  colour: string;
}

/** Sets a line of letters to exactly `WIDTH`, as on a poster. */
function setLine(text: string, colours: readonly string[]): { letters: Placed[]; k: number } {
  const SPACE = 250;
  const chars = [...text];
  const glyphs = chars.map((c) => (c === ' ' ? null : GLYPHS[c as keyof typeof GLYPHS] as Glyph));
  const total = glyphs.reduce((sum, g) => sum + (g ? g.advance : SPACE), 0);
  const k = WIDTH / total;
  const letters: Placed[] = [];
  let x = 0;
  for (const glyph of glyphs) {
    if (glyph) {
      letters.push({
        glyph,
        left: -WIDTH / 2 + (x + glyph.lead) * k,
        k,
        colour: colours[letters.length % colours.length],
      });
    }
    x += glyph ? glyph.advance : SPACE;
  }
  return { letters, k };
}

const HAPPY = setLine('HAPPY', [POP.amber, POP.pink, POP.sky, POP.lime, POP.violet]);
const NEW_YEAR = setLine('NEW YEAR', [DISC]);

// ── Tracks ──────────────────────────────────────────────────────────────────

const BADGE_MOVE: Tracks = {
  x: [
    [MOVE, 0],
    [MOVE + 0.5, RIGHT, SETTLE],
  ],
  y: [
    [MOVE, 0],
    [MOVE + 0.5, ROW_1, SETTLE],
  ],
  scale: [
    [MOVE, 1],
    [MOVE + 0.55, DIGIT / BADGE, SETTLE],
    // A nudge as the 7 lands beneath it.
    [LAND, DIGIT / BADGE],
    [LAND + 0.1, (DIGIT / BADGE) * 1.08, OUT],
    [LAND + 0.4, DIGIT / BADGE, BACK],
  ],
  rotate: [
    [MOVE, 0],
    [MOVE + 0.25, 10, IN_OUT],
    [MOVE + 0.6, 0, BACK],
  ],
};

/** A digit springs out from behind the badge as it leaves. */
const digit = (at: number, turn: number): Tracks => ({
  ...pop(at, 0.45, 0.2),
  rotate: [
    [at, turn * 4],
    [at + 0.45, turn, EXPO],
    [LAND, turn],
    [LAND + 0.1, -turn, OUT],
    [LAND + 0.45, turn, BACK],
  ],
});
const TWO_TOP = digit(MOVE + 0.15, -6);
const TWO_BOTTOM = digit(MOVE + 0.25, 5);
const CELL = pop(MOVE + 0.35, 0.45, 0.2);

/** How far a digit travels to be out of its window. */
const DROP = DIGIT * 1.25;
const SIX: Tracks = {
  y: [
    [LAND - 0.42, 0],
    // Lifts, as if taking a breath, before it goes.
    [LAND - 0.26, -12, IN_OUT],
    [LAND - 0.02, DROP, IN],
  ],
};
const SEVEN: Tracks = {
  y: [
    [LAND - 0.24, -DROP],
    [LAND, 0, IN],
    [LAND + 0.1, 9, OUT],
    [LAND + 0.35, 0, BACK],
  ],
  scaleY: [
    [LAND, 1],
    [LAND + 0.08, 0.86, OUT],
    [LAND + 0.38, 1, BACK],
  ],
};

const letterTracks = (at: number, i: number): Tracks => ({
  ...pop(at, 0.42, 0.3),
  y: [
    [at, 46],
    [at + 0.45, 0, BACK],
  ],
  rotate: [
    [at, i % 2 ? 22 : -22],
    [at + 0.45, 0, BACK],
  ],
});
const HAPPY_TRACKS = HAPPY.letters.map((_, i) => letterTracks(LAND + 0.08 + 0.06 * i, i));
const NEW_YEAR_TRACKS = NEW_YEAR.letters.map((_, i) => letterTracks(LAND + 0.38 + 0.045 * i, i));

const WORD_TRACKS: readonly Tracks[] = TAGLINE.map((_, i) => {
  const at = LAND + 0.95 + 0.14 * i;
  return {
    opacity: [
      [at, 0],
      [at + 0.28, 1, OUT],
    ],
    y: [
      [at, 12],
      [at + 0.32, 0, EXPO],
    ],
  };
});

/** All the lettering goes at once, ahead of the opening disc. */
const LEAVE: Tracks = {
  opacity: [
    [REST, 1],
    [REST + 0.18, 0, IN],
  ],
  scale: [
    [REST, 1],
    [REST + 0.2, 1.08, IN],
  ],
};

const RING: Tracks = {
  scale: [
    [LAND, 0.2],
    [LAND + 0.8, 3.4, EXPO],
  ],
  opacity: [
    [LAND - 0.01, 0],
    [LAND, 0.7],
    [LAND + 0.6, 0, OUT],
  ],
};

const TWINKLE: readonly Tracks[] = [
  {
    opacity: [
      [0.5, 0],
      [1, 0.9, OUT],
      [2, 0.3, IN_OUT],
      [3, 1, IN_OUT],
      [4.2, 0.35, IN_OUT],
      [REST, 0.9, IN_OUT],
    ],
  },
  {
    opacity: [
      [0.6, 0],
      [1.4, 0.4, OUT],
      [2.4, 1, IN_OUT],
      [3.5, 0.3, IN_OUT],
      [4.8, 1, IN_OUT],
    ],
  },
];

// ── The sky ─────────────────────────────────────────────────────────────────

/**
 * Fireworks: when, where (as a share of the screen from its middle), how wide
 * and what colour. They stay round the edges, where they frame the lettering.
 */
const FIREWORKS: readonly (readonly [at: number, x: number, y: number, size: number, colour: string, core: string])[] = [
  [LAND + 0.05, -0.3, -0.36, 210, POP.amber, '#FFFFFF'],
  [LAND + 0.25, 0.34, -0.3, 180, POP.pink, POP.amber],
  [LAND + 0.55, -0.36, 0.33, 190, POP.sky, '#FFFFFF'],
  [LAND + 0.8, 0.3, 0.37, 220, POP.lime, POP.amber],
  [LAND + 0.95, 0.05, -0.43, 200, POP.violet, POP.pink],
  [LAND + 1.1, -0.34, -0.1, 170, POP.pink, '#FFFFFF'],
];

const RAYS = Array.from({ length: 14 }, (_, i) => {
  const a = (i / 14) * 2 * Math.PI;
  // Every other ray is shorter, so the burst reads as a flower, not a wheel.
  const far = i % 2 ? 34 : 46;
  return { x: Math.cos(a), y: Math.sin(a), far };
});

/**
 * One firework in three views, not fourteen: the rays and the sparks are each
 * a single drawing that scales up. A view per ray would be over eighty of them
 * on the phones least able to move them.
 */
const Firework = memo(function Firework({
  time,
  spec: [at, , , size, colour, core],
  left,
  top,
}: {
  time: SharedValue<number>;
  spec: (typeof FIREWORKS)[number];
  left: number;
  top: number;
}) {
  const rocket: Tracks = {
    y: [
      [at - 0.4, size * 1.1],
      [at, 0, OUT],
    ],
    opacity: [
      [at - 0.4, 0],
      [at - 0.3, 0.9],
      [at - 0.06, 0.9],
      [at, 0],
    ],
  };
  const rays: Tracks = {
    scale: [
      [at, 0.05],
      [at + 0.7, 1, EXPO],
    ],
    opacity: [
      [at - 0.01, 0],
      [at, 1],
      [at + 0.35, 1],
      [at + 0.85, 0, IN_OUT],
    ],
  };
  const sparks: Tracks = {
    scale: [
      [at, 0.05],
      [at + 0.9, 1, EXPO],
    ],
    rotate: [
      [at, -14],
      [at + 1.1, 10, OUT],
    ],
    // What is left of it drifts down as it goes out.
    y: [
      [at + 0.3, 0],
      [at + 1.3, 26, IN],
    ],
    opacity: [
      [at - 0.01, 0],
      [at, 1],
      [at + 0.7, 1],
      [at + 1.3, 0, IN_OUT],
    ],
  };
  const box = { position: 'absolute' as const, left: left - size / 2, top: top - size / 2, width: size, height: size };
  return (
    <>
      <Moving
        clock={time}
        tracks={rocket}
        style={{
          position: 'absolute',
          left: left - 1.5,
          top,
          width: 3,
          height: 34,
          borderRadius: 2,
          backgroundColor: colour,
        }}
      />
      <Moving clock={time} tracks={rays} style={box}>
        <Svg width={size} height={size} viewBox="-50 -50 100 100">
          {RAYS.map((ray, i) => (
            <Line
              key={i}
              x1={ray.x * ray.far * 0.42}
              y1={ray.y * ray.far * 0.42}
              x2={ray.x * ray.far * 0.84}
              y2={ray.y * ray.far * 0.84}
              stroke={i % 2 ? core : colour}
              strokeWidth={2}
              strokeLinecap="round"
            />
          ))}
        </Svg>
      </Moving>
      <Moving clock={time} tracks={sparks} style={box}>
        <Svg width={size} height={size} viewBox="-50 -50 100 100">
          {RAYS.map((ray, i) => (
            <Circle
              key={i}
              cx={ray.x * ray.far}
              cy={ray.y * ray.far}
              r={i % 2 ? 1.5 : 2.3}
              fill={i % 2 ? colour : core}
            />
          ))}
        </Svg>
      </Moving>
    </>
  );
});

/** Stars as shares of the screen, with a radius and which set they twinkle in. */
const STARS: readonly (readonly [number, number, number, 0 | 1])[] = [
  [0.08, 0.06, 1.4, 0], [0.22, 0.13, 1, 1], [0.37, 0.05, 1.7, 1], [0.55, 0.1, 1, 0],
  [0.7, 0.04, 1.3, 0], [0.9, 0.09, 1.8, 1], [0.05, 0.22, 1.1, 1], [0.95, 0.24, 1.2, 0],
  [0.04, 0.4, 1.6, 0], [0.97, 0.43, 1, 1], [0.03, 0.58, 1, 1], [0.96, 0.62, 1.7, 0],
  [0.07, 0.75, 1.3, 0], [0.93, 0.78, 1.1, 1], [0.16, 0.87, 1.7, 1], [0.33, 0.93, 1, 0],
  [0.5, 0.88, 1.4, 1], [0.66, 0.95, 1.6, 0], [0.82, 0.89, 1, 1], [0.1, 0.96, 1.1, 0],
];

/** Confetti: share of the width, delay, colour, sideways drift, turns, and round or not. */
const CONFETTI: readonly (readonly [number, number, string, number, number, boolean])[] = [
  [0.06, 0.1, POP.amber, 18, 420, false], [0.15, 0.5, POP.pink, -14, -380, false],
  [0.24, 0.25, POP.lime, 22, 300, true], [0.33, 0.7, POP.sky, -20, 460, false],
  [0.43, 0.15, POP.violet, 12, -420, false], [0.52, 0.6, POP.amber, -16, 340, true],
  [0.61, 0.05, POP.pink, 20, 400, false], [0.7, 0.45, POP.lime, -22, -360, false],
  [0.78, 0.2, POP.sky, 14, 440, true], [0.87, 0.65, POP.amber, -12, -400, false],
  [0.94, 0.3, POP.violet, -24, 380, false], [0.02, 0.8, POP.sky, 26, -340, false],
];

// ── Pieces ──────────────────────────────────────────────────────────────────

/** Room round a glyph, in its own units, so no curve is clipped at its edge. */
const PAD = 20;

/** One glyph. The view is the size of its ink; the drawing is a little larger. */
function Ink({ glyph, k, colour }: { glyph: Glyph; k: number; colour: string }) {
  return (
    <View style={{ width: glyph.w * k, height: glyph.h * k }}>
      <Svg
        width={(glyph.w + 2 * PAD) * k}
        height={(glyph.h + 2 * PAD) * k}
        viewBox={`${-PAD} ${-PAD} ${glyph.w + 2 * PAD} ${glyph.h + 2 * PAD}`}
        style={{ position: 'absolute', left: -PAD * k, top: -PAD * k }}
      >
        <Path d={glyph.d} fill={colour} />
      </Svg>
    </View>
  );
}

const centred = (glyph: Glyph, x: number, y: number) => ({
  position: 'absolute' as const,
  left: x - (glyph.w * DIGIT_K) / 2,
  top: y - (glyph.h * DIGIT_K) / 2,
});

function TextLine({
  time,
  letters,
  top,
  tracks,
}: {
  time: SharedValue<number>;
  letters: readonly Placed[];
  top: number;
  tracks: readonly Tracks[];
}) {
  return letters.map(({ glyph, left, k, colour }, i) => (
    <Moving key={i} clock={time} tracks={tracks[i]} style={{ position: 'absolute', left, top }}>
      <Ink glyph={glyph} k={k} colour={colour} />
    </Moving>
  ));
}

// ── The splash ──────────────────────────────────────────────────────────────

export function NewYearSplash({ clock, ready, onDone }: SplashAnimationProps) {
  const tokens = useTokens();
  const { width, height } = useWindowDimensions();
  // Drawn for 360 by 600 and scaled as one piece, so it fits a short phone too.
  const fit = Math.min(1.35, width / 360, height / 600);

  const time = useSharedValue(0);
  const { calm, fade, hurry, onLayout } = useSplashRun({
    clock: time,
    rest: REST,
    end: FINISH,
    ready,
    onDone,
  });

  // Not with reduced motion: there is no animation then for it to go with.
  const skipTo = useNewYearSound(calm === false, time);
  const onPress = useCallback(() => {
    // The 7 still lands with its chord, just sooner.
    skipTo(LAND);
    hurry();
  }, [skipTo, hurry]);

  useAnimatedReaction(
    () => time.value,
    (t) => {
      clock.value = t < REST ? Math.min(t * PACE, EXIT) : EXIT + (t - REST);
    },
  );

  const swell: Track = [
    [0.1, 0.3 / fit],
    [0.5, 1, BACK],
  ];
  // The disc opens from where the 0 sits, so it has further to go to reach the
  // opposite corner; its parent has already shrunk it to a digit's size.
  const reach = Math.hypot(width / 2 + RIGHT * fit, height / 2 + Math.abs(ROW_1) * fit);
  const open: Track = [
    [REST + 0.05, 1],
    [REST + 0.5, (reach / (DIGIT / 2) / fit) * 1.1, OPEN],
  ];
  const night: Tracks = {
    scale: [
      [0.3, 0.02],
      [0.95, 1, IN_OUT],
    ],
  };
  const diagonal = Math.hypot(width, height) * 1.05;

  const surface = tokens.surfBase;
  const discStyle = useAnimatedStyle(() => {
    const t = time.value;
    return {
      backgroundColor: interpolateColor(t, [REST + 0.1, REST + 0.45], [DISC, surface]),
      transform: [{ scale: sample(t < REST ? swell : open, t) }],
    };
  });
  const layerStyle = useAnimatedStyle(() => ({
    opacity: sample(LAYER_FADE, clock.value) * fade.value,
  }));

  const two = GLYPHS['2'];
  const six = GLYPHS['6'];
  const seven = GLYPHS['7'];

  return (
    <Animated.View style={[StyleSheet.absoluteFill, styles.layer, layerStyle]} onLayout={onLayout}>
      <StatusBar style="light" />
      <Pressable
        style={StyleSheet.absoluteFill}
        onPress={onPress}
        accessible
        accessibilityRole="button"
        accessibilityLabel="Happy New Year 2027 from Faith Tribe"
        accessibilityHint="Skips the opening animation"
      >
        <Moving
          clock={time}
          tracks={night}
          style={{
            position: 'absolute',
            left: (width - diagonal) / 2,
            top: (height - diagonal) / 2,
            width: diagonal,
            height: diagonal,
            borderRadius: diagonal / 2,
            backgroundColor: NIGHT,
          }}
        />

        {TWINKLE.map((tracks, set) => (
          <Moving key={set} clock={time} tracks={tracks} style={StyleSheet.absoluteFill}>
            <Svg width={width} height={height}>
              {STARS.filter((star) => star[3] === set).map(([x, y, r], i) => (
                <Circle key={i} cx={x * width} cy={y * height} r={r} fill="#FFFFFF" />
              ))}
            </Svg>
          </Moving>
        ))}

        {FIREWORKS.map((spec, i) => (
          <Firework
            key={i}
            time={time}
            spec={spec}
            left={width * (0.5 + spec[1])}
            top={height * (0.5 + spec[2])}
          />
        ))}

        {/* A point in the middle of the screen; everything hangs off it. */}
        <View style={{ position: 'absolute', left: width / 2, top: height / 2, width: 0, height: 0, transform: [{ scale: fit }] }}>
          <Moving
            clock={time}
            tracks={RING}
            style={[styles.ring, { left: RIGHT - 60, top: ROW_2 - 60 }]}
          />

          <Moving clock={time} tracks={LEAVE} style={styles.point}>
            <TextLine time={time} letters={HAPPY.letters} top={HAPPY_TOP} tracks={HAPPY_TRACKS} />
            <TextLine time={time} letters={NEW_YEAR.letters} top={NEW_YEAR_TOP} tracks={NEW_YEAR_TRACKS} />

            <Moving clock={time} tracks={TWO_TOP} style={centred(two, LEFT, ROW_1)}>
              <Ink glyph={two} k={DIGIT_K} colour={POP.amber} />
            </Moving>
            <Moving clock={time} tracks={TWO_BOTTOM} style={centred(two, LEFT, ROW_2)}>
              <Ink glyph={two} k={DIGIT_K} colour={POP.pink} />
            </Moving>

            {/* A window the 6 leaves through as the 7 arrives. */}
            <Moving clock={time} tracks={CELL} style={styles.cell}>
              <Moving clock={time} tracks={SIX} style={centred(six, CELL_W / 2, CELL_H / 2)}>
                <Ink glyph={six} k={DIGIT_K} colour={POP.sky} />
              </Moving>
              <Moving
                clock={time}
                tracks={SEVEN}
                style={[centred(seven, CELL_W / 2, CELL_H / 2), { transformOrigin: 'bottom' }]}
              >
                <Ink glyph={seven} k={DIGIT_K} colour={POP.lime} />
              </Moving>
            </Moving>

            <View style={styles.tagline}>
              {TAGLINE.map((word, i) => (
                <Moving key={i} clock={time} tracks={WORD_TRACKS[i]}>
                  <Svg width={word.w} height={word.h} viewBox={`0 0 ${word.w} ${word.h}`}>
                    <Path d={word.d} fill={DISC} />
                  </Svg>
                </Moving>
              ))}
            </View>
          </Moving>

          {/* Last, so the disc covers everything else as it opens. */}
          <Moving clock={time} tracks={BADGE_MOVE} style={styles.badge}>
            <Animated.View style={[styles.disc, discStyle]} />
            <Badge clock={clock} />
          </Moving>
        </View>

        {CONFETTI.map(([x, delay, colour, drift, turn, round], i) => (
          <Confetto key={i} time={time} at={LAND + delay * 0.75} colour={colour} drift={drift} turn={turn} round={round} left={x * width} fall={height} />
        ))}
      </Pressable>
    </Animated.View>
  );
}

const Confetto = memo(function Confetto({
  time,
  at,
  colour,
  drift,
  turn,
  round,
  left,
  fall,
}: {
  time: SharedValue<number>;
  at: number;
  colour: string;
  drift: number;
  turn: number;
  round: boolean;
  left: number;
  fall: number;
}) {
  const tracks: Tracks = {
    y: [
      [at, -20],
      [at + 1.8, fall + 20],
    ],
    x: [
      [at, 0],
      [at + 0.6, drift, IN_OUT],
      [at + 1.2, -drift, IN_OUT],
      [at + 1.8, drift, IN_OUT],
    ],
    rotate: [
      [at, 0],
      [at + 1.8, turn],
    ],
    opacity: [
      [REST, 1],
      [REST + 0.15, 0],
    ],
  };
  return (
    <Moving
      clock={time}
      tracks={tracks}
      style={{
        position: 'absolute',
        left,
        top: 0,
        width: round ? 9 : 7,
        height: round ? 9 : 13,
        borderRadius: round ? 5 : 2,
        backgroundColor: colour,
      }}
    />
  );
});

const CELL_W = 150;
const CELL_H = DIGIT * 1.14;
const TAGLINE_GAP = 6;
const TAGLINE_WIDTH =
  TAGLINE.reduce((sum, word) => sum + word.w, 0) + TAGLINE_GAP * (TAGLINE.length - 1);

const styles = StyleSheet.create({
  layer: {
    backgroundColor: POP.green,
    overflow: 'hidden',
  },
  point: {
    position: 'absolute',
    left: 0,
    top: 0,
    width: 0,
    height: 0,
  },
  ring: {
    position: 'absolute',
    width: 120,
    height: 120,
    borderRadius: 60,
    borderWidth: 3,
    borderColor: POP.lime,
  },
  cell: {
    position: 'absolute',
    left: RIGHT - CELL_W / 2,
    top: ROW_2 - CELL_H / 2,
    width: CELL_W,
    height: CELL_H,
    overflow: 'hidden',
  },
  badge: {
    position: 'absolute',
    left: -BADGE / 2,
    top: -BADGE / 2,
    width: BADGE,
    height: BADGE,
  },
  disc: {
    position: 'absolute',
    left: 0,
    top: 0,
    width: BADGE,
    height: BADGE,
    borderRadius: BADGE / 2,
  },
  tagline: {
    position: 'absolute',
    left: -TAGLINE_WIDTH / 2,
    top: TAGLINE_TOP,
    flexDirection: 'row',
    gap: TAGLINE_GAP,
  },
});
