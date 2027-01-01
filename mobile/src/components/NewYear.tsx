import { memo, useCallback, useEffect, useState } from 'react';
import { Pressable, StyleSheet, Text, useWindowDimensions, View } from 'react-native';
import { useFocusEffect } from 'expo-router';
import { Image } from 'expo-image';
import {
  cancelAnimation,
  Easing,
  ReduceMotion,
  useSharedValue,
  withRepeat,
  withTiming,
} from 'react-native-reanimated';
import Svg, { Circle, G, Path, Rect } from 'react-native-svg';

import { CAP, GLYPHS, type Glyph } from '../splash/newYearArt';
import {
  Confetto,
  Firework,
  HAPPY_COLOURS,
  NIGHT,
  setLine,
  type FireworkSpec,
} from '../splash/newYearPieces';
import { POP } from '../theme/tokens';
import { useReduceMotionPreference } from './Flame';
import { Icon } from './Icon';

/**
 * Today dressed for the New Year: the banner over the reading (the way in to
 * writing goals), the bunting, the party hat and the confetti. Shown in the first week of January only
 * (`splash/season.ts`). The pieces are the launch animation's own, so the
 * screen looks like where that animation landed.
 */

const CREAM = '#F9F6F1';
const LOGO = require('../../assets/faith-tribe-logo.png');

// ─── Banner ────────────────────────────────────────────────────────────────

const LINE = 306;
const HAPPY = setLine('HAPPY', HAPPY_COLOURS, LINE);
const NEW_YEAR = setLine('NEW YEAR', [CREAM], LINE);
const HAPPY_H = CAP * HAPPY.k;
const LINE_GAP = 11;
const WORDS_H = HAPPY_H + LINE_GAP + CAP * NEW_YEAR.k;

/** Each of the 2027 block's four digits sits in a cell this big. */
const CELL = 46;
const CELL_GAP = 4;
const BLOCK = CELL * 2 + CELL_GAP;
const DIGIT_K = CELL / CAP;

/** One round of the sky. The last firework is out before it starts again. */
const ROUND = 4.6;
const FIREWORKS: readonly FireworkSpec[] = [
  [0.5, -0.42, -0.3, 110, POP.amber, '#FFFFFF'],
  [1.5, 0.12, -0.38, 90, POP.pink, POP.amber],
  [2.3, 0.44, 0.34, 110, POP.sky, '#FFFFFF'],
  [3.2, -0.2, 0.42, 100, POP.lime, POP.amber],
];

const STARS: readonly (readonly [number, number, number])[] = [
  [6, 14, 1.2], [22, 88, 1], [38, 7, 1], [52, 92, 1.3], [61, 10, 1.1],
  [74, 90, 1], [88, 8, 1.3], [96, 52, 1], [3, 60, 1],
];

