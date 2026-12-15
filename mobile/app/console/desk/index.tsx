import { RefreshControl, ScrollView, Text, View } from 'react-native';
import { useRouter } from 'expo-router';

import { useDeskEvents } from '../../../src/api/queries';
import type { DeskEvent } from '../../../src/api/types';
import { Icon } from '../../../src/components/Icon';
import { dayLabel } from '../../../src/data/events';
import { useTeacherTools } from '../../../src/state/teacher';
import { Press } from '../../../src/ui/Press';
import { EmptyState, Skeleton, TabHeader } from '../../../src/ui/screen';
import { useTokens } from '../../../src/theme/ThemeProvider';
import { ELEVATION } from '../../../src/theme/tokens';

/**
 * The registration desk: the upcoming events, each with how many are coming
 * and how many applications wait to be confirmed (`events/desk_views.py`).
 *
 * The registration department sees everyone in the region; a coordinator sees
 * their own province's people. The server decides which, so the same screen
 * serves both.
 */
export default function DeskScreen() {
  const router = useRouter();
  const tools = useTeacherTools();
  const events = useDeskEvents(tools.desk);

  if (!tools.desk) {
    return (
      <View className="flex-1 bg-surf-base">
        <TabHeader title="Registration desk" />
        <View className="flex-1 justify-center">
          <EmptyState
            drawing="sitting"
            message="The desk is for the registration department and coordinators."
          />
        </View>
      </View>
    );
  }

  const list = events.data ?? [];

  return (
    <View className="flex-1 bg-surf-base">
      <TabHeader title="Registration desk" />
      <ScrollView
        showsVerticalScrollIndicator={false}
        contentContainerStyle={{ flexGrow: 1, gap: 12, paddingHorizontal: 20, paddingTop: 8, paddingBottom: 24 }}
        refreshControl={<RefreshControl refreshing={events.isRefetching} onRefresh={events.refetch} />}
      >
        <Text className="font-ui text-[14px] leading-5 text-ink-2">
          Everyone who registered or applied for an event, and the applications waiting for you.
        </Text>

        {events.isPending ? (
          <>
            <Skeleton height={132} />
            <Skeleton height={132} />
          </>
        ) : events.isError && !events.data ? (
          <View className="flex-1 justify-center">
            <EmptyState
              drawing="sitting"
              message="We couldn’t load the events. Check your connection, then try again."
              actionLabel="Try again"
              onAction={() => events.refetch()}
            />
          </View>
        ) : list.length === 0 ? (
          <View className="flex-1 justify-center">
            <EmptyState
              drawing="plant"
              message="Nobody has registered for an upcoming event yet. They will show here as they do."
            />
          </View>
        ) : (
          list.map((event) => (
            <DeskEventCard
              key={event.id}
              event={event}
              onOpen={() =>
                router.push({ pathname: '/console/desk/[id]', params: { id: event.id } })
              }
            />
          ))
        )}
      </ScrollView>
    </View>
  );
}

function DeskEventCard({ event, onOpen }: { event: DeskEvent; onOpen: () => void }) {
  const tokens = useTokens();
  const t = event.totals;
  return (
    <Press
      onPress={onOpen}
      scaleTo={0.985}
      accessibilityLabel={`${event.title}: ${t.holding_a_place} coming, ${t.awaiting} waiting to be confirmed`}
      className="w-full gap-3 rounded-2xl bg-surf-raised p-4"
      style={ELEVATION.card}
    >
      <View className="flex-row items-start gap-2">
        <View className="min-w-0 flex-1">
          <Text numberOfLines={2} className="font-ui-sb text-[16px] leading-6 text-ink-1">
            {event.title}
          </Text>
          <Text numberOfLines={1} className="font-ui text-[14px] leading-5 text-ink-2">
            {[dayLabel(new Date(event.start_datetime)), event.venue].filter(Boolean).join(' · ')}
          </Text>
        </View>
        <Icon name="chevronRight" size={20} color={tokens.text2} />
      </View>
      <View className="flex-row gap-2">
        <Count value={t.holding_a_place} label="coming" />
        <Count value={t.awaiting} label="to confirm" pop={t.awaiting > 0} />
        <Count value={t.guests} label={t.guests === 1 ? 'guest' : 'guests'} />
      </View>
    </Press>
  );
}

/** One number on the card. Amber, with dark text in both themes, when it is work waiting. */
function Count({ value, label, pop = false }: { value: number; label: string; pop?: boolean }) {
  return (
    <View className={`flex-1 rounded-xl px-3 py-2 ${pop ? 'bg-pop-amber' : 'bg-surf-sunken'}`}>
      <Text className={`font-ui-xb text-[20px] leading-7 ${pop ? 'text-pop-on' : 'text-ink-1'}`}>
        {value}
      </Text>
      <Text
        numberOfLines={1}
        className={`font-ui-md text-[12px] leading-4 ${pop ? 'text-pop-on' : 'text-ink-2'}`}
      >
        {label}
      </Text>
    </View>
  );
}
