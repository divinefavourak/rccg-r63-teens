/*
  The streak fire's colours, on the website.

  The flame changes colour as a run grows: at 10 days, 20, 40, 50, 70, 100,
  150 and 200 (the user's list, 2026-12-19). Under 10 it is the ordinary orange
  fire, and a reset goes back to it with the usual fresh-start words
  (12-gamification.md): the colour follows the current run, not the best.

  Every 10th day is a milestone moment. When that day reaches a new colour,
  the celebration unfurls wings round the flame and names the new fire; on
  the other tens (30, 60, 80, 90, 110 …) a trophy rises instead.

  Here the colour is a CSS filter on the one fire image. The app bakes the
  same filter into its files (mobile/assets/fire-tiers/, made with the same
  hue-rotate / saturate / brightness maths), since React Native has no image
  filter on iOS. Keep this table in step with mobile/src/data/fireTiers.ts.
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
    | 'glory';

export interface FireTier {
    id: FireTierId;
    /** The first streak day with this fire. */
    from: number;
    name: string;
    emoji: string;
    /** The number, rings and lit day in the celebration. */
    accent: string;
    /** The glow behind the flame: inner, middle and outer. */
    glow: [string, string, string];
    /** Embers and sparks. */
    sparks: string[];
    /** CSS filter that turns the orange fire into this one. Glory animates instead (`fire-glory`). */
    filter: string;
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
        filter: 'none',
    },
    {
        id: 'gold',
        from: 10,
        name: 'Golden Fire',
        emoji: '✨',
        accent: '#FFE066',
        glow: ['#FFE066', '#FFC700', '#FFB000'],
        sparks: ['#FFF3A3', '#FFE066', '#FFD000', '#FFFBE0', '#FFC700'],
        filter: 'hue-rotate(20deg) saturate(1.4) brightness(1.15)',
    },
    {
        id: 'ruby',
        from: 20,
        name: 'Ruby Fire',
        emoji: '❤️‍🔥',
        accent: '#FF6B5E',
        glow: ['#FF5A4E', '#E8212F', '#B5001F'],
        sparks: ['#FF8A80', '#FF5A4E', '#E8212F', '#FFD0CC', '#FF3B3B'],
        filter: 'hue-rotate(-18deg) saturate(1.8) brightness(0.85)',
    },
    {
        id: 'rose',
        from: 40,
        name: 'Rose Fire',
        emoji: '🌸',
        accent: '#FF8AE2',
        glow: ['#FF7AD9', '#F03FC0', '#C2189A'],
        sparks: ['#FFC2EF', '#FF7AD9', '#F03FC0', '#FFE6F8', '#FF4FCB'],
        filter: 'hue-rotate(-72deg) saturate(1.2) brightness(1.05)',
    },
    {
        id: 'violet',
        from: 50,
        name: 'Violet Fire',
        emoji: '💜',
        accent: '#C4A0FF',
        glow: ['#B98CFF', '#8A4DFF', '#5E1FE0'],
        sparks: ['#DCC8FF', '#B98CFF', '#8A4DFF', '#F0E8FF', '#A066FF'],
        filter: 'hue-rotate(-115deg) saturate(1.15) brightness(1.05)',
    },
    {
        id: 'sapphire',
        from: 70,
        name: 'Sapphire Fire',
        emoji: '💙',
        accent: '#6FD0FF',
        glow: ['#5CC8FF', '#1E9BFF', '#0066E0'],
        sparks: ['#B8E8FF', '#5CC8FF', '#1E9BFF', '#E6F7FF', '#38B2FF'],
        filter: 'hue-rotate(175deg) saturate(1.2) brightness(1.05)',
    },
    {
        id: 'emerald',
        from: 100,
        name: 'Emerald Fire',
        emoji: '💚',
        accent: '#5EEB98',
        glow: ['#4EE38A', '#14C25A', '#008F3A'],
        sparks: ['#B5F7CF', '#4EE38A', '#14C25A', '#E6FFF0', '#2ED673'],
        filter: 'hue-rotate(95deg) saturate(1.1)',
    },
    {
        id: 'diamond',
        from: 150,
        name: 'Diamond Fire',
        emoji: '💎',
        accent: '#D6F6FF',
        glow: ['#CFF4FF', '#8EDCF5', '#4FB8E0'],
        sparks: ['#FFFFFF', '#CFF4FF', '#8EDCF5', '#E8FBFF', '#B0ECFF'],
        filter: 'hue-rotate(165deg) saturate(0.35) brightness(1.4)',
    },
    {
        id: 'glory',
        from: 200,
        name: 'Glory Fire',
        emoji: '👑',
        accent: '#FFD86B',
        glow: ['#FFD86B', '#FF7AD9', '#5CC8FF'],
        sparks: ['#FF5A4E', '#FFE066', '#4EE38A', '#5CC8FF', '#B98CFF', '#FF7AD9'],
        filter: 'saturate(1.3) brightness(1.1)',
    },
];

/** The fire for a streak of `days`. */
export const fireTier = (days: number | null | undefined): FireTier => {
    const n = days ?? 0;
    let tier = FIRE_TIERS[0];
    for (const t of FIRE_TIERS) if (n >= t.from) tier = t;
    return tier;
};

/** The next fire up, and how many days until it, or null at the top. */
export const nextFireTier = (days: number): { tier: FireTier; in: number } | null => {
    const next = FIRE_TIERS.find((t) => t.from > days);
    return next ? { tier: next, in: next.from - days } : null;
};

export type Milestone = { kind: 'new-fire' | 'ten'; tier: FireTier } | null;

/** What today's number is, as a milestone. Every 10th day is one. */
export const milestoneFor = (days: number | null | undefined): Milestone => {
    if (!days || days <= 0 || days % 10 !== 0) return null;
    const tier = fireTier(days);
    return { kind: tier.from === days ? 'new-fire' : 'ten', tier };
};

/** Style for an <img> of the fire in a tier's colour. Glory cycles through every colour. */
export const fireStyle = (tier: FireTier): { filter?: string; className?: string } =>
    tier.id === 'glory' ? { className: 'fire-glory' } : tier.filter === 'none' ? {} : { filter: tier.filter };

/** "Golden Fire ✨. 10 more days to Ruby Fire." */
export const fireLine = (days: number): string => {
    const fire = fireTier(days);
    const next = nextFireTier(days);
    if (!next) return `${fire.name} ${fire.emoji}. The highest fire there is.`;
    return `${fire.name} ${fire.emoji}. ${next.in} more ${next.in === 1 ? 'day' : 'days'} to ${next.tier.name}.`;
};
