import { useCallback, useState } from 'react';
import { ScrollView, Text, View } from 'react-native';
import { useRouter } from 'expo-router';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import {
  useAddGoal,
  useEditGoal,
  useGoals,
  useRemoveGoal,
  useTickGoal,
} from '../src/api/queries';
import { ApiError } from '../src/api/client';
import type { Goal } from '../src/api/types';
import { useReduceMotionPreference } from '../src/components/Flame';
import { Icon } from '../src/components/Icon';
import { ConfettiShower } from '../src/components/NewYear';
import { useAuth } from '../src/state/auth';
import { Object3D } from '../src/ui/art';
import { Button } from '../src/ui/Button';
import { TextField } from '../src/ui/inputs';
import { Press } from '../src/ui/Press';
import { BackHeader, EmptyState, KeyboardView, Sheet, Skeleton } from '../src/ui/screen';
import { useTokens } from '../src/theme/ThemeProvider';
import { ELEVATION, POP } from '../src/theme/tokens';

/** The server's limit (`profiles.models.Goal`). */
const MAX_LENGTH = 200;

const IDEAS = ['Read my Bible every day', 'Pray every morning', 'Do better in school'];

/**
 * My goals: New Year resolutions, or anything a teen is working towards.
 *
 * Opened from the New Year banner on Today in the first week of January, and
 * from Me all year. Private to whoever wrote them. Nothing here has a deadline
 * and nothing is ever marked late (12-gamification.md).
 */
export default function GoalsScreen() {
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const { isGuest } = useAuth();
  const calm = useReduceMotionPreference();

  const goals = useGoals(!isGuest);
  const add = useAddGoal();
  const tick = useTickGoal();

  const [text, setText] = useState('');
  const [editing, setEditing] = useState<Goal | null>(null);
  const [shower, setShower] = useState(0);
  const celebrate = useCallback(() => {
    if (!calm) setShower((n) => n + 1);
  }, [calm]);
  const endShower = useCallback(() => setShower(0), []);

  const back = () => (router.canGoBack() ? router.back() : router.replace('/me'));

  const save = () => {
    const words = text.trim();
    if (!words || add.isPending) return;
    add.mutate(words, {
      onSuccess: () => {
        setText('');
        celebrate();
      },
    });
  };

  const toggle = (goal: Goal) => {
    tick.mutate({ id: goal.id, done: !goal.is_done });
    if (!goal.is_done) celebrate();
  };

  const list = goals.data ?? [];

  return (
    <View className="flex-1 bg-surf-base">
      <BackHeader title="My goals" onBack={back} />

      {isGuest ? (
        <View className="flex-1 justify-center">
          <EmptyState
            drawing="reading"
            message="Sign up to write down what you are working towards and keep it with your profile."
            actionLabel="Create account"
            onAction={() => router.push('/sign-up')}
          />
        </View>
      ) : (
        <KeyboardView>
          <ScrollView
            showsVerticalScrollIndicator={false}
            keyboardShouldPersistTaps="handled"
            contentContainerStyle={{
              gap: 16,
              paddingHorizontal: 20,
              paddingTop: 8,
              paddingBottom: Math.max(insets.bottom, 16) + 16,
            }}
          >
            <View className="flex-row items-center gap-3">
              <View className="flex-1 gap-2">
                <Text
                  accessibilityRole="header"
                  className="font-ui-xb text-[32px] leading-10 tracking-[-0.64px] text-ink-1"
                >
                  What are you working towards?
                </Text>
                <Text className="font-ui text-[16px] leading-6 text-ink-2">
                  A resolution, a habit, a dream. Big or small.
                </Text>
              </View>
              <View className="h-[88px] w-[88px] items-center justify-center rounded-full bg-pop-amber">
                <Object3D name="target" size={72} />
              </View>
            </View>

            <TextField
              label="My goal"
              value={text}
              onChange={(value) => {
                setText(value);
                if (add.isError) add.reset();
              }}
              multiline
              maxLength={MAX_LENGTH}
              placeholder="This year I want to…"
              error={add.isError ? problem(add.error) : undefined}
            />

            {/* A way past the blank page, for someone with none yet. */}
            {goals.isSuccess && list.length === 0 && !text && (
              <View className="flex-row flex-wrap gap-2">
                {IDEAS.map((idea) => (
                  <Press
                    key={idea}
                    onPress={() => setText(idea)}
                    accessibilityLabel={`Use this idea: ${idea}`}
                    className="h-11 justify-center rounded-full bg-surf-sunken px-4"
                  >
                    <Text className="font-ui-sb text-[14px] leading-5 text-ink-1">{idea}</Text>
                  </Press>
                ))}
              </View>
            )}

            <Button
              label="Save goal"
              onPress={save}
              loading={add.isPending}
              disabled={!text.trim()}
              className="w-full"
            />

            <View className="flex-row items-center gap-2">
              <PrivacyLock />
              <Text className="flex-1 font-ui-md text-[12px] leading-4 text-ink-3">
                Saved to your profile. Only you can see it.
              </Text>
            </View>

            {goals.isPending ? (
              <>
                <Skeleton height={64} />
                <Skeleton height={64} />
              </>
            ) : goals.isError && !goals.data ? (
              <EmptyState
                drawing="sitting"
                message="We couldn’t load your goals. Check your connection, then try again."
                actionLabel="Try again"
                onAction={() => goals.refetch()}
              />
            ) : (
              list.map((goal) => (
                <GoalRow
                  key={goal.id}
                  goal={goal}
                  onToggle={() => toggle(goal)}
                  onEdit={() => setEditing(goal)}
                />
              ))
            )}
            {tick.isError && (
              <Text
                accessibilityLiveRegion="polite"
                className="font-ui-md text-[14px] leading-5 text-feedback-error"
              >
                That didn’t save. Check your connection, then try again.
              </Text>
            )}
          </ScrollView>
        </KeyboardView>
      )}

      {/* Keyed, so the fields start from the goal that was opened. */}
      {editing && <EditSheet key={editing.id} goal={editing} onClose={() => setEditing(null)} />}
      {shower > 0 && <ConfettiShower key={shower} onDone={endShower} />}
    </View>
  );
}