export function NewYearBanner({ name, onOpenGoals }: { name: string | null; onOpenGoals: () => void }) {
  const calm = useReduceMotionPreference();
  const [size, setSize] = useState({ width: 0, height: 0 });
  const time = useSharedValue(0);

  // Only while Today is the screen in front: a loop nobody sees costs battery.
  useFocusEffect(
    useCallback(() => {
      if (calm) return;
      time.value = 0;
      time.value = withRepeat(
        withTiming(ROUND, {
          duration: ROUND * 1000,
          easing: Easing.linear,
          reduceMotion: ReduceMotion.Never,
        }),
        -1,
        false,
        undefined,
        ReduceMotion.Never,
      );
      return () => cancelAnimation(time);
    }, [calm, time]),
  );

  return (
    <Pressable
      onPress={onOpenGoals}
      accessible
      accessibilityRole="button"
      accessibilityLabel={`Happy New Year 2027. ${welcome(name)} ${INVITE}`}
      onLayout={(e) => setSize(e.nativeEvent.layout)}
      className="w-full gap-3 overflow-hidden rounded-3xl p-5"
      style={{ backgroundColor: NIGHT }}
    >
      {size.width > 0 && (
        <View pointerEvents="none" style={StyleSheet.absoluteFill}>
          <Svg width={size.width} height={size.height}>
            {STARS.map(([x, y, r], i) => (
              <Circle
                key={i}
                cx={(x / 100) * size.width}
                cy={(y / 100) * size.height}
                r={r}
                fill="#FFFFFF"
                opacity={0.7}
              />
            ))}
          </Svg>
          {!calm &&
            FIREWORKS.map((spec, i) => (
              <Firework
                key={i}
                time={time}
                spec={spec}
                left={size.width * (0.5 + spec[1])}
                top={size.height * (0.5 + spec[2])}
              />
            ))}
        </View>
      )}

      <View className="w-full flex-row items-center gap-4">
        <View style={{ flex: 1, aspectRatio: LINE / WORDS_H }}>
          <Svg width="100%" height="100%" viewBox={`${-LINE / 2} 0 ${LINE} ${WORDS_H}`}>
            {HAPPY.letters.map((letter, i) => (
              <G key={i} transform={`translate(${letter.left} 0) scale(${letter.k})`}>
                <Path d={letter.glyph.d} fill={letter.colour} />
              </G>
            ))}
            {NEW_YEAR.letters.map((letter, i) => (
              <G
                key={i}
                transform={`translate(${letter.left} ${HAPPY_H + LINE_GAP}) scale(${letter.k})`}
              >
                <Path d={letter.glyph.d} fill={letter.colour} />
              </G>
            ))}
          </Svg>
        </View>

        <View style={{ width: BLOCK, height: BLOCK }}>
          <Svg width={BLOCK} height={BLOCK} viewBox={`-2 -2 ${BLOCK + 4} ${BLOCK + 4}`}>
            <Digit glyph={GLYPHS['2']} col={0} row={0} turn={-6} colour={POP.amber} />
            <Digit glyph={GLYPHS['2']} col={0} row={1} turn={5} colour={POP.pink} />
            <Digit glyph={GLYPHS['7']} col={1} row={1} turn={0} colour={POP.lime} />
          </Svg>
          {/* The badge is the 0, as it is when the app opens. */}
          <Image
            source={LOGO}
            contentFit="cover"
            transition={0}
            accessible={false}
            style={styles.zero}
          />
        </View>
      </View>

      <Text className="font-ui-sb text-[14px] leading-5" style={{ color: CREAM }}>
        {welcome(name)}
      </Text>
      <View
        className="h-11 flex-row items-center gap-2 self-start rounded-full pl-5 pr-2"
        style={{ backgroundColor: CREAM }}
      >
        <Text className="font-ui-sb text-[14px] leading-5 text-pop-on">{INVITE}</Text>
        <View className="h-7 w-7 items-center justify-center rounded-full bg-pop-on">
          <Icon name="chevronRight" size={16} color={CREAM} />
        </View>
      </View>
    </Pressable>
  );
}

const INVITE = 'Write my goals for 2027';

function welcome(name: string | null): string {
  return `Welcome to 2027${name ? `, ${name}` : ''}. One day at a time.`;
}

function Digit({
  glyph,
  col,
  row,
  turn,
  colour,
}: {
  glyph: Glyph;
  col: 0 | 1;
  row: 0 | 1;
  turn: number;
  colour: string;
}) {
  const x = col * (CELL + CELL_GAP) + CELL / 2;
  const y = row * (CELL + CELL_GAP) + CELL / 2;
  return (
    <G
      transform={`translate(${x} ${y}) rotate(${turn}) scale(${DIGIT_K}) translate(${-glyph.w / 2} ${-glyph.h / 2})`}
    >
      <Path d={glyph.d} fill={colour} />
    </G>
  );
}

// ─── Decorations ───────────────────────────────────────────────────────────

const FLAG_COLOURS = [POP.pink, POP.amber, POP.green, POP.violet, POP.sky];
const BUNTING_H = 34;

/** A string of flags across the screen, hung in two swags. */
export const Bunting = memo(function Bunting() {
  const { width: screen } = useWindowDimensions();
  // The web app keeps to a phone's column on a wide window.
  const width = Math.min(screen, 520);
  const swag = width / 2;
  const SAG = 11;
  const PER_SWAG = Math.max(5, Math.round(swag / 32));
  const sagAt = (x: number) => {
    const p = (x % swag) / swag;
    return 2 + SAG * 4 * p * (1 - p);
  };
  return (
    <View pointerEvents="none" accessible={false} style={{ height: BUNTING_H }}>
      <Svg width={width} height={BUNTING_H}>
        <Path
          d={`M0 2Q${swag / 2} ${2 + SAG * 2} ${swag} 2Q${swag * 1.5} ${2 + SAG * 2} ${width} 2`}
          fill="none"
          stroke={POP.amber}
          strokeWidth={1.5}
        />
        {Array.from({ length: PER_SWAG * 2 }, (_, i) => {
          const x = ((i + 0.5) * swag) / PER_SWAG;
          const half = 8.5;
          return (
            <Path
              key={i}
              d={`M${x - half} ${sagAt(x - half)}L${x + half} ${sagAt(x + half)}L${x} ${sagAt(x) + 18}Z`}
              fill={FLAG_COLOURS[i % FLAG_COLOURS.length]}
              stroke={FLAG_COLOURS[i % FLAG_COLOURS.length]}
              strokeWidth={1.5}
              strokeLinejoin="round"
            />
          );
        })}
      </Svg>
    </View>
  );
});

