/**
 * The streak fire's colours.
 *
 * The flame changes colour as a run grows: at 10 days, 20, 40, 50, 70, 100,
 * 150 and 200 (the user's list, 2026-12-19), then
 * 250, 300, 365 (a whole year), 500, 750 and 1000. Under 10 it is the ordinary
 * orange fire. A reset goes back to the orange fire with the usual fresh-start
 * words (12-gamification.md): the colour follows the current run, not the best.
 *
 * Every 10th day is a milestone moment. When that day also reaches a new
 * colour, the celebration unfurls wings round the flame and names the new
 * fire; on the other tens (30, 60, 80, 90, 110 …) a trophy rises instead.
 *
 * The files in `assets/fire-tiers/` are the original fire art recoloured with
 * the same hue-rotate / saturate / brightness maths as the website's CSS
 * filter (`frontend/src/components/site/fireTiers.ts`), so the two match. React
 * Native has no image filter on iOS, which is why the app ships them baked.
 * Glory (200) and Eternal (1000) cycle through every colour.
 *
 * Keep this table in step with the website's copy.
 */

export type FireTierId =
  | 'spark'
  | 'gold'
  | 'ruby'
  | 'rose'
  | 'violet'
  | 'sapphire'
  | 'emerald'
  | 'diamond'
  | 'glory'
  | 'ocean'
  | 'lime'
  | 'midnight'
  | 'silver'
  | 'pearl'
  | 'eternal';

export interface FireTier {
  id: FireTierId;
  /** The first streak day with this fire. */
  from: number;
  name: string;
  emoji: string;
  /** The number, rings and lit day in the celebration. */
  accent: string;
  /** The glow behind the flame: inner, middle and outer stops. */
  glow: [string, string, string];
  /** Embers and sparks. */
  sparks: string[];
  /** The animated celebration flame. */
  celebrate: number;
  /** The 3D fire on the streak card and the Today header. */
  icon: number;
}