function PrivacyLock() {
  const tokens = useTokens();
  return <Icon name="lock" size={16} color={tokens.text3} />;
}

function GoalRow({
  goal,
  onToggle,
  onEdit,
}: {
  goal: Goal;
  onToggle: () => void;
  onEdit: () => void;
}) {
  const tokens = useTokens();
  return (
    <View
      className="w-full flex-row items-center rounded-2xl bg-surf-raised"
      style={ELEVATION.card}
    >
      <Press
        onPress={onToggle}
        accessibilityRole="checkbox"
        accessibilityState={{ checked: goal.is_done }}
        accessibilityLabel={goal.text}
        className="min-h-[64px] min-w-0 flex-1 flex-row items-center gap-3 py-3 pl-4"
      >
        <View
          className={`h-7 w-7 items-center justify-center rounded-full ${
            goal.is_done ? 'bg-pop-green' : 'border-2 border-line-strong'
          }`}
        >
          {goal.is_done && <Icon name="check" size={18} color={POP.on} />}
        </View>
        <Text
          className={`flex-1 font-ui-sb text-[16px] leading-6 ${
            goal.is_done ? 'text-ink-3 line-through' : 'text-ink-1'
          }`}
        >
          {goal.text}
        </Text>
      </Press>
      <Press
        onPress={onEdit}
        accessibilityLabel={`Change or remove: ${goal.text}`}
        className="h-12 w-12 items-center justify-center"
      >
        <Icon name="more" size={20} color={tokens.text1} />
      </Press>
    </View>
  );
}

function EditSheet({ goal, onClose }: { goal: Goal; onClose: () => void }) {
  const [text, setText] = useState(goal.text);
  const edit = useEditGoal();
  const remove = useRemoveGoal();
  const error = edit.error ?? remove.error;
  const words = text.trim();
  return (
    <Sheet visible onClose={onClose}>
      <TextField
        label="My goal"
        value={text}
        onChange={setText}
        multiline
        maxLength={MAX_LENGTH}
        error={error ? problem(error) : undefined}
      />
      <Button
        label="Save changes"
        onPress={() => edit.mutate({ id: goal.id, text: words }, { onSuccess: onClose })}
        loading={edit.isPending}
        disabled={!words || words === goal.text || remove.isPending}
        className="w-full"
      />
      <Button
        label="Remove this goal"
        variant="tertiary"
        onPress={() => remove.mutate(goal.id, { onSuccess: onClose })}
        loading={remove.isPending}
        disabled={edit.isPending}
        className="w-full"
      />
    </Sheet>
  );
}

/** The server's own words when it refused; otherwise it is the connection. */
function problem(error: Error): string {
  return error instanceof ApiError && error.status === 400
    ? error.message
    : 'That didn’t save. Check your connection, then try again.';
}
