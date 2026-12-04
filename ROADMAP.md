# Roadmap

What is known to be missing or wrong, and what might come next. Nothing here has a date.
If you want something on this list, or something that isn't, open an issue.

## Known issues

- **Several renames in quick succession can lose a light.** Layers follows a renamed light,
  but each rename reloads it, and a rename that arrives during that reload is missed.
  Swapping two lights' ids through a temporary one (three renames within a second or so)
  can drop one light from **Configure → Lamps** and list another twice. Rename one at a
  time and give each a few seconds; afterwards, check **Configure → Lamps** and pick the
  light again if it is missing.
- **A light switched on within seconds of a layer being cleared on it** can miss the
  values of a follow layer underneath and keep its own last colour for a while (about a
  minute in the case seen).
- **Setting a layer again after a person took the light back** doesn't re-apply it
  ([#1](https://github.com/lukab-dev/ha-layers/issues/1)). That is the take-back rule
  doing what it says, but it surprises. To re-apply on purpose, clear the layer and set
  it again. Whether `layers.set` should get an option for this is open.

## Next

- **Setting up in the panel.** The panel only shows for now. Next: choosing lamps and
  their manual-change policy there, with the same rules and check step as **Configure**,
  and clearing a layer or syncing a lamp from its details.
- **A log in the panel**: who took a lamp back and when, what was dropped, and why a
  lamp did what it did, from what Layers already records for diagnostics.
- **The panel in other languages.** Its text is English only.
- **More ready-made automations (blueprints)**, using the priority levels: a motion light
  that leaves a lamp alone after someone changes it by hand, a night light, an alert
  flash, lights off when everyone has left. The panel would link to them.
- **"Set by" without an owner**: name the automation or script that set a layer from
  Home Assistant's own context, so the panel shows it without `owner:`. Needs checking
  that the context reliably leads back to the automation.
- **Area and label targets** on `layers.*`. The code accepts them already; they need tests
  and documentation.
- **Waiting lamps as a repair.** A lamp that turns up later in an area or label you chose
  waits until you save **Configure → Lamps** again; the options say so, but only when you
  open them. A repair could offer to add it.
- **Rooms**: an area as a unit of its own, with its policy, its own Apply switch, and one
  command to the room's group (a Hue room, a Zigbee group) when every lamp in it is due
  the same thing.
- **Manual-change behaviour by source**: choose what happens separately for a wall switch,
  the app, voice and other automations.
- **A "never brighten" cap for `adjust` layers**, so a dim layer can't make a light
  brighter than it already is.
- **A late retry for scenes that don't go through Layers.** `layers.set_base` checks that a
  scene arrived. A plain `scene.turn_on`, or an automation's own change, is only watched: if
  a bridge reverts a light shortly afterwards (some Hue bridges do, up to ~40 s later),
  Layers reads that as a change at the device and takes it as the new base. Planned: one
  late retry when a light reverts with no context shortly after a change Layers can
  attribute, and `diverged: delivery` if that fails too. Afterwards the README will advise
  against wrapping managed lights in a retry integration: two things retrying against each
  other fight.

## Thermostats: open questions

Climate entities are managed since this pre-release. What is still open:

- **Two setpoints.** Thermostats in `heat_cool` with `target_temp_low`/`target_temp_high`
  only get their mode and preset; a range layer needs its own answer for `adjust`.
- **Fan, swing, humidity** are not layered.
- **A thermostat that changes itself** (the vendor's open-window detection, its own
  schedule) looks like a person and gets a manual layer. Telling those apart would need
  a per-device source, like the lamps' **reassert** list.
- **The manual layer is always on.** A thermostat has no "take it back" or "keep the
  layers" choice yet, and one manual priority and timeout cover every thermostat.
- **A person inside the report-back window.** Someone turning the dial in the first
  seconds after Layers' own command, before the thermostat has shown it, is sent over
  once (the same price lamps pay, for the same reason).
- **An expiry that ends a manual "off".** The safety rule keeps the heating off when a
  person's off runs out; only the next `layers.*` call, or `layers.sync`, turns it back
  on. Whether a person's own hold should be allowed to end in heating is open.

## Later: more domains

The same model fits other things that several automations fight over:

- **Covers**: position and tilt. Locked layers would fit wind and rain protection.
- **Fans**: on/off, speed, preset.

Each new domain needs its own answers before it can be built, as climate did:

- **What a layer holds**, and what `adjust` means for it.
- **The expiry safety rule.** For lights, a timer running out never lights a dark room;
  for thermostats, it never switches the heating on. For covers, never open a blind?
- **Telling a person from a slow device.** Covers take a long time to move. A late report
  must not look like someone changing it by hand.
- **Checking a command arrived**, when the device reports slowly or rounds values.

Tell us in an issue which domain you'd use.
