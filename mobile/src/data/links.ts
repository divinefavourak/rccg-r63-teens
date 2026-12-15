import type { Href } from 'expo-router';

/**
 * Where a notification leads.
 *
 * The server writes its links as web paths (`/events/<id>`), which are shared
 * with the website. The app's routes are named differently, so they are
 * translated here; anything unrecognised opens nothing rather than a dead page.
 *
 * Shared by the inbox (a row was tapped) and by push (the banner was tapped),
 * so the two can never disagree about where the same message goes.
 */
export function routeFor(link: string | null | undefined): Href | null {
  if (!link) return null;

  const ticket = /^\/events\/[^/]+\/ticket\/([^/]+)\/?$/.exec(link);
  if (ticket) return { pathname: '/ticket/[id]', params: { id: ticket[1] } };

  const event = /^\/events\/([^/]+)\/?$/.exec(link);
  if (event) return { pathname: '/event/[id]', params: { id: event[1] } };

  const person = /^\/console\/people\/([^/]+)\/?$/.exec(link);
  if (person) return { pathname: '/console/people/[id]', params: { id: person[1] } };
  if (link.startsWith('/console/people')) return '/console/people';

  const group = /^\/console\/groups\/([^/]+)\/?$/.exec(link);
  if (group) return { pathname: '/console/groups/[id]', params: { id: group[1] } };
  if (link.startsWith('/console/groups')) return '/console/groups';

  const desk = /^\/console\/desk\/([^/?]+)/.exec(link);
  if (desk) return { pathname: '/console/desk/[id]', params: { id: desk[1] } };
  if (link.startsWith('/console/desk')) return '/console/desk';

  if (link.startsWith('/settings/notifications')) return '/settings/notifications';
  if (link.startsWith('/settings')) return '/settings';
  if (link.startsWith('/notifications')) return '/notifications';
  if (link.startsWith('/bible')) return '/bible';
  if (link.startsWith('/library')) return '/library';
  if (link.startsWith('/devotional')) return '/devotional';
  if (link === '/' || link.startsWith('/today')) return '/';
  return null;
}
