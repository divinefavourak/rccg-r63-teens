/**
 * Registration desk.
 *
 * For the registration department and the coordinators: everyone who
 * registered or applied for an event in their part of the church, the totals,
 * and the applications waiting to be confirmed (`events/desk_views.py`). The
 * same desk the app has in its teacher tools, with room for a table and the
 * spreadsheet download.
 *
 * Who sees whom is the server's: the department sees the region, a province
 * coordinator their own people. Someone who sees more than one province can
 * narrow the list (and the spreadsheet) to one at a time. Who may confirm each row comes back on the row
 * (`can_decide`), so this screen never works it out.
 */
import { useEffect, useMemo, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Check, Download, X } from 'lucide-react';
import api from '../../api/axios';
import ScreenShell from '../../components/console/ScreenShell';
import {
  AlertBanner,
  Badge,
  Btn,
  Card,
  CardHeader,
  EmptyState,
  ErrorState,
  MetricTile,
  Modal,
  Pager,
  SearchField,
  Table,
  TableSkeleton,
  Tabs,
  Td,
  Th,
} from '../../components/console/primitives';
import { useConsolePage } from '../../hooks/useConsoleList';
import { useDebounced } from '../../hooks/useDebounced';
import { save } from './exportRegistrations';
import { TribeChip, TribesPanel, type TribeBrief } from './TribesPanel';

interface Totals {
  total: number;
  holding_a_place: number;
  applied: number;
  awaiting: number;
  approved: number;
  declined: number;
  confirmed: number;
  paid: number;
  guests: number;
  checked_in: number;
  male: number;
  female: number;
  groups: number;
}

interface DeskEvent {
  id: string;
  title: string;
  start_datetime: string;
  venue: string;
  max_attendees: number | null;
  applications_enabled: boolean;
  totals: Totals;
}

interface DeskEventDetail extends DeskEvent {
  by_province: { province: string; name: string; count: number; awaiting: number }[];
  can_approve: boolean;
  can_check_in: boolean;
  whole_event: boolean;
}

interface Person {
  id: string;
  /** The event the row belongs to: rows of the last event stay on screen while the next loads. */
  event: string;
  registration_id: string;
  /** Their tribe at the event, in its colour; null until they have one. */
  tribe: TribeBrief | null;
  attendee_name: string;
  attendee_phone: string;
  attendee_gender: string;
  attendee_age: number | null;
  attendee_parish: string;
  node_name: string | null;
  is_guest: boolean;
  guest_church: string;
  approval_status: 'not_needed' | 'awaiting' | 'approved' | 'declined';
  status: string;
  payment_status: string;
  batch_reference: string | null;
  created_at: string;
  amount_due: string | null;
  can_decide: boolean;
  can_take_cash: boolean;
  // A coordinator's group seat: what the group still owes, and whether this
  // user (the registration department) may take it in cash for every seat.
  group_balance?: string | null;
  can_take_group_cash?: boolean;
  guardian_phone?: string;
  can_check_in: boolean;
}

type Show = 'awaiting' | 'coming' | 'confirmed' | 'owing' | 'checked_in' | 'guests' | 'declined' | '';
type Action = 'approve' | 'decline' | 'cash' | 'group_cash' | 'checkin';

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

const naira = (value: string | null) =>
  value ? `₦${Number(value).toLocaleString('en-NG', { maximumFractionDigits: 0 })}` : '';

const PAGE_SIZE = 20;

const day = (iso: string) =>
  new Date(iso).toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' });

function standing(p: Person): { label: string; tone: 'caution' | 'success' | 'neutral' | 'danger' } {
  if (p.approval_status === 'declined') return { label: 'Declined', tone: 'danger' };
  if (p.status === 'cancelled') return { label: 'Cancelled', tone: 'neutral' };
  if (p.status === 'checked_in' || p.status === 'attended') return { label: 'Checked in', tone: 'success' };
  if (p.status === 'waitlisted') return { label: 'Waiting list', tone: 'caution' };
  if (p.approval_status === 'awaiting') return { label: 'To confirm', tone: 'caution' };
  if (p.status === 'confirmed') return { label: 'Confirmed · not in yet', tone: 'success' };
  if (p.payment_status === 'pending') return { label: 'Not paid yet', tone: 'caution' };
  return { label: 'Registered', tone: 'neutral' };
}