export const FIRE_TIERS: FireTier[] = [
  {
    id: 'spark',
    from: 0,
    name: 'Spark',
    emoji: '🔥',
    accent: '#FFC857',
    glow: ['#FFB347', '#FF8A1F', '#FF6A00'],
    sparks: ['#FFD166', '#FFB347', '#FF8C42', '#FFE8A3', '#FF6B35'],
    celebrate: require('../../assets/fire-celebrate.webp'),
    icon: require('../../assets/3d/fire.webp'),
  },
  {
    id: 'gold',
    from: 10,
    name: 'Golden Fire',
    emoji: '✨',
    accent: '#FFE066',
    glow: ['#FFE066', '#FFC700', '#FFB000'],
    sparks: ['#FFF3A3', '#FFE066', '#FFD000', '#FFFBE0', '#FFC700'],
    celebrate: require('../../assets/fire-tiers/celebrate-gold.webp'),
    icon: require('../../assets/fire-tiers/icon-gold.webp'),
  },
  {
    id: 'ruby',
    from: 20,
    name: 'Ruby Fire',
    emoji: '❤️‍🔥',
    accent: '#FF6B5E',
    glow: ['#FF5A4E', '#E8212F', '#B5001F'],
    sparks: ['#FF8A80', '#FF5A4E', '#E8212F', '#FFD0CC', '#FF3B3B'],
    celebrate: require('../../assets/fire-tiers/celebrate-ruby.webp'),
    icon: require('../../assets/fire-tiers/icon-ruby.webp'),
  },
  {
    id: 'rose',
    from: 40,
    name: 'Rose Fire',
    emoji: '🌸',
    accent: '#FF8AE2',
    glow: ['#FF7AD9', '#F03FC0', '#C2189A'],
    sparks: ['#FFC2EF', '#FF7AD9', '#F03FC0', '#FFE6F8', '#FF4FCB'],
    celebrate: require('../../assets/fire-tiers/celebrate-rose.webp'),
    icon: require('../../assets/fire-tiers/icon-rose.webp'),
  },
  {
    id: 'violet',
    from: 50,
    name: 'Violet Fire',
    emoji: '💜',
    accent: '#C4A0FF',
    glow: ['#B98CFF', '#8A4DFF', '#5E1FE0'],
    sparks: ['#DCC8FF', '#B98CFF', '#8A4DFF', '#F0E8FF', '#A066FF'],
    celebrate: require('../../assets/fire-tiers/celebrate-violet.webp'),
    icon: require('../../assets/fire-tiers/icon-violet.webp'),
  },
  {
    id: 'sapphire',
    from: 70,
    name: 'Sapphire Fire',
    emoji: '💙',
    accent: '#6FD0FF',
    glow: ['#5CC8FF', '#1E9BFF', '#0066E0'],
    sparks: ['#B8E8FF', '#5CC8FF', '#1E9BFF', '#E6F7FF', '#38B2FF'],
    celebrate: require('../../assets/fire-tiers/celebrate-sapphire.webp'),
    icon: require('../../assets/fire-tiers/icon-sapphire.webp'),
  },
  {
    id: 'emerald',
    from: 100,
    name: 'Emerald Fire',
    emoji: '💚',
    accent: '#5EEB98',
    glow: ['#4EE38A', '#14C25A', '#008F3A'],
    sparks: ['#B5F7CF', '#4EE38A', '#14C25A', '#E6FFF0', '#2ED673'],
    celebrate: require('../../assets/fire-tiers/celebrate-emerald.webp'),
    icon: require('../../assets/fire-tiers/icon-emerald.webp'),
  },
  {
    id: 'diamond',
    from: 150,
    name: 'Diamond Fire',
    emoji: '💎',
    accent: '#D6F6FF',
    glow: ['#CFF4FF', '#8EDCF5', '#4FB8E0'],
    sparks: ['#FFFFFF', '#CFF4FF', '#8EDCF5', '#E8FBFF', '#B0ECFF'],
    celebrate: require('../../assets/fire-tiers/celebrate-diamond.webp'),
    icon: require('../../assets/fire-tiers/icon-diamond.webp'),
  },
  {
    id: 'glory',
    from: 200,
    name: 'Glory Fire',
    emoji: '👑',
    accent: '#FFD86B',
    glow: ['#FFD86B', '#FF7AD9', '#5CC8FF'],
    sparks: ['#FF5A4E', '#FFE066', '#4EE38A', '#5CC8FF', '#B98CFF', '#FF7AD9'],
    celebrate: require('../../assets/fire-tiers/celebrate-glory.webp'),
    icon: require('../../assets/fire-tiers/icon-glory.webp'),
  },
  {
    id: 'ocean',
    from: 250,
    name: 'Ocean Fire',
    emoji: '🌊',
    accent: '#4FE0D0',
    glow: ['#4FE0D0', '#14B8A6', '#0A7F7A'],
    sparks: ['#B5F5EE', '#4FE0D0', '#14B8A6', '#E6FFFC', '#2DD4BF'],
    celebrate: require('../../assets/fire-tiers/celebrate-ocean.webp'),
    icon: require('../../assets/fire-tiers/icon-ocean.webp'),
  },
  {
    id: 'lime',
    from: 300,
    name: 'Lime Fire',
    emoji: '🍋',
    accent: '#B5F23D',
    glow: ['#B5F23D', '#84CC16', '#4D7C0F'],
    sparks: ['#E4FBB0', '#B5F23D', '#84CC16', '#F5FFE0', '#A3E635'],
    celebrate: require('../../assets/fire-tiers/celebrate-lime.webp'),
    icon: require('../../assets/fire-tiers/icon-lime.webp'),
  },
  {
    id: 'midnight',
    from: 365,
    name: 'Midnight Fire',
    emoji: '🌙',
    accent: '#8FA6FF',
    glow: ['#7E9BFF', '#3F5BFF', '#1E2FB5'],
    sparks: ['#C7D2FF', '#7E9BFF', '#3F5BFF', '#EEF1FF', '#6078FF'],
    celebrate: require('../../assets/fire-tiers/celebrate-midnight.webp'),
    icon: require('../../assets/fire-tiers/icon-midnight.webp'),
  },
  {
    id: 'silver',
    from: 500,
    name: 'Silver Fire',
    emoji: '🤍',
    accent: '#E8E8EE',
    glow: ['#F2F2F7', '#C4C4CE', '#8A8A96'],
    sparks: ['#FFFFFF', '#E8E8EE', '#C4C4CE', '#F7F7FA', '#D9D9E0'],
    celebrate: require('../../assets/fire-tiers/celebrate-silver.webp'),
    icon: require('../../assets/fire-tiers/icon-silver.webp'),
  },
  {
    id: 'pearl',
    from: 750,
    name: 'Pearl Fire',
    emoji: '🦪',
    accent: '#F5E6D3',
    glow: ['#FFF1DE', '#E9CFAE', '#C9A57C'],
    sparks: ['#FFFFFF', '#F5E6D3', '#E9CFAE', '#FFF8EE', '#F0D9BC'],
    celebrate: require('../../assets/fire-tiers/celebrate-pearl.webp'),
    icon: require('../../assets/fire-tiers/icon-pearl.webp'),
  },
  {
    id: 'eternal',
    from: 1000,
    name: 'Eternal Fire',
    emoji: '🌟',
    accent: '#FFF4B8',
    glow: ['#FFFFFF', '#FFD86B', '#B98CFF'],
    sparks: ['#FFFFFF', '#FF5A4E', '#FFE066', '#4EE38A', '#5CC8FF', '#B98CFF', '#FF7AD9'],
    celebrate: require('../../assets/fire-tiers/celebrate-eternal.webp'),
    icon: require('../../assets/fire-tiers/icon-eternal.webp'),
  },
];

