import { useCallback, useRef, useState } from 'react';
import { Linking, RefreshControl, ScrollView, Text, View } from 'react-native';
import { useLocalSearchParams, useRouter } from 'expo-router';

import {
  useDecideApplication,
  useDeskEvent,
  useDeskPeople,
} from '../../../src/api/queries';
import type { DeskFilter, DeskRegistration, DeskTotals } from '../../../src/api/types';
import { StatusChip } from '../../../src/components/PaymentPieces';
import { dayLabel, formatNaira } from '../../../src/data/events';
import { useDebounced } from '../../../src/data/debounce';
import { useTeacherTools } from '../../../src/state/teacher';
import { Avatar } from '../../../src/ui/cards';
import { Button } from '../../../src/ui/Button';
import { ChipRow, SearchField, TextField } from '../../../src/ui/inputs';
import { BackHeader, EmptyState, SectionTitle, Sheet, Skeleton } from '../../../src/ui/screen';
import { inkOn } from '../../../src/theme/ink';
import { ELEVATION } from '../../../src/theme/tokens';

/**
 * The cash amount typed in, as the server wants it ("15000" or "15000.50"),
 * or null when it is not a positive amount. Commas, spaces and ₦ are allowed;
 * anything else is refused rather than quietly dropped.
 */
function cashAmount(typed: string): string | null {
  const cleaned = typed.replace(/[\s,₦]/g, '');
  if (!/^\d+(\.\d{1,2})?$/.test(cleaned)) return null;
  return Number(cleaned) > 0 ? cleaned : null;
}

const FILTERS = [
  { value: 'awaiting', label: 'To confirm' },
  { value: 'coming', label: 'Coming' },
  { value: 'confirmed', label: 'Confirmed' },
  { value: 'owing', label: 'Not paid' },
  { value: 'checked_in', label: 'Checked in' },
  { value: 'guests', label: 'Guests' },
  { value: 'declined', label: 'Declined' },
  { value: '', label: 'Everyone' },
] as const satisfies readonly { value: DeskFilter; label: string }[];

type Tone = 'calm' | 'good' | 'bad' | 'plain';

/** What a person's row says about where they stand. */
function standing(person: DeskRegistration): { label: string; tone: Tone } {
  if (person.approval_status === 'declined') return { label: 'Declined', tone: 'bad' };
  if (person.status === 'cancelled') return { label: 'Cancelled', tone: 'plain' };
  if (person.status === 'checked_in' || person.status === 'attended')
    return { label: 'Checked in', tone: 'good' };
  if (person.status === 'waitlisted') return { label: 'Waiting list', tone: 'calm' };
  if (person.approval_status === 'awaiting') return { label: 'Waiting to be confirmed', tone: 'calm' };
  if (person.status === 'confirmed') return { label: 'Confirmed · not checked in', tone: 'good' };
  if (person.payment_status === 'pending')
    return {
      label: person.approval_status === 'approved' ? 'Confirmed, not paid yet' : 'Not paid yet',
      tone: 'calm',
    };
  return { label: 'Registered', tone: 'plain' };
}

/**
 * One event at the registration desk: the numbers, where people come from,
 * and the people. Three separate steps on each: confirm (or decline) the
 * application, take cash paid at the venue, and check them in. Confirming
 * never checks anyone in.
 */
