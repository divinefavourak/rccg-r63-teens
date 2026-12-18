/**
 * The tribes of an event, on the registration desk.
 *
 * Everyone registered for the event is put in a tribe. The registration
 * department makes the tribes, names them and gives each a colour (a random
 * one unless they choose); from then on everyone who registers gets a tribe at
 * random. "Give everyone a tribe" puts those who registered before in one,
 * and they are told by email and in the app (`events/tribes.py`).
 *
 * Others at the desk see the tribes and how many are in each.
 */
import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Plus, Shuffle, Trash2 } from 'lucide-react';
import api from '../../api/axios';
import { AlertBanner, Btn, Card, CardHeader, Modal } from '../../components/console/primitives';

export interface TribeBrief {
  id: string;
  name: string;
  colour: string;
  /** The colour to write on `colour` (`events/tribes.py` `ink`). */
  ink?: string;
}

interface Tribe extends TribeBrief {
  member_count: number;
}

interface TribesData {
  tribes: Tribe[];
  without_tribe: number;
  can_manage: boolean;
  suggested: string[];
}

/** Strong colours that read on white; a new tribe starts with one no other tribe has. */
const PALETTE = ['#C62828', '#1565C0', '#2E7D32', '#6A1B9A', '#EF6C00', '#00838F', '#AD1457', '#4E342E', '#283593', '#9E9D24'];

function randomColour(taken: string[]): string {
  const free = PALETTE.filter((c) => !taken.includes(c));
  const from = free.length ? free : PALETTE;
  return from[Math.floor(Math.random() * from.length)];
}

const INK = '#1C1916';