/** The fire for a streak of `days`. */
export function fireTier(days: number | null | undefined): FireTier {
  const n = days ?? 0;
  let tier = FIRE_TIERS[0];
  for (const t of FIRE_TIERS) if (n >= t.from) tier = t;
  return tier;
}


/** The badge's first line for a stretch of time. */
export const SPAN_WORDS = { month: 'ONE WHOLE MONTH', quarter: 'THREE MONTHS', half: 'SIX MONTHS' } as const;

/** "ONE WHOLE YEAR", "TWO YEARS" … */
export function yearsWords(years: number): string {
  const words = ['', 'ONE WHOLE YEAR', 'TWO YEARS', 'THREE YEARS', 'FOUR YEARS', 'FIVE YEARS'];
  return words[years] ?? `${years} YEARS`;
}

/** The next fire up, and how many days until it, or null at the top. */
export function nextFireTier(days: number): { tier: FireTier; in: number } | null {
  const next = FIRE_TIERS.find((t) => t.from > days);
  return next ? { tier: next, in: next.from - days } : null;
}

export type Milestone =
  /** A whole year, or two, or more (365, 730 …): its own animation. */
  | { kind: 'year'; tier: FireTier; years: number }
  /** One month (30), three months (90) and six months (180): each its own animation. */
  | { kind: 'month' | 'quarter' | 'half'; tier: FireTier }
  /** Today reached a new colour of fire. */
  | { kind: 'new-fire'; tier: FireTier }
  /** Another ten days on the same fire. */
  | { kind: 'ten'; tier: FireTier }
  | null;

/**
 * Did this reading carry the run over `n`? With the run before the reading
 * known, any step across counts (9 → 11 after a Grace Day crosses 10) and a
 * reading that leaves the run where it was (10 → 10, the day already counted)
 * crosses nothing. Without it, only landing exactly on `n` does.
 */
function crossed(n: number, days: number, previous: number | null | undefined): boolean {
  return previous != null ? previous < n && n <= days : days === n;
}

/** Did a new colour of fire start with this reading? (The flame lands in the old one and changes.) */
export function startsFire(days: number | null | undefined, previous?: number | null): boolean {
  if (!days || days <= 0) return false;
  return crossed(fireTier(days).from, days, previous) && fireTier(days).from > 0;
}

/** The fire before this reading: the run before it when known, else the day before. */
export function fireBefore(days: number | null | undefined, previous?: number | null): FireTier {
  if (!startsFire(days, previous)) return fireTier(days);
  return fireTier(previous ?? days! - 1);
}

/**
 * What this reading is, as a milestone: a whole year, a new fire, one month,
 * three months, six months, or another ten days. A year wins over the rest:
 * 365 is also the day Midnight Fire starts, and the celebration says so too
 * (`startsFire`). `previous` is the run before the reading, when known.
 */
export function milestoneFor(days: number | null | undefined, previous?: number | null): Milestone {
  if (!days || days <= 0) return null;
  if (previous != null && previous >= days) return null;
  const tier = fireTier(days);
  const step = (size: number) =>
    previous != null ? Math.floor(days / size) > Math.floor(previous / size) : days % size === 0;
  if (step(365)) return { kind: 'year', tier, years: Math.floor(days / 365) };
  if (startsFire(days, previous)) return { kind: 'new-fire', tier };
  if (crossed(30, days, previous)) return { kind: 'month', tier };
  if (crossed(90, days, previous)) return { kind: 'quarter', tier };
  if (crossed(180, days, previous)) return { kind: 'half', tier };
  return step(10) ? { kind: 'ten', tier } : null;
}