export default function DeskEventScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const router = useRouter();
  const tools = useTeacherTools();

  const [show, setShow] = useState<DeskFilter>('awaiting');
  const [search, setSearch] = useState('');
  const query = useDebounced(search, 350);
  // One province at a time ('' for all), by the code the server filters on.
  const [province, setProvince] = useState('');
  // Each province's name as last seen, for a picked one that has emptied.
  const names = useRef(new Map<string, string>());

  const event = useDeskEvent(id);
  const people = useDeskPeople(id, show, query, province);
  const decide = useDecideApplication();

  const [declining, setDeclining] = useState<DeskRegistration | null>(null);
  const [reason, setReason] = useState('');
  const [paying, setPaying] = useState<DeskRegistration | null>(null);
  // The same sheet takes one person's money or a coordinator's whole group's.
  const [forGroup, setForGroup] = useState(false);
  const [amount, setAmount] = useState('');
  const [failed, setFailed] = useState<string | null>(null);

  const back = () => (router.canGoBack() ? router.back() : router.replace('/console/desk'));

  const refresh = useCallback(() => {
    event.refetch();
    people.refetch();
  }, [event, people]);

  const act = useCallback(
    async (person: DeskRegistration, decision: 'approve' | 'checkin') => {
      setFailed(null);
      try {
        await decide.mutateAsync({ id: person.id, decision });
      } catch (error) {
        setFailed(error instanceof Error ? error.message : 'That did not go through. Try again.');
      }
    },
    [decide],
  );

  const confirmCash = useCallback(async () => {
    if (!paying) return;
    setFailed(null);
    const value = cashAmount(amount);
    if (!value) {
      setFailed('Enter the amount they paid, in naira, for example 15000.');
      return;
    }
    try {
      await decide.mutateAsync({ id: paying.id, decision: forGroup ? 'group_cash' : 'cash', amount: value });
      setPaying(null);
    } catch (error) {
      // Kept open, with the amount, so it can be corrected and sent again.
      setFailed(error instanceof Error ? error.message : 'That did not go through. Try again.');
    }
  }, [paying, amount, decide, forGroup]);

  const confirmDecline = useCallback(async () => {
    if (!declining) return;
    setFailed(null);
    try {
      await decide.mutateAsync({ id: declining.id, decision: 'decline', reason: reason.trim() });
      setDeclining(null);
      setReason('');
    } catch (error) {
      setFailed(error instanceof Error ? error.message : 'That did not go through. Try again.');
    }
  }, [declining, reason, decide]);

  if (event.isPending) {
    return (
      <View className="flex-1 bg-surf-base">
        <BackHeader title="Registration desk" onBack={back} />
        <View className="gap-4 px-5 pt-4">
          <Skeleton height={120} />
          <Skeleton height={60} />
          <Skeleton height={200} />
        </View>
      </View>
    );
  }

  if (!event.data) {
    return (
      <View className="flex-1 bg-surf-base">
        <BackHeader title="Registration desk" onBack={back} />
        <View className="flex-1 justify-center">
          <EmptyState
            drawing="sitting"
            message="We couldn’t load this event. Check your connection, then try again."
            actionLabel="Try again"
            onAction={() => event.refetch()}
          />
        </View>
      </View>
    );
  }

  const data = event.data;
  const list = people.data ?? [];
  // The province chips, by the code the list filters on ("Not given" is 'none').
  const provinces = data.by_province.map((row) => ({
    value: row.province || 'none',
    label: `${row.name} · ${row.count}`,
    name: row.name,
  }));
  provinces.forEach((row) => names.current.set(row.value, row.name));
  // Every province with anyone in it has a row, even with nobody coming. If a
  // picked one is missing all the same (its last registration was removed),
  // keep its chip at 0 so the filter stays visible and can be cleared.
  if (province && !provinces.some((row) => row.value === province)) {
    const name = names.current.get(province) ?? province;
    provinces.push({ value: province, label: `${name} · 0`, name });
  }
  const picked = provinces.find((row) => row.value === province);
  // The list of where they come from counts places held; a province whose
  // people were all declined is left out of it, though its chip stays.
  const coming = data.by_province.filter((row) => row.count > 0);
  const canDecide = tools.decide && data.can_approve;

  return (
    <View className="flex-1 bg-surf-base">
      <BackHeader title={data.title} onBack={back} />

      <ScrollView
        showsVerticalScrollIndicator={false}
        keyboardShouldPersistTaps="handled"
        contentContainerStyle={{ gap: 16, paddingHorizontal: 20, paddingTop: 8, paddingBottom: 32 }}
        refreshControl={
          <RefreshControl refreshing={event.isRefetching || people.isRefetching} onRefresh={refresh} />
        }
      >
        <Text className="font-ui text-[14px] leading-5 text-ink-2">
          {[dayLabel(new Date(data.start_datetime)), data.venue].filter(Boolean).join(' · ')}
          {data.max_attendees ? ` · room for ${data.max_attendees}` : ''}
        </Text>

        <Text className="font-ui text-[13px] leading-4 text-ink-3">
          {data.whole_event
            ? 'You see everyone for this event: every province, and every guest.'
            : 'You see the people from your own part of the church.'}
        </Text>

        {/* Places left is an event-wide figure: only for those who see everyone. */}
        <Totals totals={data.totals} capacity={data.whole_event ? data.max_attendees : null} />

        {coming.length > 0 && (
          <>
            <SectionTitle>Where they come from</SectionTitle>
            <View className="w-full rounded-2xl bg-surf-raised px-4 py-1" style={ELEVATION.card}>
              {coming.map((row, i) => (
                <View
                  key={row.province || i}
                  className={`flex-row items-center gap-3 py-3 ${i ? 'border-t border-line' : ''}`}
                >
                  <Text numberOfLines={1} className="flex-1 font-ui-md text-[15px] leading-5 text-ink-1">
                    {row.name}
                  </Text>
                  {row.awaiting > 0 && (
                    <Text className="font-ui text-[13px] leading-4 text-feedback-caution">
                      {row.awaiting} to confirm
                    </Text>
                  )}
                  <Text className="w-10 text-right font-ui-b text-[16px] leading-6 text-ink-1">
                    {row.count}
                  </Text>
                </View>
              ))}
            </View>
          </>
        )}

        <SectionTitle>People</SectionTitle>
        <SearchField label="Search by name, phone, parish or ticket" value={search} onChange={setSearch} />
        <ChipRow options={FILTERS} value={show} onChange={setShow} />
        {/* Only for someone who sees more than one province (a coordinator sees
            their own), and always while one is picked, so it can be cleared. */}
        {(provinces.length > 1 || !!province) && (
          <ChipRow
            options={[{ value: '', label: 'All provinces' }, ...provinces]}
            value={province}
            onChange={setProvince}
          />
        )}

        {failed && !paying && !declining && (
          <Text accessibilityLiveRegion="polite" className="font-ui-md text-[14px] leading-5 text-feedback-error">
            {failed}
          </Text>
        )}

        {people.isPending ? (
          <>
            <Skeleton height={112} />
            <Skeleton height={112} />
          </>
        ) : people.isError && !people.data ? (
          <EmptyState
            drawing="sitting"
            message="We couldn’t load the list. Check your connection, then try again."
            actionLabel="Try again"
            onAction={() => people.refetch()}
          />
        ) : list.length === 0 ? (
          <EmptyState
            drawing="plant"
            message={
              query
                ? `Nobody here matches “${query.trim()}”.`
                : show === 'awaiting'
                  ? picked
                    ? `No applications from ${picked.name} are waiting.`
                    : 'No applications are waiting. You are all caught up.'
                  : picked
                    ? `Nobody from ${picked.name} here.`
                    : 'Nobody here yet.'
            }
          />
        ) : (
          list.map((person) => (
            <PersonCard
              key={person.id}
              person={person}
              canDecide={canDecide && person.can_decide}
              canTakeCash={canDecide && person.can_take_cash}
              canCheckIn={tools.checkIn && data.can_check_in && person.can_check_in}
              busy={decide.isPending && decide.variables?.id === person.id}
              onApprove={() => act(person, 'approve')}
              onCheckIn={() => act(person, 'checkin')}
              canTakeGroupCash={!!person.can_take_group_cash}
              onCash={() => {
                setFailed(null);
                setForGroup(false);
                setAmount(person.amount_due ? String(Number(person.amount_due)) : '');
                setPaying(person);
              }}
              onGroupCash={() => {
                setFailed(null);
                setForGroup(true);
                setAmount(person.group_balance ? String(Number(person.group_balance)) : '');
                setPaying(person);
              }}
              onDecline={() => {
                setFailed(null);
                setReason('');
                setDeclining(person);
              }}
            />
          ))
        )}
      </ScrollView>

      <Sheet visible={!!paying} onClose={() => setPaying(null)}>
        <View className="w-full gap-3 pb-2 pt-2">
          <Text accessibilityRole="header" className="font-ui-b text-[20px] leading-7 text-ink-1">
            {forGroup ? `Group ${paying?.batch_reference} paid in cash` : `${paying?.attendee_name} paid in cash`}
          </Text>
          <Text className="font-ui text-[14px] leading-5 text-ink-2">
            {forGroup
              ? `This records the money for the coordinator’s whole group and confirms every seat in it. `
              : paying?.approval_status === 'awaiting'
                ? 'This confirms their application and records the payment. '
                : 'This records the payment and confirms their place. '}
            It does not check anyone in: do that when they come through.
          </Text>
          {!!failed && (
            <Text accessibilityLiveRegion="polite" className="font-ui-md text-[14px] leading-5 text-feedback-error">
              {failed}
            </Text>
          )}
          <TextField
            label="Amount received (₦)"
            value={amount}
            onChange={setAmount}
            keyboardType="numeric"
          />
          <Button
            label="Record payment and confirm"
            onPress={confirmCash}
            loading={decide.isPending}
            className="w-full"
          />
          <Button label="Cancel" variant="tertiary" onPress={() => setPaying(null)} className="w-full" />
        </View>
      </Sheet>

      <Sheet visible={!!declining} onClose={() => setDeclining(null)}>
        <View className="w-full gap-3 pb-2 pt-2">
          <Text accessibilityRole="header" className="font-ui-b text-[20px] leading-7 text-ink-1">
            Decline {declining?.attendee_name}?
          </Text>
          <Text className="font-ui text-[14px] leading-5 text-ink-2">
            Their place is given back, and we tell them. Say why, so they know what to do.
          </Text>
          {!!failed && (
            <Text accessibilityLiveRegion="polite" className="font-ui-md text-[14px] leading-5 text-feedback-error">
              {failed}
            </Text>
          )}
          <TextField
            label="Reason (optional)"
            value={reason}
            onChange={setReason}
            multiline
            placeholder="For example: not a member of our province"
          />
          <Button
            label="Decline application"
            variant="danger"
            onPress={confirmDecline}
            loading={decide.isPending}
            className="w-full"
          />
          <Button label="Keep it" variant="tertiary" onPress={() => setDeclining(null)} className="w-full" />
        </View>
      </Sheet>
    </View>
  );
}

