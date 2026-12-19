---
title: Route decisions to the right person
description: Sending decisions to owners.
status: written
prerelease: true
---

This page will show how to make sure each decision reaches the person who owns it. Gates are built, and each sends
its cue to `director`, which whoever runs troupe holds. A question goes to any role the theatre declares. Saying who
holds a role, which routes a decision to the person who owns it, isn't built yet. This is what's decided about routing.

## Decisions go to a role

- **Every decision is addressed to a role,** never to "the human" or a particular person. A
  [gate](../the-company/gates-and-decisions.md) raises a cue to its role, and so does an
  [escalation](../the-company/escalation.md) that can't resolve itself.
- **Whoever holds the role picks it up,** a person or an agent. So when someone else takes a role over, decisions
  follow them, and your process doesn't change. You route a decision by saying who holds its role.
- **Notifications and the UI's inbox show cues,** and the [house](../the-company/the-house.md) raises them whether
  or not anyone's at a terminal.
- **The answer is recorded with its lineage:** who answered, and in which role.

## Decided, not built yet

- **Who holds a role:** config lists each person by a handle, with the emails that are them and the roles they hold
  ([#61](https://github.com/troupe-run/troupe/issues/61), [#44](https://github.com/troupe-run/troupe/issues/44)),
  built in [#843](https://github.com/troupe-run/troupe/issues/843). Declaring the roles is built:
  [Configure roles and people](configure-roles.md).
- **Gates naming any declared role** ([#148](https://github.com/troupe-run/troupe/issues/148)), built in
  [#846](https://github.com/troupe-run/troupe/issues/846). Today every gate's cue goes to `director`, held by whoever
  runs troupe. An actor's gate is set by its `approvers`: see
  [Gates and decisions](../the-company/gates-and-decisions.md). Questions already name any declared role
  ([Escalation](../the-company/escalation.md)), and whoever runs troupe answers them.

## Not decided yet

- How a request reaches someone working on another computer, and how their answer comes back
  ([#12](https://github.com/troupe-run/troupe/issues/12)).
- Which channels notify each role. The leaning is a notification port with channels per role, but it isn't decided
  ([#12](https://github.com/troupe-run/troupe/issues/12)).
