import { useEffect, useState } from 'react';
import { Text, View } from 'react-native';
import { useRouter } from 'expo-router';

import { useEventLive } from '../api/queries';
import type { LiveSession, LiveUpdate } from '../api/types';
import { nowAndNext, postedLabel, SECTION_LABEL, sessionTime } from '../data/programme';
import { ELEVATION } from '../theme/tokens';
import { useTokens } from '../theme/ThemeProvider';
import { Button } from '../ui/Button';
import { PopCard, PopEyebrow } from '../ui/cards';
import { Press } from '../ui/Press';
import { SectionTitle } from '../ui/screen';
import { Icon } from './Icon';

/** The time, moving on each minute, so "Now" does not stay on what has ended. */
export function useMinute(): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 60 * 1000);
    return () => clearInterval(timer);
  }, []);
  return now;
}

/**
 * The event as it happens, on the event's own page: the newest update, what is
 * on now and next, and the way to the whole timetable with its outlines.
 *
 * Draws nothing for an event with neither, and nothing when it cannot load:
 * the page around it stands without it.
 */
export function EventLiveBlock({ eventId }: { eventId: string }) {
  const router = useRouter();
  const now = useMinute();
  const live = useEventLive(eventId).data;
  if (!live || (live.sessions.length === 0 && live.updates.length === 0)) return null;

  const { on, next } = nowAndNext(live.sessions, now);
  const latest = live.updates[0];
  const outlines = live.sessions.some((s) => s.outlines.length > 0);

  return (
    <View className="w-full gap-3">
      {latest && (
        <PopCard colour="amber" className="w-full gap-1">
          <PopEyebrow>Latest update</PopEyebrow>
          <Text className="font-ui-b text-[17px] leading-6 text-pop-on">{latest.title}</Text>
          {!!latest.body && (
            <Text className="font-ui text-[14px] leading-5 text-pop-on">{latest.body}</Text>
          )}
          <Text className="font-ui-md text-[12px] leading-4 text-pop-on">
            {postedLabel(latest.created_at)}
          </Text>
        </PopCard>
      )}

      {on.length > 0 && <SectionTitle>On now</SectionTitle>}
      {on.map((session) => (
        <SessionCard key={session.id} session={session} eventId={eventId} on />
      ))}

      {next.length > 0 && <SectionTitle>Up next</SectionTitle>}
      {next.map((session) => (
        <SessionCard key={session.id} session={session} eventId={eventId} />
      ))}

      <Button
        label={outlines ? 'Timetable and Bible study' : 'See everything'}
        variant="secondary"
        onPress={() => router.push({ pathname: '/event/[id]/timetable', params: { id: eventId } })}
        className="w-full"
      />
    </View>
  );
}

/** One thing on the timetable, with a button for each outline it carries. */
export function SessionCard({
  session,
  eventId,
  on = false,
}: {
  session: LiveSession;
  eventId: string;
  on?: boolean;
}) {
  const router = useRouter();
  const tokens = useTokens();
  const several = session.outlines.length > 1;

  return (
    <View className="w-full gap-2 rounded-2xl bg-surf-raised p-4" style={ELEVATION.card}>
      <View className="flex-row flex-wrap items-center gap-2">
        <Text className="font-ui-md text-[14px] leading-5 text-ink-2">{sessionTime(session)}</Text>
        {on && <Tag className="bg-pop-green">On now</Tag>}
        {!!session.section && (
          <Tag className="bg-pop-sky">{SECTION_LABEL[session.section]}</Tag>
        )}
      </View>
      <Text className="font-ui-b text-[17px] leading-6 text-ink-1">{session.title}</Text>
      {!!session.venue && (
        <View className="flex-row items-center gap-1.5">
          <Icon name="mapPin" size={16} color={tokens.text2} />
          <Text className="flex-1 font-ui text-[14px] leading-5 text-ink-2">{session.venue}</Text>
        </View>
      )}
      {!!session.note && (
        <Text className="font-ui text-[14px] leading-5 text-ink-2">{session.note}</Text>
      )}

      {session.outlines.map((outline) => (
        <Press
          key={outline.id}
          onPress={() =>
            router.push({
              pathname: '/event/[id]/outline',
              params: { id: eventId, session: session.id, section: outline.section },
            })
          }
          accessibilityRole="button"
          accessibilityLabel={`Open the outline: ${outline.title}`}
          className="mt-1 min-h-12 w-full flex-row items-center gap-3 rounded-2xl bg-surf-sunken px-4 py-2.5"
        >
          <Icon name="book" size={20} color={tokens.text1} />
          <View className="min-w-0 flex-1">
            <Text numberOfLines={2} className="font-ui-sb text-[14px] leading-5 text-ink-1">
              {outline.title}
            </Text>
            <Text numberOfLines={1} className="font-ui-md text-[12px] leading-4 text-ink-2">
              {[several && SECTION_LABEL[outline.section], outline.passages || 'Bible study outline']
                .filter(Boolean)
                .join(' · ')}
            </Text>
          </View>
          <Icon name="chevronRight" size={20} color={tokens.text2} />
        </Press>
      ))}
    </View>
  );
}

function Tag({ children, className }: { children: string; className: string }) {
  return (
    <View className={`rounded-full px-2.5 py-0.5 ${className}`}>
      <Text className="font-ui-sb text-[12px] leading-4 text-pop-on">{children}</Text>
    </View>
  );
}

export function UpdateRow({ update }: { update: LiveUpdate }) {
  return (
    <View className="w-full gap-1 rounded-2xl bg-surf-raised p-4" style={ELEVATION.card}>
      <Text className="font-ui-b text-[17px] leading-6 text-ink-1">{update.title}</Text>
      {!!update.body && (
        <Text className="font-ui text-[14px] leading-5 text-ink-2">{update.body}</Text>
      )}
      <Text className="font-ui-md text-[12px] leading-4 text-ink-3">
        {postedLabel(update.created_at)}
      </Text>
    </View>
  );
}