function Totals({ totals, capacity }: { totals: DeskTotals; capacity: number | null }) {
  const tiles = [
    { value: totals.holding_a_place, label: 'Coming', pop: 'bg-pop-lime' },
    { value: totals.awaiting, label: 'To confirm', pop: totals.awaiting ? 'bg-pop-amber' : '' },
    { value: totals.confirmed, label: 'Confirmed', pop: '' },
    { value: totals.paid, label: 'Paid', pop: '' },
    { value: totals.guests, label: 'Guests', pop: '' },
    { value: totals.checked_in, label: 'Checked in', pop: '' },
  ];
  return (
    <View className="gap-2">
      <View className="flex-row flex-wrap gap-2">
        {tiles.map((tile) => (
          <View
            key={tile.label}
            className={`rounded-xl px-3 py-2 ${tile.pop || 'bg-surf-sunken'}`}
            style={{ width: '31%', flexGrow: 1 }}
          >
            <Text
              className={`font-ui-xb text-[20px] leading-7 ${tile.pop ? 'text-pop-on' : 'text-ink-1'}`}
            >
              {tile.value}
            </Text>
            <Text
              numberOfLines={1}
              className={`font-ui-md text-[12px] leading-4 ${tile.pop ? 'text-pop-on' : 'text-ink-2'}`}
            >
              {tile.label}
            </Text>
          </View>
        ))}
      </View>
      <Text className="font-ui text-[13px] leading-4 text-ink-3">
        {totals.male} {totals.male === 1 ? 'boy' : 'boys'} · {totals.female}{' '}
        {totals.female === 1 ? 'girl' : 'girls'} · {totals.applied} applied in the app
        {totals.groups ? ` · ${totals.groups} in coordinators’ groups` : ''}
        {totals.declined ? ` · ${totals.declined} declined` : ''}
        {capacity ? ` · ${Math.max(capacity - totals.holding_a_place, 0)} places left` : ''}
      </Text>
    </View>
  );
}

