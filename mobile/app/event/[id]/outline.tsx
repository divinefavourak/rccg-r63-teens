import { useCallback, useEffect, useState } from 'react';
import { Platform, ScrollView, Text, View } from 'react-native';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { activateKeepAwakeAsync, deactivateKeepAwake } from 'expo-keep-awake';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useEventLive } from '../../../src/api/queries';
import type { CampSection } from '../../../src/api/types';
import { Markdown } from '../../../src/components/Markdown';
import { SECTION_LABEL } from '../../../src/data/programme';
import { PopCard, PopEyebrow } from '../../../src/ui/cards';
import { ChipRow } from '../../../src/ui/inputs';
import { BackHeader, EmptyState, SectionTitle, Skeleton } from '../../../src/ui/screen';

const KEEP_AWAKE_TAG = 'outline';
const BODY = 'font-ui text-[18px] leading-7 text-ink-1';

const EDITIONS = [
  { value: 'student', label: 'Outline' },
  { value: 'teacher', label: 'Teacher’s notes' },
] as const;

/**
 * A Bible study outline. A teen reads their own; a teacher can switch between
 * the children's and the teens', and has the teacher's notes on a second tab,
 * so the phone can be shown to the group on the first.
 *
 * It is read from the event's one saved answer, so it opens with no signal.
 */
export default function OutlineScreen() {
  const params = useLocalSearchParams<{ id: string; session: string; section: CampSection }>();
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const live = useEventLive(params.id);
  const [section, setSection] = useState<CampSection>(params.section);
  const [edition, setEdition] = useState<(typeof EDITIONS)[number]['value']>('student');

  const session = live.data?.sessions.find((s) => s.id === params.session);
  const outline = session?.outlines.find((o) => o.section === section) ?? session?.outlines[0];
  const open = !!outline;

  // Held up in front of a group for half an hour: do not let it go dark.
  useEffect(() => {
    if (Platform.OS === 'web' || !open) return;
    activateKeepAwakeAsync(KEEP_AWAKE_TAG).catch(() => {});
    return () => {
      deactivateKeepAwake(KEEP_AWAKE_TAG).catch(() => {});
    };
  }, [open]);

  const back = useCallback(
    () =>
      router.canGoBack()
        ? router.back()
        : router.replace({ pathname: '/event/[id]/timetable', params: { id: params.id } }),
    [router, params.id],
  );

  if (!session || !outline) {
    return (
      <View className="flex-1 bg-surf-base">
        <BackHeader title="Bible study" onBack={back} />
        {live.isPending ? (
          <View className="gap-4 px-5 pt-2">
            <Skeleton width="80%" height={40} radius={8} />
            <Skeleton height={100} />
            <Skeleton height={240} />
          </View>
        ) : (
          <View className="flex-1 justify-center">
            <EmptyState
              drawing="sitting"
              message={
                live.data
                  ? 'This outline is not here any more. See what else is on the timetable.'
                  : 'We couldn’t load this outline. Check your connection, then try again.'
              }
              actionLabel={live.data ? 'Back' : 'Try again'}
              onAction={() => (live.data ? back() : live.refetch())}
            />
          </View>
        )}
      </View>
    );
  }

  const teaching = outline.teacher_notes !== undefined;
  const sections = session.outlines.map((o) => ({
    value: o.section,
    label: SECTION_LABEL[o.section],
  }));

  return (
    <View className="flex-1 bg-surf-base">
      <BackHeader title={session.title} onBack={back} />
      <ScrollView
        showsVerticalScrollIndicator={false}
        contentContainerStyle={{
          gap: 16,
          paddingHorizontal: 20,
          paddingTop: 8,
          paddingBottom: insets.bottom + 32,
        }}
      >
        {sections.length > 1 && (
          <ChipRow options={sections} value={outline.section} onChange={setSection} />
        )}
        {teaching && <ChipRow options={EDITIONS} value={edition} onChange={setEdition} />}

        <Text
          accessibilityRole="header"
          className="font-ui-xb text-[32px] leading-10 tracking-[-0.64px] text-ink-1"
        >
          {outline.title}
        </Text>

        {teaching && edition === 'teacher' ? (
          outline.teacher_notes ? (
            <Markdown source={outline.teacher_notes} className={BODY} />
          ) : (
            <EmptyState
              drawing="reading"
              message="No teacher’s notes have been written for this one."
            />
          )
        ) : (
          <>
            {!!outline.passages && (
              <View className="w-full gap-1 rounded-2xl bg-surf-sunken p-4">
                <Text className="font-ui-md text-[12px] uppercase leading-4 tracking-[0.96px] text-ink-2">
                  Read
                </Text>
                <Text className="font-ui-sb text-[17px] leading-6 text-ink-1">
                  {outline.passages}
                </Text>
              </View>
            )}
            {!!outline.memory_verse && (
              <PopCard colour="amber" className="w-full gap-1">
                <PopEyebrow>Memory verse</PopEyebrow>
                <Text className="font-ui-b text-[17px] leading-6 text-pop-on">
                  {outline.memory_verse}
                </Text>
              </PopCard>
            )}
            <Markdown source={outline.body} className={BODY} />
            {!!outline.questions && (
              <View className="w-full gap-3">
                <SectionTitle>Talk about it</SectionTitle>
                <Markdown source={outline.questions} className={BODY} />
              </View>
            )}
          </>
        )}
      </ScrollView>
    </View>
  );
}