/** For the corner of a 48pt avatar. Place it in the avatar's own box. */
export const PartyHat = memo(function PartyHat() {
  return (
    <View pointerEvents="none" accessible={false} style={styles.hat}>
      <Svg width={30} height={34} viewBox="0 0 30 34">
        <Path d="M15 6L26 31Q15 35 4 31Z" fill={POP.pink} stroke={POP.pink} strokeLinejoin="round" />
        <Path d="M11.9 13L19.5 16.2L21.8 21.4L9 19.6Z" fill={POP.amber} />
        <Path d="M6.6 25L24.2 27L26 31Q15 35 4 31Z" fill={POP.sky} />
        <Circle cx={15} cy={5} r={4} fill={POP.lime} />
      </Svg>
    </View>
  );
});

/** A few pieces of confetti that have already landed, beside a heading. */
export const ConfettiSpecks = memo(function ConfettiSpecks() {
  return (
    <View pointerEvents="none" accessible={false}>
      <Svg width={120} height={28} viewBox="0 0 120 28">
        {SPECKS.map(([x, y, turn, colour], i) =>
          i % 3 === 2 ? (
            <Circle key={i} cx={x} cy={y} r={3.2} fill={colour} />
          ) : (
            <G key={i} transform={`translate(${x} ${y}) rotate(${turn})`}>
              <Rect x={-2.5} y={-5} width={5} height={10} rx={1.5} fill={colour} />
            </G>
          ),
        )}
      </Svg>
    </View>
  );
});
const SPECKS: readonly (readonly [number, number, number, string])[] = [
  [8, 16, 30, POP.pink], [24, 7, -40, POP.amber], [37, 20, 0, POP.sky],
  [52, 9, 65, POP.lime], [67, 20, -20, POP.violet], [80, 8, 0, POP.pink],
  [93, 19, 45, POP.amber], [108, 9, -55, POP.sky],
];

// ─── Confetti ──────────────────────────────────────────────────────────────

const PIECES = Array.from({ length: 28 }, (_, i) => ({
  // Spread evenly but out of order, so it never falls as a diagonal line.
  x: ((i * 11) % 28) / 28 + 0.01,
  at: ((i * 5) % 13) * 0.06,
  drift: (i % 2 ? -1 : 1) * (12 + ((i * 7) % 16)),
  turn: (i % 2 ? -1 : 1) * (300 + ((i * 53) % 200)),
  colour: [...HAPPY_COLOURS, POP.green][i % 6],
  round: i % 4 === 3,
}));
const RAIN = 2.7;

/** One shower over the whole screen. Give each shower a new `key`. */
export function ConfettiShower({ onDone }: { onDone: () => void }) {
  const { width, height } = useWindowDimensions();
  const time = useSharedValue(0);
  useEffect(() => {
    time.value = withTiming(RAIN, {
      duration: RAIN * 1000,
      easing: Easing.linear,
      reduceMotion: ReduceMotion.Never,
    });
    const timer = setTimeout(onDone, RAIN * 1000);
    return () => clearTimeout(timer);
  }, [time, onDone]);
  return (
    <View pointerEvents="none" style={[StyleSheet.absoluteFill, { overflow: 'hidden' }]}>
      {PIECES.map((piece, i) => (
        <Confetto
          key={i}
          time={time}
          at={piece.at}
          colour={piece.colour}
          drift={piece.drift}
          turn={piece.turn}
          round={piece.round}
          left={piece.x * Math.min(width, 520)}
          fall={height}
          gone={RAIN - 0.15}
        />
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  zero: {
    position: 'absolute',
    right: 0,
    top: 0,
    width: CELL,
    height: CELL,
    borderRadius: CELL / 2,
    backgroundColor: CREAM,
  },
  hat: {
    position: 'absolute',
    left: -7,
    top: -15,
    transform: [{ rotate: '-20deg' }],
  },
});
