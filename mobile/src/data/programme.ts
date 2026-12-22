import type { CampSection, LiveSession } from '../api/types';
import { dayLabel, timeLabel } from './events';

/** What the timetable says and when, for the event page and its own screen. */

export const SECTION_LABEL: Record<CampSection, string> = {
  children: 'Children',
  teens: 'Teens',
};

/** How long a session with no end, and nothing after it, is taken to run. */
const OPEN_ENDED_MS = 2 * 60 * 60 * 1000;

/**
 * The clock at the event, whatever zone the phone is set to. The server gives
 * times in the event's zone ("2026-12-22T09:00:00+01:00"), so the time as
 * written is the one to show. For labels only: compare instants with `start`.
 */
function atEvent(iso: string): Date {
  const [, y, m, d, h, min] = (/^(\d+)-(\d+)-(\d+)T(\d+):(\d+)/.exec(iso) ?? []).map(Number);
  return y ? new Date(y, m - 1, d, h, min) : new Date(iso);
}

const start = (session: LiveSession) => new Date(session.starts_at).getTime();

/** When it is over: its own end, else when the next thing starts. */
function endOf(session: LiveSession, sessions: LiveSession[]): number {
  if (session.ends_at) return new Date(session.ends_at).getTime();
  const later = sessions.map(start).filter((at) => at > start(session));
  return Math.min(start(session) + OPEN_ENDED_MS, ...later);
}

export function isOn(session: LiveSession, sessions: LiveSession[], now: number): boolean {
  return start(session) <= now && now < endOf(session, sessions);
}

/** Everything on at `now` (children and teens may be in two halls), and what follows. */
export function nowAndNext(sessions: LiveSession[], now: number) {
  const upcoming = sessions.filter((s) => start(s) > now).sort((a, b) => start(a) - start(b));
  return {
    on: sessions.filter((s) => isOn(s, sessions, now)),
    next: upcoming.filter((s) => start(s) === start(upcoming[0])),
  };
}

/** The timetable cut into days, in order. */
export function byDay(sessions: LiveSession[]): { day: string; sessions: LiveSession[] }[] {
  const days: { day: string; sessions: LiveSession[] }[] = [];
  for (const session of [...sessions].sort((a, b) => start(a) - start(b))) {
    const day = dayLabel(atEvent(session.starts_at));
    const last = days[days.length - 1];
    if (last?.day === day) last.sessions.push(session);
    else days.push({ day, sessions: [session] });
  }
  return days;
}

/** "9:00 am – 10:30 am" */
export function sessionTime(session: LiveSession): string {
  const from = timeLabel(atEvent(session.starts_at));
  return session.ends_at ? `${from} – ${timeLabel(atEvent(session.ends_at))}` : from;
}

/** "Sat 12 Dec · 2:05 pm", for when an update was posted. */
export function postedLabel(iso: string): string {
  const at = atEvent(iso);
  return `${dayLabel(at)} · ${timeLabel(at)}`;
}
