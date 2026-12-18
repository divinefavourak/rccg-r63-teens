/**
 * The colour to write on a tribe's colour (`events/tribes.py` `ink`): white on
 * a strong colour, near-black on a light one, so any colour the desk picks
 * still reads. Used when the server did not send `ink` (before it did).
 */
const INK = '#1C1916';

function luminance(hex: string): number {
  const channel = (i: number) => {
    const v = parseInt(hex.slice(i, i + 2), 16) / 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * channel(1) + 0.7152 * channel(3) + 0.0722 * channel(5);
}

export function inkOn(colour: string, ink?: string | null): string {
  if (ink) return ink;
  if (!/^#[0-9a-fA-F]{6}$/.test(colour)) return '#FFFFFF';
  const l = luminance(colour);
  const onWhite = 1.05 / (l + 0.05);
  const onInk = (l + 0.05) / (luminance(INK) + 0.05);
  return onWhite >= onInk ? '#FFFFFF' : INK;
}
