import { useCallback, useState } from 'react';
import { RefreshControl, ScrollView, View } from 'react-native';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useEventLive } from '../../../src/api/queries';
import { SessionCard, UpdateRow, useMinute } from '../../../src/components/EventLive';
import { byDay, isOn } from '../../../src/data/programme';
import { ChipRow } from '../../../src/ui/inputs';
import {
  BackHeader,
  EmptyState,
  OfflineBar,
  SectionTitle,
  Skeleton,
} from '../../../src/ui/screen';

const VIEWS = [
  { value: 'timetable', label: 'Timetable' },
  { value: 'updates', label: 'Updates' },
] as const;

/** An event's whole timetable with its outlines, and every update posted. */
export default function TimetableScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const now = useMinute();
  const [view, setView] = useState<(typeof VIEWS)[number]['value']>('timetable');
  const live = useEventLive(id);
  const data = live.data;

  const back = useCallback(
    () =>
      router.canGoBack()
        ? router.back()
        : router.replace({ pathname: '/event/[id]', params: { id } }),
    [router, id],
  );

  return (
    <View className="flex-1 bg-surf-base">
      <BackHeader title="At the event" onBack={back} />
      {live.isError && !!data && <OfflineBar />}
      <ScrollView
        showsVerticalScrollIndicator={false}
        contentContainerStyle={{
          flexGrow: 1,
          gap: 12,
          paddingHorizontal: 20,
          paddingTop: 8,
          paddingBottom: insets.bottom + 24,
        }}
        refreshControl={
          <RefreshControl refreshing={live.isRefetching} onRefresh={live.refetch} />
        }
      >
        {data ? (
          <>
            <ChipRow options={VIEWS} value={view} onChange={setView} />
            {view === 'timetable' &&
              (data.sessions.length === 0 ? (
                <EmptyState
                  drawing="strolling"
                  message="The timetable is not here yet. It will show as soon as it is ready."
                />
              ) : (
                byDay(data.sessions).map(({ day, sessions }) => (
                  <View key={day} className="w-full gap-3 pb-2">
                    <SectionTitle>{day}</SectionTitle>
                    {sessions.map((session) => (
                      <SessionCard
                        key={session.id}
                        session={session}
                        eventId={id}
                        on={isOn(session, data.sessions, now)}
                      />
                    ))}
                  </View>
                ))
              ))}
            {view === 'updates' &&
              (data.updates.length === 0 ? (
                <EmptyState
                  drawing="reading"
                  message={
                    data.is_registered || data.can_teach
                      ? 'No updates yet. Anything the organisers post will show here.'
                      : 'Updates are for everyone registered for this event.'
                  }
                />
              ) : (
                data.updates.map((update) => <UpdateRow key={update.id} update={update} />)
              ))}
          </>
        ) : live.isPending ? (
          <>
            <Skeleton height={40} radius={999} />
            <Skeleton height={110} />
            <Skeleton height={110} />
            <Skeleton height={110} />
          </>
        ) : (
          <View className="flex-1 justify-center">
            <EmptyState
              drawing="sitting"
              message="We couldn’t load the timetable. Check your connection, then try again."
              actionLabel="Try again"
              onAction={() => live.refetch()}
            />
          </View>
        )}
      </ScrollView>
    </View>
  );
}
