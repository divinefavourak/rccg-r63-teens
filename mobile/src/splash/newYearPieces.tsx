import { memo } from 'react';
import { View } from 'react-native';
import type { SharedValue } from 'react-native-reanimated';
import Svg, { Circle, Line, Path } from 'react-native-svg';

import { POP } from '../theme/tokens';
import { GLYPHS, type Glyph } from './newYearArt';
import { EXPO, IN, IN_OUT, Moving, OUT, type Tracks } from './SplashAnimation';

/**
 * What the New Year launch animation and the New Year banner on Today are both
 * made of: the lettering, the fireworks and the confetti.
 */

export const NIGHT = '#17153F';
export const HAPPY_COLOURS = [POP.amber, POP.pink, POP.sky, POP.lime, POP.violet] as const;

export interface Placed {
  glyph: Glyph;
  left: number;
  k: number;
  colour: string;
}

/** Sets a line of letters to exactly `width`, centred on 0, as on a poster. */
export function setLine(
  text: string,
  colours: readonly string[],
  width: number,
): { letters: Placed[]; k: number } {
  const SPACE = 250;
  const chars = [...text];
  const glyphs = chars.map((c) => (c === ' ' ? null : GLYPHS[c as keyof typeof GLYPHS] as Glyph));
  const total = glyphs.reduce((sum, g) => sum + (g ? g.advance : SPACE), 0);
  const k = width / total;
  const letters: Placed[] = [];
  let x = 0;
  for (const glyph of glyphs) {
    if (glyph) {
      letters.push({
        glyph,
        left: -width / 2 + (x + glyph.lead) * k,
        k,
        colour: colours[letters.length % colours.length],
      });
    }
    x += glyph ? glyph.advance : SPACE;
  }
  return { letters, k };
}

/**
 * When, where (as a share of the area from its middle), how wide and what
 * colour. It is over 1.3 seconds after `at`.
 */
export type FireworkSpec = readonly [
  at: number,
  x: number,
  y: number,
  size: number,
  colour: string,
  core: string,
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
export const Firework = memo(function Firework({
  time,
  spec: [at, , , size, colour, core],
  left,
  top,
}: {
  time: SharedValue<number>;
  spec: FireworkSpec;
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

/** Room round a glyph, in its own units, so no curve is clipped at its edge. */
const PAD = 20;

/** One glyph. The view is the size of its ink; the drawing is a little larger. */
export function Ink({ glyph, k, colour }: { glyph: Glyph; k: number; colour: string }) {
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

export const Confetto = memo(function Confetto({
  time,
  at,
  colour,
  drift,
  turn,
  round,
  left,
  fall,
  gone,
}: {
  time: SharedValue<number>;
  at: number;
  colour: string;
  drift: number;
  turn: number;
  round: boolean;
  left: number;
  fall: number;
  /** When to fade whatever is still in the air. */
  gone: number;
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
      [gone, 1],
      [gone + 0.15, 0],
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
