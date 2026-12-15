import { useCan, useIdentity } from '../api/queries';
import { PERM } from '../api/types';
import { useAuth } from './auth';

/**
 * Which teacher tools this person has.
 *
 * Each tool hangs off one permission and nothing else. A Teacher holds the
 * first three, a parish leader the same, a content editor only the last; none
 * of that is spelled out here, because roles are rows an admin can edit and a
 * role's name says nothing about what it can do (05-navigation.md). A tool the
 * person cannot use is not drawn at all: missing, never locked.
 */
export interface TeacherTools {
  /** False until permissions have loaded, so nothing flashes "not for you". */
  ready: boolean;
  /** At least one tool, so the entry on Me is worth showing. */
  any: boolean;
  /** This week's manual, with the teacher's notes. */
  lesson: boolean;
  /** The class list and each teen's read-only page. */
  roster: boolean;
  /** Checking people in at the door. */
  checkIn: boolean;
  /** The queue of devotionals waiting to be published. */
  review: boolean;
  /** Registering groups for an event, and paying for them. */
  groups: boolean;
  /**
   * Everyone in their part of the church, not only the teens in a class.
   * Shown in place of My class for whoever has it (a coordinator), so the
   * nav keeps to five places.
   */
  people: boolean;
  /** Which roles each person holds. */
  seeRoles: boolean;
  /** Correcting someone's name and contact, or switching an account off. */
  editPeople: boolean;
  /** Giving someone a role, such as Teacher, or taking it away. */
  assignRoles: boolean;
  /** Moving someone to another province, zone, area or parish. */
  movePeople: boolean;
  /**
   * The registration desk: who registered or applied for an event, with the
   * totals. The registration department has it, and so do coordinators, for
   * their own people.
   */
  desk: boolean;
  /** Confirming or declining applications at the desk. */
  decide: boolean;
}

export function useTeacherTools(): TeacherTools {
  const { isGuest } = useAuth();
  const identity = useIdentity(!isGuest);

  const lesson = useCan(PERM.contentView, !isGuest);
  const roster = useCan(PERM.profilesView, !isGuest);
  const checkIn = useCan(PERM.eventsCheckin, !isGuest);
  const review = useCan(PERM.contentManage, !isGuest);
  const groups = useCan(PERM.eventsManage, !isGuest);
  const people = useCan(PERM.membershipsView, !isGuest);
  const seeRoles = useCan(PERM.rolesView, !isGuest);
  const editPeople = useCan(PERM.usersManage, !isGuest);
  const assignRoles = useCan(PERM.rolesAssign, !isGuest);
  const movePeople = useCan(PERM.membershipsManage, !isGuest);
  const desk = useCan(PERM.registrationsView, !isGuest);
  const decide = useCan(PERM.registrationsApprove, !isGuest);

  return {
    ready: isGuest || !identity.isPending,
    any: lesson || roster || checkIn || review || groups || people || desk,
    lesson,
    roster,
    checkIn,
    review,
    groups,
    people,
    seeRoles,
    editPeople,
    assignRoles,
    movePeople,
    desk,
    decide,
  };
}
