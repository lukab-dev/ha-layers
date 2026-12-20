# Layers

**Let automations borrow a light and give it back, without snapshots.**

You're watching a film, so an automation turns the sofa lamp off. Halfway through, the
washer finishes and another automation turns the same lamp orange to tell you. You empty
the washer. What should the lamp do now?

It should go back to **off**, because the film is still on. When the film ends, it
should go back to **how you had it before**.

Home Assistant doesn't do that on its own. The usual trick is to save a scene, change
the lights, then restore the scene later. That breaks easily: the saved scene is gone
after a restart, the restore undoes whatever someone changed in the meantime, and two
automations borrowing the same lamp restore each other's leftovers.

Layers solves it by stacking. Each automation puts a **layer** on the light and removes
it when it's done. The light always shows the **top layer**, and when that one is removed
it shows the next one down, as it is **now**. Nothing is saved or restored, so nothing
can go stale.

```text
   alert (80)      washer    orange      ← the lamp shows the top layer
   activity (60)   tv        off
   ─────────────── base      on, 60 %    ← how you left it
```

**New here?** [Byte of Geek's video](https://www.youtube.com/watch?v=pA_-bRupWrQ) walks
through the install and a first doorbell automation in 12 minutes. Thanks, Simon! It
was made with 0.2, so a few things have moved on since (the RGB colour bug at 9:18 is
fixed, and there's now a panel and thermostat support), but the way Layers works is
still the same.

## What you get

- **Automations stop fighting each other.** Higher priority wins; removing a layer
  reveals the one below.
- **People always win.** If someone changes a light by hand (switch, app, voice), Layers
  keeps their setting and gets out of the way on that light.
- **Survives restarts.** Layers and their timers are stored.
- **Makes sure commands arrive.** It checks each light after sending a command, retries
  if needed, and catches up with lights that were offline.
- **A timer never lights a dark room.** When a layer runs out, it may only turn a light
  off or dim it.
- **You can see why.** The **Layers** page in the sidebar shows each light's layers, which
  one wins, how long it has left, and what happened the last time someone changed it.
- **Opt-in.** Only the lights you choose are managed, and only through Layers' own
  actions. Your other automations and scenes keep working as they are.

## Install

<!-- ha-marketplace:exclude-start -->
Search for **Layers** under **Settings → Marketplace** and install it, or open it there
straight away:

[![Open Layers in the Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=lukab-dev&repository=ha-layers&category=integration)

On Home Assistant 2026.10 or older, which has no Marketplace, copy
`custom_components/layers` into your `config/custom_components/` folder and restart Home
Assistant.
<!-- ha-marketplace:exclude-end -->

Then go to **Settings → Devices & services → Add integration → Layers** (the Marketplace
opens this for you after the install) and choose what it manages: whole areas or floors,
a label, or single lights. Before saving, it shows what that comes to. Switches (smart
plugs, relays) work too, as on/off lights, and so do thermostats (`climate` entities,
see [Thermostats](#thermostats)).

This is the `beta` branch: it describes the current pre-release (`0.6.0b1`). The stable
release and its README are on [`main`](https://github.com/lukab-dev/ha-layers). To try a
pre-release, open **Settings → Devices & services → Marketplace → Layers**, enable its
**Pre-release** switch (it is disabled by default) and turn it on.

Needs Home Assistant 2026.7 or newer.

**Layers starts in watch-only mode.** The **Apply** switch (`switch.layers_apply`) is off,
so it works out what it *would* do but doesn't touch your lights. Try your automations,
check the Activity log, and turn Apply on when you're happy.

### Choosing the lamps

| You choose | Layers manages |
|---|---|
| An area or a floor | its lights. Not its switches: a switch in a room is as likely to be a fridge as a lamp |
| A label | every light, switch and thermostat that has it, or whose device has it. A label on an area brings that area's lights |
| A light or a switch | that one |
| A group (a light group, a Hue room, a Zigbee group) | its members, each on its own, so Layers can tell which one someone changed. A group whose entity doesn't list its members can't be taken apart: pick the lamps instead, or manage the group as one light |
| A group under **Groups to manage as one light** | the group itself, as a single light. For a group you only ever control as a whole, such as a Zigbee group: Layers sends one command to the group (one Zigbee multicast) and leaves its lamps alone |

Hidden and disabled entities never come with an area, a floor or a label. A group that
comes with one is left out, and the check page says so.

**A group as one light** has one state, the group's. If one of its lamps is changed on
its own and the group's state moves with it, Layers reads that as someone changing the
whole group. The group and its lamps are never both managed, because every command
would then arrive twice: a lamp of the group that an area or a label brings is left out,
and picking one by hand is refused.

**A lamp you add to an area later doesn't join by itself.** The options say how many are
waiting; open **Configure → Lamps** and save to add them. That way nothing is managed
behind your back, and a lamp moved out of an area can't strand the layers it holds
(Layers refuses to let a lamp go while it holds one).

**Configure** has up to three pages: **Lamps**, **When someone changes a lamp by hand**
(see [below](#when-someone-changes-a-light-by-hand)), and **Thermostats** once one is
managed. Its first page says how many lamps Layers manages and whether **Apply** is on.

### The Layers panel

**Layers** in the sidebar (for administrators) shows what Layers is doing, live:

- **Lamps**, grouped by area: each lamp's layers with the winning one highlighted, what
  the lamp shows now, and a dot when it needs a look (unavailable, still sending, out of
  step). Lamps your areas and labels bring that aren't managed yet are listed in their
  area.
- **A lamp's details**: its layers top first, with their mode, strength, owner and time
  left; what Layers wants it to show and what it shows; what a change by hand does to it,
  and what the last one did; and why it is managed (which area, label or group).
- **Layers in use**: every layer id, at which priorities, on how many lamps, and who set
  it. Choose one to see its lamps.

The panel only shows; it changes nothing. You change the setup under **Change setup**,
and layers with the actions below. It is in English only for now.

## Your first automation

The quickest start is a blueprint (see [Ready-made automations](#ready-made-automations)),
such as the one that dims a room while a TV or speaker plays:

[![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Flukab-dev%2Fha-layers%2Fblob%2Fbeta%2Fblueprints%2Fautomation%2Flayers%2Fmedia_dim.yaml)

Or write it yourself. Borrowing a light takes one action, and giving it back takes
another:

```yaml
# The film starts: turn the living room lamps off
action: layers.set
target:
  entity_id: [light.floor_lamp, light.sofa_lamp]
data:
  layer: tv          # any name you like
  priority: activity # how important it is, see "Priority levels" below
  state: "off"
  transition: 10
```

```yaml
# The film ends: give the lamps back
action: layers.clear
data:
  layer: tv
```

When `tv` is cleared, each lamp goes back to whatever is below it: another layer, or
simply how it was set before.

<details>
<summary><b>Full example: TV dimming plus a washer notification</b></summary>

Two automations that know nothing about each other, sharing the sofa lamp.

```yaml
- alias: "TV: dim the room while playing"
  triggers:
    - trigger: template
      value_template: "{{ is_state('media_player.living_room_tv', 'playing') }}"
      for: "00:00:15"
      id: play
    - trigger: template
      value_template: "{{ not is_state('media_player.living_room_tv', 'playing') }}"
      for: "00:02:00"
      id: stop
  actions:
    - choose:
        - conditions: [{condition: trigger, id: play}]
          sequence:
            - action: layers.set
              target: {entity_id: [light.floor_lamp, light.sofa_lamp]}
              data: {layer: tv, priority: activity, state: "off", transition: 10,
                     ttl: "06:00:00", owner: tv_dim}
            - action: layers.set    # dim the dining lamp only if it is already on
              target: {entity_id: light.dining_pendant}
              data: {layer: tv, priority: activity, mode: adjust, brightness_pct: 25,
                     transition: 10, ttl: "06:00:00", owner: tv_dim}
        - conditions: [{condition: trigger, id: stop}]
          sequence:
            - action: layers.clear
              data: {layer: tv, transition: 3}

- alias: "Washer done: sofa lamp orange"
  triggers:
    - trigger: state
      entity_id: sensor.washer_status
      to: finished
  actions:
    - action: layers.set
      target: {entity_id: light.sofa_lamp}
      data: {layer: washer, priority: alert, state: "on", xy_color: [0.679, 0.318],
             brightness_pct: 100, ttl: "04:00:00", owner: washer_done}

- alias: "Washer emptied: give the lamp back"
  triggers:
    - trigger: state
      entity_id: input_button.washer_emptied
  actions:
    - action: layers.clear
      target: {entity_id: light.sofa_lamp}
      data: {layer: washer, transition: 2}
```

What the sofa lamp does through the evening:

| Time | What happens | Sofa lamp |
|---|---|---|
| 20:00 | you switch it on at 60 % | on, 60 % |
| 20:30 | the film starts | off |
| 21:10 | the washer finishes | orange (the washer layer is above the TV one) |
| 21:15 | you press *emptied* | off again, because the film is still on |
| 22:30 | the film ends | on, 60 % |

</details>

## Ready-made automations

Each blueprint puts a layer on and clears it again, so when it ends every light and
thermostat goes back to what it should show **now**: nothing is saved and restored.
Import one with its button, then create an automation from it under **Settings →
Automations & scenes → Blueprints**.

| Blueprint | What it does | Level | |
|---|---|---|---|
| **Dim the room while something plays** | Holds some lights off and dims others that are on while a media player plays; gives them back when it stops. | `activity` | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Flukab-dev%2Fha-layers%2Fblob%2Fbeta%2Fblueprints%2Fautomation%2Flayers%2Fmedia_dim.yaml) |
| **Show a colour while something needs attention** | A colour on some lights while an entity is in a state you choose: the washer finished, a window open. Sticky by default. | `alert` | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Flukab-dev%2Fha-layers%2Fblob%2Fbeta%2Fblueprints%2Fautomation%2Flayers%2Fsignal.yaml) |
| **Show a colour for a moment** | A colour for a few seconds on any trigger: the doorbell, a door opening. | `alert` | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Flukab-dev%2Fha-layers%2Fblob%2Fbeta%2Fblueprints%2Fautomation%2Flayers%2Fflash.yaml) |
| **Blink lights a few times** | Blinks some lights in a colour a set number of times on any trigger. | `alert` | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Flukab-dev%2Fha-layers%2Fblob%2Fbeta%2Fblueprints%2Fautomation%2Flayers%2Fblink.yaml) |
| **Nightlight on motion** | At night, motion puts a dim warm light on the lights that are off. A light someone switches on or changes keeps their setting. | `presence` | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Flukab-dev%2Fha-layers%2Fblob%2Fbeta%2Fblueprints%2Fautomation%2Flayers%2Fmotion_nightlight.yaml) |
| **Nobody home** | While nobody is home, holds some lights off and lowers some thermostats by a few degrees. | `presence` | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Flukab-dev%2Fha-layers%2Fblob%2Fbeta%2Fblueprints%2Fautomation%2Flayers%2Faway.yaml) |
| **Heating off while a window is open** | Holds thermostats off while a window or door is open, locked so a turn of the dial waits for the window. | `alert` | [![Import](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2Flukab-dev%2Fha-layers%2Fblob%2Fbeta%2Fblueprints%2Fautomation%2Flayers%2Fwindow_heating.yaml) |

Each one has an **Advanced** section, collapsed by default:

- **Layer id.** Leave it empty and the automation's own id is used (shortened when it is
  longer than 32 characters), so two copies of one blueprint never clear each other's
  layer. Set one to share a layer with an
  automation of your own.
- **Priority.** A [priority level](#the-basics), or type a number from 1 to 99. The
  defaults stack so that an alert shows over a film, and a film over a nightlight.
- **Fades and a backstop.** The backstop is a `ttl`: if the end is ever missed, the layer
  lapses on its own, and then it may only turn lights off or dim them.

Every blueprint also clears its layer after a restart if what it waits for ended while
Home Assistant was down.

## The basics

**A layer** has a name, a priority, and what the light should do. Each light shows its
highest-priority layer.

**Priority levels.** Give a priority as one of five words, or as a number from 1 to 99:

| Level | Numbers | For |
|---|---|---|
| `background` | 1-19 | what is always there underneath: a circadian follow layer |
| `schedule` | 20-39 | the time of day: evening, night, holiday |
| `presence` | 40-59 | someone is there: motion, occupancy |
| `activity` | 60-79 | something someone started: a film, cooking, reading |
| `alert` | 80-99 | it has to be seen: the doorbell, an alarm, a window left open |

Each light gives a layer at a level its own number from that range: the next one above
the other layers at that level, so among equals the newest is on top. Setting the same
layer again keeps its number. A light holds one layer per number, so with numbers you
pick them yourself; with levels Layers does. You can mix both. On a thermostat a level
never takes the manual priority (80 by default): a person at the dial beats every
activity, and an alert goes above them.

**The base** is what a light shows when no layer is on it: how people, scenes and your
other automations last left it. Layers records it every time one of them changes the
light, so when the last layer is cleared the light goes back to exactly that. To set it
on purpose, run a scene through
[`layers.set_base`](#buttons-that-go-through-layers-layersset_base).

**Three kinds of layer:**
- `set` (the default): decides on or off, plus any brightness or colour you give it.
  Anything you leave out comes from the layer below.
- `mode: adjust`: only changes brightness or colour, and only on a light that is
  already on. It never turns a light on. Use it for "dim whatever is lit to 25 %".
- `mode: follow` with a `source`: like `adjust`, but the brightness and colour come from
  another entity's attributes and change when it does. Point it at an
  [Adaptive Lighting](https://github.com/basnijholt/adaptive-lighting) switch or a
  template sensor; Layers does no circadian maths itself. Give it `priority: background`,
  so a TV dim or a nightlight sits above it:

  ```yaml
  action: layers.set
  target: {entity_id: [light.sofa, light.reading]}
  data: {layer: circadian, priority: background, mode: follow,
         source: switch.adaptive_lighting_living_room}
  ```

  Every update of the source reaches the layer, but a light is only sent a command when
  the new values no longer match what it shows, within the same tolerances Layers uses
  everywhere: 100 K of colour temperature, 5 of 255 brightness, 0.03 in xy. Adaptive
  Lighting updates every 90 s by default and moves a few kelvin each time, so a light
  typically gets a new colour every 10 minutes or so, in steps of about 100 K. That is
  deliberate: steps that size are hard to see, and it keeps commands to the lights down.

**Timers:** give a layer a `ttl` ("06:00:00") or an `until` (a time) as a safety net in
case the clear never comes. Setting the same layer again restarts the timer. When the
timer runs out, the layer may only turn the light off or dim it. If removing it would
light up or brighten a room, the light stays as it is instead. (`on_expire: render`
turns that rule off.) A `layers.clear` always restores fully.

## When someone changes a light by hand

Layers can tell its own commands apart from everything else. Anything else that changes
a managed light counts as "someone": a person at the switch, the app, voice, a scene, or
another automation. A scene counts even for a light it didn't need to change: Home
Assistant sends nothing to a light that already looks the way the scene wants, and Layers
treats that light as if the scene had set it.

By default (**Take it back**), their change wins. It becomes the light's new base, and the
layers on that light are removed, on that light only. The automation can't put the same
layer back on that light until it has cleared it: `layers.set` answers
`skipped_tombstoned` for that light. A `layers.clear` of the layer ends that, and the next
`set` takes the light again. To switch between two layers, set the new one first and then
clear the old one, so each light gets one command. So when the film ends, the lamp you
turned on mid-film stays exactly as you set it.

You can choose a different behaviour under **Configure → When someone changes a lamp by
hand**, for all lights or per light:

| Option | When someone changes the light |
|---|---|
| **Take it back** (default) | Their change wins and the layers on that light are removed. |
| **Edit the active layer** | Their change is written into the top layer, which stays. Switching the light off always sticks. |
| **Keep the layers** | Their change becomes the base and the light shows it, but the layers stay. Layers doesn't send them again by itself: the light keeps showing their change until a `layers.set` or `layers.clear` changes what it should show, or until `layers.sync`. Setting a layer again with the same values changes nothing, so nothing is sent. |
| **Reassert** (its own list of lights) | For devices that switch themselves back on, like some smart plugs. A change that comes from the device itself is undone. Changes from the app or automations still win. Don't use it on lights with a wall switch. |

**Follow layers are never removed by someone's change.** Only what the person changed
stops following: dim a light by hand and its brightness stays where you put it while its
colour keeps adapting. It follows again once the light is turned off, or after
`manual_timeout` if the layer sets one. A layer that holds the light off for a while
(nobody in the room, a film) is not the light being turned off: when it is cleared, the
light comes back as you left it, your colour included. A light switched on without a
brightness or colour (a wall switch, voice, a button) gets the follow values once it has
settled, about 2 s after its last report; one turned on at 30 % keeps its 30 %. A button
that runs its scene through
[`layers.set_base`](#buttons-that-go-through-layers-layersset_base) gets both at once.

### Signals that stay: `strength`

"Their change wins" is right for a TV dim, and wrong for a notification. A lamp that
turns orange to say the bins go out today shouldn't vanish because someone pressed a
scene on the wall before anyone saw it. Give that layer a `strength`:

| `strength` | A scene, a wall button, "all off", another automation | Someone changing this light itself |
|---|---|---|
| `soft` (default) | the option above decides | the option above decides |
| `sticky` | goes underneath: the layer stays, and the light shows it again | removes the layer: they've seen it |
| `locked` | goes underneath | goes underneath too |

What decides is what the change was aimed at, not who made it. A wall button reaches
Home Assistant as an automation running a scene, so it can't be told apart from any other
automation; but a scene, a call to several lights or any automation is aimed at the room,
while the light's own switch or dimmer, or tapping that one light in the app, is aimed at
the light.

```yaml
action: layers.set
target: {entity_id: light.sofa}
data: {layer: bins, priority: alert, xy_color: [0.6, 0.38], brightness: 255,
       strength: sticky, until: "23:00:00"}
```

- Whatever went underneath becomes the base: when the owner clears the layer, the light
  shows the room as it is now, not as it was when the layer went on. A scene that turns
  the room off leaves a sticky layer lit until it's cleared or expires.
- A sticky layer someone removed at the light stays off that light: setting it again
  there is skipped until its owner clears it, like any layer taken back. The
  `layers_external` event says so (`dropped` with `scope: lamp`), if you want the
  automation to react.
- A locked layer is for alarms (a leak, smoke). It comes back within a couple of seconds
  of any change. A light that keeps changing back is left alone after 5 tries a minute
  and shows up as failed on `sensor.layers_status`. The **Apply** switch still stops
  everything.
- `layer: all` and `layer: active` never remove a sticky or locked layer: only its own
  id does.

### Buttons that go through Layers: `layers.set_base`

A scene that reaches a managed light directly is something Layers only sees afterwards.
So the light shows the scene first and what its layers add second: a light with a follow
layer comes on at the scene's brightness and then glides to the follow colour, and one
under a sticky signal flashes the scene for a couple of seconds before the signal comes
back.

For the buttons where that matters, call `layers.set_base` instead of `scene.turn_on`:

```yaml
action: layers.set_base
target: {entity_id: scene.evening}
```

The layers react exactly as they would to the scene itself (a soft layer is taken back,
a sticky one stays, a follow layer stops following only what the scene names), and a
follow layer follows again whatever the scene leaves open, so the same button gives the
same room whatever was pressed before it. But each
managed light gets one command, already combining the scene with its layers: the scene's
brightness with the follow colour, nothing at all under a sticky signal that covers it.
Layers checks that command arrived and retries it, as it does for its own. Anything in
the scene that Layers doesn't manage is passed on to Home Assistant's scene. You can also
give the states inline, in `scene.apply`'s format, with `entities:`.

- A scene saved in the scene editor names a colour for each light, so that colour stops
  following. To keep a follow layer's colour, leave the colour out of the scene.
- A vendor scene (one the bridge runs) can't be read, so it is passed on as it is.
- Wall switches, voice and the app still reach lights directly; nothing changes for them.

## Thermostats

Layers also manages `climate` entities. The model is the same (a base, layers on top,
priorities, timers, strength, watch-only mode), with what a thermostat needs instead of
brightness and colour.

**What a layer holds:** `hvac_mode`, `temperature` and `preset_mode`, each optional.
A layer that leaves out `hvac_mode` keeps the mode below it, so it never turns the
heating on by itself. A temperature and a preset replace each other: a layer that names
either one replaces both below it, because on most thermostats a preset carries its own
setpoint. `mode: adjust` takes an `offset` in the thermostat's unit ("2 degrees lower"),
shifts whatever temperature is below it, does nothing while the thermostat is off, and
several offsets add up.

```yaml
# Your schedule sets the base: what the thermostat does when nothing is layered on it
action: layers.set
target: {entity_id: climate.lounge}
data: {layer: base, hvac_mode: heat, temperature: 21}
```

```yaml
# Nobody home: two degrees lower
action: layers.set
target: {entity_id: [climate.lounge, climate.study]}
data: {layer: away, priority: presence, mode: adjust, offset: -2}
```

```yaml
# A window opens: heating off in that room until it closes
action: layers.set
target: {entity_id: climate.lounge}
data: {layer: window, priority: alert, hvac_mode: "off", strength: locked}
# ...and when it closes:
action: layers.clear
target: {entity_id: climate.lounge}
data: {layer: window}
```

One call can target lamps and thermostats together (`state: "off"` and
`temperature: 17` in one `away` layer); each gets the fields it takes.

### When someone changes a thermostat

A change Layers did not make (the dial, the vendor's app, the HA app, voice, another
automation) never overwrites the base, which is your schedule's. It becomes a layer
called **`manual`** at a fixed priority (80 by default), which runs out after a while
(3 hours by default). Both are in the integration's options. So, with the default:

- the person's setting **outranks every layer below 80**: holiday, away, night. Those
  stay underneath and show again when the manual layer runs out or is cleared
  (`layers.clear layer: manual`);
- soft layers at or above 80 are taken back from that thermostat, as on a lamp;
- **sticky and locked layers above 80 keep showing.** An open window as a locked layer
  at 90 keeps the heating off while someone turns the dial; their setting goes into the
  manual layer underneath and comes straight back when the window layer is cleared. If
  you would rather a person's change beat an open window, give the window layer a
  priority below the manual one.

### Timers on thermostats

**A layer running out never switches a thermostat on** (from `off` to any other mode).
If it would, nothing is sent: the thermostat stays off and, if no other layer decides
the mode, that becomes its base. A setpoint may move either way, so a manual hold or a
boost running out returns the thermostat to the schedule's temperature.

That means a timer is a safety net, not the normal way to end a layer that turned the
heating off: clear it (`layers.clear` always restores), or give it
`on_expire: render`.

### Slow thermostats and checking that a command arrived

Thermostats answer in seconds and round what they are sent, so Layers treats them
differently from lamps:

- **The report-back window** (30 s by default, in the options). A report with no
  context inside that window after Layers' own command is the thermostat answering
  late, never a person: if the thermostat does not show the command when the window
  ends, it is sent once more. Outside the window, or once the thermostat has shown the
  command for a few seconds, a change with no context is a person's. On one thermostat
  bridged over HomeKit, a setpoint read back correct after 2.0-2.1 s.
- **Enrol the thermostat Layers commands, not a valve that follows it.** A radiator
  valve that copies its zone thermostat changed about 30 s after it, with no context: a
  valve enrolled on its own would read that as a person.
- **Delivery is checked on the mode, the preset and the setpoint.** The mode and the
  preset must read back exactly; the setpoint within half the thermostat's step, and
  never less than 0.25 degrees, because thermostats round (21.3 reads back as 21.5).
  Layers rounds to the step itself when the thermostat reports one. A thermostat that
  has not reported the command within the window is sent it again, up to three times in
  all, and then counts as failed on `sensor.layers_status`.
- A report that only moves the room temperature or `hvac_action` is not a change.

**Thermostats have their own watch-only switch**, `switch.layers_apply_climate`. Layers
sends a thermostat anything only while it **and** `switch.layers_apply` are on; lamps
follow `switch.layers_apply` alone. It starts **off**, on a first install and again
whenever a thermostat is added to the managed list, so you can watch what Layers would
do with your heating for a while without stopping your lamps. While it is off, nothing
reaches a thermostat: no layer, retry, expiry, return or `layers.sync`. `layers.get`
shows, per thermostat, `would_send`: the calls Layers would make now
(`climate.set_hvac_mode`, `climate.set_preset_mode`, `climate.set_temperature`, minus
what it already shows), and the decision trace in the diagnostics download records each
one. Turning it on sends nothing by itself: call `layers.sync` to push.

**Not covered yet:** thermostats with two setpoints (`target_temp_low`/`high`), fan,
swing and humidity. Features that make a thermostat change itself, such as the vendor's
own open-window detection or schedule, look like a person to Layers: switch them off,
or expect a manual layer when they act.

## Actions

| Action | What it does |
|---|---|
| `layers.set` | Put a layer on lights, or update it. |
| `layers.set_base` | Run a scene through Layers: it becomes the base, and each light gets what it should show in one command. |
| `layers.clear` | Remove a layer. Without a target, it's removed from every light. `layer: active` (the top one) and `layer: all` need a target. |
| `layers.sync` | Send every managed light what it should show now, for example after watch-only mode. |
| `layers.get` | Returns each light's or thermostat's base, layers and current command, for debugging. |

`layers.set` options: `layer`, `priority` (needed the first time a layer goes on a
light), `mode`, `state`, `brightness` / `brightness_pct`, `color_temp_kelvin`,
`xy_color` / `hs_color` / `rgb_color`, `transition`, `ttl` / `until`, `on_expire`,
`resume_after_manual`, `only_if_present`, `owner` and `strength`; for `mode: follow`,
`source` and `manual_timeout` (`transition` is then the transition of each update, 1 s by
default);
for thermostats, `hvac_mode`, `temperature`, `preset_mode` and, with `mode: adjust`,
`offset`. The action's UI form describes each one.

## Entities

- **`switch.layers_apply`**: off means watch-only. Layers still keeps track of
  everything but sends nothing.
- **`switch.layers_apply_climate`**: watch-only for thermostats alone (see
  [Thermostats](#thermostats)). Off on a first install and whenever a thermostat is
  newly managed.
- **`sensor.layers_status`**: `ok`, `pending` (still delivering), `failed` or `shadow`
  (watch-only).
- **One sensor per managed light and thermostat**: `sensor.layers_<name>` for a light or
  switch (`light.sofa_lamp` gets `sensor.layers_sofa_lamp`) and
  `sensor.layers_climate_<name>` for a thermostat (`climate.study` gets
  `sensor.layers_climate_study`). Its state is the layer on top: a layer name, `base`
  when nothing is layered, or `none` for the few seconds after a restart before Layers
  has read the device. Its attributes hold the rest, for dashboard cards and for
  automations that need to check a light:
  - `entity_id`: the light or thermostat it describes.
  - `layers`: the stack, top first, each with `id`, `priority`, `mode`, `strength`,
    `owner`, `command`, `set_at` and `expires_at`.
  - `base` and `effective`: how it was left, and what it should show now.
  - `pending`, `diverged`, `target_available`, `untrusted`, `policy`, and `skipped`
    (layers someone took back there).
  - `would_send`, on a thermostat in watch-only mode: the commands Layers held back.

  The history of the state shows which layer was on top when; the attributes are not
  recorded. These sensors are diagnostic entities, so they stay off automatic
  dashboards. If you rename a light, its sensor keeps its own id; `entity_id` in the
  attributes always names the right one.

The Activity log shows which layer changed a light, and on whose behalf.

## Details

<details>
<summary><b>What counts as "someone changed it", and what doesn't</b></summary>

Layers identifies its own commands by their context ids. These are **not** treated as a
change:

- a light dropping off the network and coming back;
- a report that has already gone back to its previous value, such as a sub-second blip;
- a bridge undoing Layers' own command shortly after accepting it. That's treated as a
  failed delivery and retried once. (Someone else's command is never re-sent: an Off
  that got undone is repaired on the next `layers.*` call to that light; an On that got
  undone counts as a change.)

A change that turns a light on keeps everything the light then shows, even if the
command only said "on" (Apple Home, Assist). The base learns the brightness and colour
it came on at, so a later clear can restore them. If a person changes a light while
Layers is still delivering to it, the delivery is cancelled and the person's change wins.

`resume_after_manual` on a layer lets it come back to a light once that light has been
seen off. That suits a nightlight: if the "all off" catches it mid-walk, the next motion
can light it again.

</details>

<details>
<summary><b>When Layers sends a command</b></summary>

Only when:

- a `layers.set` or `layers.clear` changed what a light should show;
- you call `layers.sync`;
- a timer ran out and the rule above allows the change;
- a light comes back online and is still owed a command, provided nobody touched it
  while it was away;
- something replayed an old command to a light (a retry loop re-sending a button press),
  and the layers are put back;
- a follow layer's source changed, and a light that is on shows it;
- someone switched on a light that has a follow layer: it gets the follow values it
  didn't choose (never an on or off);
- a retry of any of these.

Never otherwise because someone else changed a light, never just because Home Assistant
started, and never while **Apply** is off. A light nobody layers is never commanded.

</details>

<details>
<summary><b>Response values and other notes</b></summary>

- `set`, `clear` and `sync` can return a result per light: `queued`, `unchanged`,
  `in_sync`, `pending`, `shadow`, `skipped_tombstoned` (someone took the light back),
  `skipped_absent` or `skipped_not_enrolled`.
- Light groups in a target are expanded to their members, and so are groups picked in
  the settings (see [Choosing the lamps](#choosing-the-lamps)). The exception is a group
  you chose to manage as one light: it is a light like any other and gets one command.
- Colours are sent exactly as you write them: `xy_color` stays xy, because some lamps
  wash out hs or rgb colours.
- The idea comes from building automation, where BACnet has used priority arrays since
  1995, and from [ha-priority](https://github.com/triosniolin/ha-priority), which brought
  them to Home Assistant first. Layers takes its model (levels hold live commands, not
  snapshots) and uses its own actions instead of hooking HA's.

</details>

## Development

```bash
python -m pytest tests/logic                  # decision logic, any Python >= 3.12
uv venv --python 3.14 .venv-ha && uv pip install --python .venv-ha/bin/python -r requirements_test.txt
.venv-ha/bin/python -m pytest tests/ha        # the integration inside Home Assistant
```

The decisions live in `custom_components/layers/logic/`, which has no Home Assistant
imports, so it can be tested directly and replayed against recorded history. The full
specification is [docs/SPEC.md](docs/SPEC.md).

`main` is always the latest stable release. New work lands on `beta`, and pre-releases
(`0.2.0b1`) are tagged there. A stable release merges `beta` into `main`; drop the
"This is the `beta` branch" note from Install when it does. Publishing a release runs
`release-zip.yml`, which attaches `layers.zip`: installs come from that file, so a
release without it cannot be installed.

## Licence

MIT.
