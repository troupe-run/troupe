---
title: Route decisions to the right person
description: Sending decisions to owners.
status: written
prerelease: true
---

This page will show how to make sure each decision reaches the person who owns it. Gates are built, and each sends
its cue to the role its approvers name: `director` by default, or a role you declare, such as `qa`. A question goes
to any role the theatre declares. Roles and the people who hold them can be declared, and someone who doesn't hold a
role answers for it only with `--override`, but routing a decision to the person who owns it isn't built yet. This
is what's decided about routing.

## Decisions go to a role

- **Every decision is addressed to a role,** never to "the human" or a particular person. A
  [gate](../the-company/gates-and-decisions.md) raises a cue to its role, and so does an
  [escalation](../the-company/escalation.md) that can't resolve itself.
- **Whoever holds the role picks it up,** a person or an agent. So when someone else takes a role over, decisions
  follow them, and your process doesn't change. You route a decision by saying who holds its role.
- **Notifications and the UI's inbox show cues,** and the [house](../the-company/the-house.md) raises them whether
  or not anyone's at a terminal.
- **The answer is recorded with its lineage:** who answered, in which role, and whether they held it.
- **Anyone may answer in a holder's place, by saying so.** `troupe answer`, `troupe approve` and `troupe reject` for
  a role you don't hold take `--override`, and the answer is recorded as an override
  ([Configure roles and people](configure-roles.md#answer-for-a-role-you-dont-hold)). Roles route work and record who
  acted; they don't keep anyone out.

## Not decided yet

- How a request reaches someone working on another computer, and how their answer comes back
  ([#12](https://github.com/troupe-run/troupe/issues/12)).
- Which channels notify each role. The leaning is a notification port with channels per role, but it isn't decided
  ([#12](https://github.com/troupe-run/troupe/issues/12)).