function errorText(error: unknown): string {
  const detail = (error as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
  return detail || 'That did not go through. Try again.';
}

export const Registrations = () => {
  const queryClient = useQueryClient();
  const events = useQuery({
    queryKey: ['desk', 'events'],
    queryFn: async () => (await api.get<DeskEvent[]>('/events/desk/events/')).data,
  });

  const [eventId, setEventId] = useState('');
  useEffect(() => {
    if (!eventId && events.data?.length) setEventId(events.data[0].id);
  }, [eventId, events.data]);

  const detail = useQuery({
    queryKey: ['desk', 'event', eventId],
    queryFn: async () => (await api.get<DeskEventDetail>(`/events/desk/events/${eventId}/`)).data,
    enabled: Boolean(eventId),
  });

  const [show, setShow] = useState<Show>('awaiting');
  const [search, setSearch] = useState('');
  const query = useDebounced(search.trim());
  // One province at a time: its code from `by_province` ('guest' for guests,
  // 'none' for "Not given"), or '' for every province.
  const [province, setProvince] = useState('');
  useEffect(() => setProvince(''), [eventId]);
  // Each province's name as last seen, for a picked one that has emptied.
  const names = useRef(new Map<string, string>());
  const [page, setPage] = useState(1);
  useEffect(() => setPage(1), [eventId, show, query, province]);

  const params = useMemo(
    () => ({
      event: eventId,
      show: show || undefined,
      search: query || undefined,
      province: province || undefined,
      page,
    }),
    [eventId, show, query, province, page],
  );
  // The list as it is now, for a decision that finishes after the desk has
  // moved on to another province, tab, search or page.
  const current = useRef(params);
  current.current = params;
  const people = useConsolePage<Person>('/events/desk/registrations/', {
    enabled: Boolean(eventId),
    params,
    errorMessage: 'Could not load the people for this event.',
  });

  const [busy, setBusy] = useState<string | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [declining, setDeclining] = useState<Person | null>(null);
  const [reason, setReason] = useState('');
  const [paying, setPaying] = useState<Person | null>(null);
  // The same dialog takes one person's money or a coordinator's whole group's.
  const [forGroup, setForGroup] = useState(false);
  const [amount, setAmount] = useState('');
  const [exporting, setExporting] = useState(false);

  const refresh = () => {
    people.reload();
    queryClient.invalidateQueries({ queryKey: ['desk'] });
  };

  // Three separate steps: confirm the application, take cash paid at the
  // venue, check them in. Confirming never checks anyone in.
  const decide = async (person: Person, action: Action, why = '') => {
    setBusy(person.id);
    setFailure(null);
    const base = `/events/desk/registrations/${person.id}/`;
    try {
      if (action === 'decline') await api.post(`${base}decline/`, { reason: why });
      else if (action === 'checkin') await api.post(`${base}checkin/`, {});
      else if (action === 'group_cash') await api.post(`${base}group-cash/`, why ? { amount: why } : {});
      else if (action === 'cash')
        await api.post(`${base}approve/`, { paid_cash: true, ...(why ? { amount: why } : {}) });
      else await api.post(`${base}approve/`, {});
      setDeclining(null);
      setPaying(null);
      setReason('');
      // Cash for a group settles seats on every page at once, so several
      // pages can empty: start again from the first, and reload every page.
      if (action === 'group_cash') {
        setPage(1);
        refresh();
        return;
      }
      // Whether the row leaves this list depends on the filter, so ask the
      // server: if this page no longer exists, go back one rather than show
      // an error for a page that has emptied.
      if (page > 1) {
        const status = await api
          .get('/events/desk/registrations/', { params })
          .then(() => 200)
          .catch((e: { response?: { status?: number } }) => e.response?.status ?? 0);
        // Only if the desk is still on that list: stepping back on the list
        // it has since moved to would skip, or ask for, the wrong page.
        if (status === 404 && current.current === params) {
          setPage(page - 1);
          refresh();
          return;
        }
      }
      refresh();
    } catch (error) {
      setFailure(errorText(error));
    } finally {
      setBusy(null);
    }
  };

  const download = async () => {
    if (!eventId) return;
    setExporting(true);
    setFailure(null);
    try {
      const { data } = await api.get('/events/desk/registrations/export/', {
        params: {
          event: eventId,
          show: show || undefined,
          search: query || undefined,
          province: province || undefined,
        },
        responseType: 'blob',
      });
      const title = [detail.data?.title ?? 'event', picked?.name].filter(Boolean).join(' ');
      save(data as Blob, `${title.toLowerCase().replace(/[^a-z0-9]+/g, '-')}-registrations.csv`);
    } catch {
      setFailure("We couldn't make the spreadsheet. Try again.");
    } finally {
      setExporting(false);
    }
  };

  // Rows from the event chosen before stay on screen while the new one loads:
  // never show them, or let anyone act on them, under the new event's name.
  // The same for a new province, tab or search: the old rows are kept only
  // while the next page of the same list loads.
  const filters = JSON.stringify([eventId, show, query, province]);
  const shown = useRef(filters);
  // Only once the new list has arrived: a failed request has no rows of its
  // own, and a retry would bring the old ones back.
  if (!people.isPlaceholderData && !people.isLoading && !people.error) shown.current = filters;
  const stale = people.items.some((p) => p.event !== eventId) || shown.current !== filters;
  const rows = stale ? [] : people.items;
  const modalOpen = Boolean(paying || declining);

  const t = detail.data?.totals;

  // The province rows, each with the code the list filters by.
  const provinces = (detail.data?.by_province ?? []).map((row) => ({
    ...row,
    code: row.province || 'none',
  }));
  provinces.forEach((row) => names.current.set(row.code, row.name));
  // Every province with anyone in it has a row, even with nobody coming. If a
  // picked one is missing all the same (its last registration was removed),
  // keep it as a pill at 0 so the filter stays visible and can be cleared.
  if (province && !provinces.some((row) => row.code === province)) {
    provinces.push({
      province,
      code: province,
      name: names.current.get(province) ?? province,
      count: 0,
      awaiting: 0,
    });
  }
  const picked = provinces.find((row) => row.code === province);
  // The tabs' counts are the whole event's; with one province picked, only the
  // two that province's row gives are shown, so no count says the wrong thing.
  const count = (key: 'awaiting' | 'coming', whole?: number) =>
    picked ? (key === 'awaiting' ? picked.awaiting : picked.count) : whole;
  const counted = (whole?: number) => (picked ? undefined : whole);
  const canApprove = Boolean(detail.data?.can_approve);
  const canCheckIn = Boolean(detail.data?.can_check_in);

  return (
    <ScreenShell
      title="Registration desk"
      subtitle="Everyone who registered or applied for an event, and the applications waiting to be confirmed."
      actions={
        eventId ? (
          <Btn variant="secondary" size="md" onClick={download} disabled={exporting}>
            <Download size={16} /> {exporting ? 'Preparing…' : 'Download spreadsheet'}
          </Btn>
        ) : undefined
      }
    >
      {events.isError ? (
        <ErrorState message="Could not load the events." onRetry={() => events.refetch()} />
      ) : events.isPending ? (
        <TableSkeleton rows={3} />
      ) : !events.data?.length ? (
        <Card>
          <EmptyState
            title="Nobody yet"
            message="Nobody has registered or applied for an upcoming event in your part of the church."
          />
        </Card>
      ) : (
        <>
          <div className="mb-4 flex flex-wrap gap-2">
            {events.data.map((event) => (
              <button
                key={event.id}
                type="button"
                onClick={() => setEventId(event.id)}
                className={`rounded-console-lg border-2 px-4 py-2 text-left ${
                  event.id === eventId ? 'border-console-text' : 'border-console-border'
                }`}
              >
                <span className="block text-[14px] font-semibold text-console-text">{event.title}</span>
                <span className="block text-[12px] text-console-muted">
                  {day(event.start_datetime)} · {event.totals.holding_a_place} coming
                  {event.totals.awaiting ? ` · ${event.totals.awaiting} to confirm` : ''}
                </span>
              </button>
            ))}
          </div>

          <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
            <MetricTile
              label="Coming"
              loading={detail.isPending}
              value={t?.holding_a_place}
              change={t ? `${t.male} boys · ${t.female} girls` : undefined}
              scope={detail.data?.max_attendees ? `Room for ${detail.data.max_attendees}` : undefined}
            />
            <MetricTile
              label="To confirm"
              loading={detail.isPending}
              value={t?.awaiting}
              change={t ? `${t.applied} applied in the app · ${t.declined} declined` : undefined}
            />
            <MetricTile
              label="Confirmed"
              loading={detail.isPending}
              value={t?.confirmed}
              change={t ? `${t.paid} paid · ${t.checked_in} checked in` : undefined}
            />
            <MetricTile
              label="Guests"
              loading={detail.isPending}
              value={t?.guests}
              change={t ? `${t.groups} in coordinators’ groups` : undefined}
            />
          </div>

          {provinces.length > 1 || province ? (
            <Card className="mb-4">
              <CardHeader>
                <span className="text-[14px] font-semibold text-console-text">Where they come from</span>
                <span className="text-[13px] text-console-muted">
                  Pick a province to see only its people, and download only them.
                </span>
              </CardHeader>
              <div className="px-4 pt-4">
                <Tabs<string>
                  active={province}
                  onChange={setProvince}
                  tabs={[
                    { id: '', label: 'All provinces', count: t?.holding_a_place },
                    ...provinces.map((row) => ({
                      id: row.code,
                      label: row.awaiting ? `${row.name} · ${row.awaiting} to confirm` : row.name,
                      count: row.count,
                    })),
                  ]}
                />
              </div>
            </Card>
          ) : (
            provinces.length === 1 && (
              <Card className="mb-4">
                <CardHeader>
                  <span className="text-[14px] font-semibold text-console-text">Where they come from</span>
                </CardHeader>
                <div className="flex flex-wrap gap-2 p-4">
                  {provinces.map((row) => (
                    <Badge key={row.code} tone={row.awaiting ? 'caution' : 'neutral'}>
                      {row.name}: {row.count}
                      {row.awaiting ? ` (${row.awaiting} to confirm)` : ''}
                    </Badge>
                  ))}
                </div>
              </Card>
            )
          )}

          {eventId && <TribesPanel key={eventId} eventId={eventId} onGiven={() => people.reload()} />}

          {failure && !modalOpen && (
            <AlertBanner kind="error" className="mb-4">
              {failure}
            </AlertBanner>
          )}

          <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
            <Tabs<Show>
              active={show}
              onChange={setShow}
              tabs={[
                { id: 'awaiting', label: 'To confirm', count: count('awaiting', t?.awaiting) },
                { id: 'coming', label: 'Coming', count: count('coming', t?.holding_a_place) },
                { id: 'confirmed', label: 'Confirmed', count: counted(t?.confirmed) },
                { id: 'owing', label: 'Not paid' },
                { id: 'checked_in', label: 'Checked in', count: counted(t?.checked_in) },
                { id: 'guests', label: 'Guests', count: counted(t?.guests) },
                { id: 'declined', label: 'Declined', count: counted(t?.declined) },
                { id: '', label: 'Everyone', count: counted(t?.total) },
              ]}
            />
            <SearchField
              value={search}
              onChange={setSearch}
              label="Search people"
              placeholder="Name, phone, parish or ticket"
            />
          </div>

          <Card>
            {people.error ? (
              <ErrorState message={people.error} onRetry={people.reload} />
            ) : people.isLoading || stale ? (
              <TableSkeleton rows={6} />
            ) : rows.length === 0 ? (
              <EmptyState
                message={
                  query
                    ? `Nobody here matches “${query}”.`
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
              <>
                <div className="overflow-x-auto">
                  <Table>
                    <thead>
                      <tr>
                        <Th>Name</Th>
                        <Th>From</Th>
                        <Th>Phone</Th>
                        <Th>Ticket</Th>
                        <Th>Status</Th>
                        <Th className="text-right">{canApprove || canCheckIn ? 'Actions' : ''}</Th>
                      </tr>
                    </thead>
                    <tbody>
                      {rows.map((p) => {
                        const s = standing(p);
                        return (
                          <tr key={p.id}>
                            <Td>
                              <span className="block text-[14px] font-semibold text-console-text">
                                {p.attendee_name}
                              </span>
                              {p.tribe && (
                                <span className="mt-0.5 block">
                                  <TribeChip tribe={p.tribe} />
                                </span>
                              )}
                              <span className="block text-[12px] text-console-muted">
                                {[p.attendee_gender, p.attendee_age ? `${p.attendee_age}` : '']
                                  .filter(Boolean)
                                  .join(' · ')}
                              </span>
                            </Td>
                            <Td>
                              <span className="block text-[14px] text-console-body">
                                {p.is_guest ? 'Guest' : p.attendee_parish}
                              </span>
                              <span className="block text-[12px] text-console-muted">
                                {p.is_guest ? p.guest_church || p.attendee_parish : p.node_name}
                                {p.batch_reference ? ` · group ${p.batch_reference}` : ''}
                              </span>
                            </Td>
                            <Td className="text-[14px] tabular-nums text-console-body">
                              {p.attendee_phone || (p.guardian_phone ? `Parent: ${p.guardian_phone}` : '')}
                            </Td>
                            <Td className="font-mono text-[12px] text-console-muted">{p.registration_id}</Td>
                            <Td>
                              <Badge tone={s.tone}>{s.label}</Badge>
                            </Td>
                            <Td className="text-right">
                              <span className="inline-flex flex-wrap justify-end gap-2">
                              {p.can_take_cash && (
                                <Btn
                                  variant="secondary"
                                  disabled={busy === p.id}
                                  onClick={() => {
                                    setAmount(p.amount_due ? String(Number(p.amount_due)) : '');
                                    setFailure(null);
                                    setForGroup(false);
                                    setPaying(p);
                                  }}
                                >
                                  Paid cash {naira(p.amount_due)}
                                </Btn>
                              )}
                              {p.can_take_group_cash && (
                                <Btn
                                  variant="secondary"
                                  disabled={busy === p.id}
                                  onClick={() => {
                                    setAmount(p.group_balance ? String(Number(p.group_balance)) : '');
                                    setFailure(null);
                                    setForGroup(true);
                                    setPaying(p);
                                  }}
                                >
                                  Group paid cash {naira(p.group_balance ?? null)}
                                </Btn>
                              )}
                              {canCheckIn && p.can_check_in && (
                                <Btn variant="secondary" disabled={busy === p.id} onClick={() => decide(p, 'checkin')}>
                                  Check in
                                </Btn>
                              )}
                              {p.can_decide && (
                                <span className="inline-flex gap-2">
                                  <Btn
                                    variant="go"
                                    disabled={busy === p.id}
                                    onClick={() => decide(p, 'approve')}
                                  >
                                    <Check size={14} /> Confirm application
                                  </Btn>
                                  <Btn
                                    variant="secondary"
                                    disabled={busy === p.id}
                                    onClick={() => {
                                      setReason('');
                                      setFailure(null);
                                      setDeclining(p);
                                    }}
                                  >
                                    <X size={14} /> Decline
                                  </Btn>
                                </span>
                              )}
                              </span>
                            </Td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </Table>
                </div>
                <Pager
                  page={page}
                  pageSize={PAGE_SIZE}
                  count={people.count}
                  shown={rows.length}
                  noun="people"
                  onPage={setPage}
                />
              </>
            )}
          </Card>
        </>
      )}

      {paying && (
        <Modal
          title={forGroup ? `Group ${paying.batch_reference} paid in cash` : `${paying.attendee_name} paid in cash`}
          onClose={() => setPaying(null)}
        >
          <p className="mb-3 text-[14px] leading-5 text-console-body">
            {forGroup
              ? 'This records the money for the coordinator’s whole group and confirms every seat in it. '
              : paying.approval_status === 'awaiting'
                ? 'This confirms their application and records the payment. '
                : 'This records the payment and confirms their place. '}
            It does not check anyone in: do that when they come through.
          </p>
          {failure && (
            <AlertBanner kind="error" className="mb-3">
              {failure}
            </AlertBanner>
          )}
          <label className="mb-1 block text-[13px] font-semibold text-console-text" htmlFor="cash-amount">
            Amount received (₦)
          </label>
          <input
            id="cash-amount"
            inputMode="decimal"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
            className="mb-4 w-full rounded-console-md border border-console-border bg-console-surface px-3 py-2 text-[14px] text-console-text"
          />
          <div className="flex justify-end gap-2">
            <Btn variant="ghost" size="md" onClick={() => setPaying(null)}>
              Cancel
            </Btn>
            <Btn
              variant="primary"
              size="md"
              disabled={busy === paying.id}
              onClick={() => {
                const value = cashAmount(amount);
                if (!value) {
                  setFailure('Enter the amount they paid, in naira, for example 15000.');
                  return;
                }
                decide(paying, forGroup ? 'group_cash' : 'cash', value);
              }}
            >
              Record payment and confirm
            </Btn>
          </div>
        </Modal>
      )}

      {declining && (
        <Modal title={`Decline ${declining.attendee_name}?`} onClose={() => setDeclining(null)}>
          <p className="mb-3 text-[14px] leading-5 text-console-body">
            Their place is given back, and we tell them. Say why, so they know what to do.
          </p>
          {failure && (
            <AlertBanner kind="error" className="mb-3">
              {failure}
            </AlertBanner>
          )}
          <textarea
            rows={3}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="For example: not a member of our province"
            className="mb-4 w-full rounded-console-md border border-console-border bg-console-surface px-3 py-2 text-[14px] text-console-text"
          />
          <div className="flex justify-end gap-2">
            <Btn variant="ghost" size="md" onClick={() => setDeclining(null)}>
              Keep it
            </Btn>
            <Btn
              variant="primary"
              size="md"
              disabled={busy === declining.id}
              onClick={() => decide(declining, 'decline', reason.trim())}
            >
              Decline application
            </Btn>
          </div>
        </Modal>
      )}
    </ScreenShell>
  );
};

export default Registrations;
