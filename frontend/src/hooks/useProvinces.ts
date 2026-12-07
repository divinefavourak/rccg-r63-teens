/**
 * Provinces, from the church tree.
 *
 * `province` on accounts, teen profiles and registrations holds a province's
 * *name*, and the list to pick from is every province in the tree, in every
 * region (`GET /hierarchy/public/children/?type=province`). It used to be a
 * fixed list of seven Lagos slugs, which is why `provinceName` still reads one.
 */
import { useEffect, useMemo, useState } from 'react';
import api from '../api/axios';

export interface ProvinceOption {
  value: string;
  label: string;
}

const LEGACY_PROVINCE_LABELS: Record<string, string> = {
  lagos_province_9: 'Lagos Province 9',
  lagos_province_28: 'Lagos Province 28',
  lagos_province_69: 'Lagos Province 69',
  lagos_province_84: 'Lagos Province 84',
  lagos_province_86: 'Lagos Province 86',
  lagos_province_104: 'Lagos Province 104',
  regional_hq: 'Regional Headquarter',
};

/** A stored province value as a name; an old slug reads as the name it meant. */
export function provinceName(value: string | null | undefined): string {
  const v = (value ?? '').trim();
  return LEGACY_PROVINCE_LABELS[v] ?? v;
}

// One request per page load, however many forms ask.
let pending: Promise<string[]> | null = null;

function loadProvinces(): Promise<string[]> {
  pending ??= api
    .get<{ results: { name: string }[] }>('/hierarchy/public/children/', {
      params: { type: 'province' },
    })
    .then((res) => res.data.results.map((row) => row.name))
    .catch((err) => {
      pending = null; // let the next form try again
      throw err;
    });
  return pending;
}

/**
 * Every province, as `<option>`s. `current` stays a choice even when the tree
 * does not list it (an old value, or the list still loading), so editing a form
 * never silently blanks what was saved.
 */
export function useProvinces(current?: string | null): ProvinceOption[] {
  const [names, setNames] = useState<string[]>([]);

  useEffect(() => {
    let live = true;
    loadProvinces()
      .then((list) => live && setNames(list))
      .catch(() => live && setNames([]));
    return () => {
      live = false;
    };
  }, []);

  return useMemo(() => {
    const options = names.map((name) => ({ value: name, label: name }));
    const saved = provinceName(current);
    if (saved && !options.some((o) => o.value.toLowerCase() === saved.toLowerCase())) {
      options.unshift({ value: saved, label: saved });
    }
    return options;
  }, [names, current]);
}