function PersonCard({
  person,
  canDecide,
  canTakeCash,
  canTakeGroupCash,
  canCheckIn,
  busy,
  onApprove,
  onDecline,
  onCash,
  onGroupCash,
  onCheckIn,
}: {
  person: DeskRegistration;
  canDecide: boolean;
  canTakeCash: boolean;
  canTakeGroupCash: boolean;
  onGroupCash: () => void;
  canCheckIn: boolean;
  busy: boolean;
  onApprove: () => void;
  onDecline: () => void;
  onCash: () => void;
  onCheckIn: () => void;
}) {
  const owes = formatNaira(person.amount_due);
  const groupOwes = formatNaira(person.group_balance ?? null);
  // A child usually has no phone: call the parent named on the seat instead.
  const phone = person.attendee_phone || person.guardian_phone || '';
  const phoneLabel = person.attendee_phone ? 'Call' : 'Call parent';
  const where = person.is_guest
    ? `Guest · ${person.guest_church || person.attendee_parish}`
    : [person.attendee_parish, person.node_name].filter(Boolean).join(' · ');
  const about = [
    person.attendee_gender === 'male' ? 'Boy' : person.attendee_gender === 'female' ? 'Girl' : '',
    person.attendee_age ? `${person.attendee_age}` : '',
    person.batch_reference ? `Group ${person.batch_reference}` : '',
    person.registration_id,
  ]
    .filter(Boolean)
    .join(' · ');

  return (
    <View className="w-full gap-3 rounded-2xl bg-surf-raised p-4" style={ELEVATION.card}>
      <View className="flex-row items-center gap-3">
        <Avatar name={person.attendee_name} size={40} />
        <View className="min-w-0 flex-1">
          <Text numberOfLines={1} className="font-ui-sb text-[16px] leading-6 text-ink-1">
            {person.attendee_name}
          </Text>
          <Text numberOfLines={2} className="font-ui text-[14px] leading-5 text-ink-2">
            {where || 'No parish given'}
          </Text>
        </View>
      </View>
      <Text className="font-ui text-[13px] leading-4 text-ink-3">{about}</Text>
      <View className="flex-row flex-wrap items-center gap-2">
        <StatusChip {...standing(person)} />
        {!!person.tribe && (
          <View className="rounded-full px-2.5 py-1" style={{ backgroundColor: person.tribe.colour }}>
            <Text
              className="font-ui-b text-[12px] leading-4"
              style={{ color: inkOn(person.tribe.colour, person.tribe.ink) }}
            >
              {person.tribe.name}
            </Text>
          </View>
        )}
        {!!phone && (
          <Text
            accessibilityRole="link"
            onPress={() => Linking.openURL(`tel:${phone.replace(/[^\d+]/g, '')}`).catch(() => {})}
            className="font-ui-sb text-[13px] leading-4 text-ink-1 underline"
          >
            {phoneLabel} {phone}
          </Text>
        )}
      </View>
      {canDecide && (
        <View className="flex-row gap-2">
          <Button label="Confirm application" onPress={onApprove} loading={busy} className="flex-1" />
          <Button label="Decline" variant="secondary" onPress={onDecline} disabled={busy} className="flex-1" />
        </View>
      )}
      {canTakeCash && (
        <Button
          label={owes ? `Paid ${owes} in cash` : 'Paid in cash'}
          variant="secondary"
          onPress={onCash}
          disabled={busy}
          className="w-full"
        />
      )}
      {canTakeGroupCash && (
        <Button
          label={
            groupOwes
              ? `Group ${person.batch_reference} paid ${groupOwes} in cash`
              : `Group ${person.batch_reference} paid in cash`
          }
          variant="secondary"
          onPress={onGroupCash}
          disabled={busy}
          className="w-full"
        />
      )}
      {canCheckIn && (
        <Button label="Check in" variant="secondary" onPress={onCheckIn} loading={busy} className="w-full" />
      )}
    </View>
  );
}