function luminance(hex: string): number {
  const channel = (i: number) => {
    const v = parseInt(hex.slice(i, i + 2), 16) / 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * channel(1) + 0.7152 * channel(3) + 0.0722 * channel(5);
}

/** White on a strong colour, near-black on a light one, so any tribe colour reads. */
export function inkOn(colour: string, ink?: string | null): string {
  if (ink) return ink;
  if (!/^#[0-9a-fA-F]{6}$/.test(colour)) return '#FFFFFF';
  const l = luminance(colour);
  return 1.05 / (l + 0.05) >= (l + 0.05) / (luminance(INK) + 0.05) ? '#FFFFFF' : INK;
}

function errorText(error: unknown): string {
  const data = (error as { response?: { data?: { detail?: string } } })?.response?.data;
  return data?.detail || 'That did not work. Try again.';
}

/** A tribe's name in its colour, as on the ticket and the badge. */
export const TribeChip = ({ tribe }: { tribe: TribeBrief | null | undefined }) =>
  tribe ? (
    <span
      className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[12px] font-bold"
      style={{ backgroundColor: tribe.colour, color: inkOn(tribe.colour, tribe.ink) }}
    >
      {tribe.name}
    </span>
  ) : null;

export const TribesPanel = ({ eventId, onGiven }: { eventId: string; onGiven: () => void }) => {
  const qc = useQueryClient();
  const key = ['desk-tribes', eventId];
  const tribes = useQuery({
    queryKey: key,
    queryFn: async () => (await api.get<TribesData>(`/events/desk/events/${eventId}/tribes/`)).data,
    enabled: Boolean(eventId),
  });
  const [editing, setEditing] = useState<Tribe | 'new' | null>(null);
  const [name, setName] = useState('');
  const [colour, setColour] = useState(PALETTE[0]);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [confirmGive, setConfirmGive] = useState(false);

  const data = tribes.data;
  if (!data) return null;
  const taken = data.tribes.map((t) => t.colour);
  const missingSuggested = data.suggested.filter(
    (s) => !data.tribes.some((t) => t.name.toLowerCase() === s.toLowerCase()),
  );

  const refresh = () => qc.invalidateQueries({ queryKey: key });

  const openNew = () => {
    setName('');
    setColour(randomColour(taken));
    setFailure(null);
    setEditing('new');
  };

  const openEdit = (tribe: Tribe) => {
    setName(tribe.name);
    setColour(tribe.colour);
    setFailure(null);
    setEditing(tribe);
  };

  const saveTribe = async () => {
    setBusy(true);
    setFailure(null);
    try {
      if (editing === 'new') await api.post(`/events/desk/events/${eventId}/tribes/`, { name, colour });
      else if (editing) await api.patch(`/events/desk/tribes/${editing.id}/`, { name, colour });
      setEditing(null);
      await refresh();
      onGiven();
    } catch (error) {
      setFailure(errorText(error));
    } finally {
      setBusy(false);
    }
  };

  const removeTribe = async (tribe: Tribe) => {
    setBusy(true);
    setFailure(null);
    try {
      await api.delete(`/events/desk/tribes/${tribe.id}/`);
      setEditing(null);
      await refresh();
    } catch (error) {
      setFailure(errorText(error));
    } finally {
      setBusy(false);
    }
  };

  const addSuggested = async () => {
    setBusy(true);
    setFailure(null);
    try {
      // One at a time: each takes a colour the ones before it did not.
      for (const suggestion of missingSuggested) {
        await api.post(`/events/desk/events/${eventId}/tribes/`, { name: suggestion });
      }
      await refresh();
    } catch (error) {
      setFailure(errorText(error));
      await refresh();
    } finally {
      setBusy(false);
    }
  };

  const giveTribes = async () => {
    setBusy(true);
    setFailure(null);
    try {
      const { data: result } = await api.post<TribesData & { given: number }>(
        `/events/desk/events/${eventId}/tribes/give/`,
        {},
      );
      qc.setQueryData(key, result);
      setNotice(
        result.given === 1
          ? '1 person was given a tribe. Their email and app message are on the way.'
          : `${result.given} people were given a tribe. Their emails and app messages are on the way.`,
      );
      setConfirmGive(false);
      onGiven();
    } catch (error) {
      setFailure(errorText(error));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card className="mb-4">
      <CardHeader>
        <div className="flex w-full flex-wrap items-center justify-between gap-2">
          <span className="text-[14px] font-semibold text-console-text">Tribes</span>
          {data.can_manage && (
            <span className="inline-flex flex-wrap gap-2">
              {missingSuggested.length > 0 && (
                <Btn variant="soft" disabled={busy} onClick={addSuggested}>
                  Add the Faith Tribe tribes
                </Btn>
              )}
              <Btn variant="secondary" disabled={busy} onClick={openNew}>
                <Plus size={14} /> New tribe
              </Btn>
            </span>
          )}
        </div>
      </CardHeader>
      <div className="p-4">
        {failure && !editing && !confirmGive && (
          <AlertBanner kind="error" className="mb-3">
            {failure}
          </AlertBanner>
        )}
        {notice && (
          <AlertBanner kind="success" className="mb-3">
            {notice}
          </AlertBanner>
        )}
        {data.tribes.length === 0 ? (
          <p className="text-[14px] leading-5 text-console-body">
            {data.can_manage
              ? 'This event has no tribes yet. Make them, and everyone who registers from then on gets one at random.'
              : 'This event has no tribes yet. The registration department makes them.'}
          </p>
        ) : (
          <div className="flex flex-wrap gap-2">
            {data.tribes.map((tribe) => (
              <button
                key={tribe.id}
                type="button"
                disabled={!data.can_manage}
                onClick={() => openEdit(tribe)}
                className="inline-flex items-center gap-2 rounded-full px-3 py-1.5 text-[13px] font-bold disabled:cursor-default"
                style={{ backgroundColor: tribe.colour, color: inkOn(tribe.colour, tribe.ink) }}
                title={data.can_manage ? 'Rename it or change its colour' : undefined}
              >
                {tribe.name}
                <span className="rounded-full bg-black/10 px-2 text-[12px] tabular-nums">{tribe.member_count}</span>
              </button>
            ))}
          </div>
        )}
        {data.tribes.length > 0 && data.without_tribe > 0 && (
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <span className="text-[13px] text-console-body">
              {data.without_tribe === 1
                ? '1 person registered before the tribes and has none yet.'
                : `${data.without_tribe} people registered before the tribes and have none yet.`}
            </span>
            {data.can_manage && (
              <Btn variant="primary" disabled={busy} onClick={() => setConfirmGive(true)}>
                <Shuffle size={14} /> Give them a tribe at random
              </Btn>
            )}
          </div>
        )}
      </div>

      {editing && (
        <Modal
          title={editing === 'new' ? 'New tribe' : `Edit ${editing.name}`}
          onClose={() => setEditing(null)}
          footer={
            <div className="flex w-full flex-wrap items-center justify-between gap-2">
              {editing !== 'new' ? (
                <Btn
                  variant="danger"
                  disabled={busy || editing.member_count > 0}
                  title={editing.member_count > 0 ? 'People are in it already' : undefined}
                  onClick={() => removeTribe(editing)}
                >
                  <Trash2 size={14} /> Remove
                </Btn>
              ) : (
                <span />
              )}
              <span className="inline-flex gap-2">
                <Btn variant="secondary" size="md" onClick={() => setEditing(null)}>
                  Cancel
                </Btn>
                <Btn variant="primary" size="md" disabled={busy || !name.trim()} onClick={saveTribe}>
                  {busy ? 'Saving…' : 'Save'}
                </Btn>
              </span>
            </div>
          }
        >
          {failure && (
            <AlertBanner kind="error" className="mb-3">
              {failure}
            </AlertBanner>
          )}
          <label htmlFor="tribe-name" className="mb-1 block text-[13px] font-semibold text-console-text">
            Name
          </label>
          <input
            id="tribe-name"
            value={name}
            maxLength={40}
            onChange={(e) => setName(e.target.value)}
            className="mb-4 w-full rounded-console-md border border-console-border bg-console-surface px-3 py-2 text-[14px] text-console-text"
          />
          <span className="mb-1 block text-[13px] font-semibold text-console-text">Colour</span>
          <div className="mb-3 flex flex-wrap items-center gap-2">
            {PALETTE.map((c) => (
              <button
                key={c}
                type="button"
                aria-label={`Colour ${c}`}
                onClick={() => setColour(c)}
                className={`h-8 w-8 rounded-full border-2 ${colour === c ? 'border-console-text' : 'border-transparent'}`}
                style={{ backgroundColor: c }}
              />
            ))}
            <input
              type="color"
              aria-label="Any colour"
              value={colour}
              onChange={(e) => setColour(e.target.value.toUpperCase())}
              className="h-8 w-10 cursor-pointer rounded border border-console-border bg-transparent"
            />
            <Btn variant="ghost" onClick={() => setColour(randomColour(taken))}>
              <Shuffle size={14} /> Random
            </Btn>
          </div>
          <p className="text-[13px] text-console-muted">
            How it looks:{' '}
            <span
              className="ml-1 inline-flex rounded-full px-2.5 py-0.5 text-[12px] font-bold"
              style={{ backgroundColor: colour, color: inkOn(colour) }}
            >
              {name.trim() || 'Tribe'}
            </span>
          </p>
        </Modal>
      )}

      {confirmGive && (
        <Modal
          title="Give everyone a tribe?"
          onClose={() => setConfirmGive(false)}
          footer={
            <span className="inline-flex gap-2">
              <Btn variant="secondary" size="md" onClick={() => setConfirmGive(false)}>
                Cancel
              </Btn>
              <Btn variant="primary" size="md" disabled={busy} onClick={giveTribes}>
                {busy ? 'Giving tribes…' : `Give ${data.without_tribe} a tribe`}
              </Btn>
            </span>
          }
        >
          {failure && (
            <AlertBanner kind="error" className="mb-3">
              {failure}
            </AlertBanner>
          )}
          <p className="text-[14px] leading-5 text-console-body">
            The {data.without_tribe} {data.without_tribe === 1 ? 'person' : 'people'} with no tribe are each put in
            one at random, keeping the tribes even. They get an email and a message in the app, and their tribe shows
            on their ticket straight away, confirmed or not. Nobody who already has a tribe is moved.
          </p>
        </Modal>
      )}
    </Card>
  );
};

export default TribesPanel;
