"""Config and options flow for Layers.

Setup asks which lamps, by area, floor, label or by hand, and what a person's change
means, then shows what that comes to before anything is saved. The options are a menu:
Lamps (the same page, then the same check), When someone changes a lamp, and
Thermostats once one is managed. Which lamps a choice brings: membership.py.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers.selector import (
    AreaSelector,
    AreaSelectorConfig,
    EntitySelector,
    EntitySelectorConfig,
    FloorSelector,
    FloorSelectorConfig,
    LabelSelector,
    LabelSelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .const import (
    CLIMATE_DOMAIN,
    CONF_AREAS,
    CONF_BASE_KEEP,
    CONF_CLIMATE_MANUAL_PRIORITY,
    CONF_CLIMATE_MANUAL_TIMEOUT,
    CONF_CLIMATE_REPORT_WINDOW,
    CONF_DEFAULT_POLICY,
    CONF_EDIT_ACTIVE,
    CONF_ENTITIES,
    CONF_FLOORS,
    CONF_LABELS,
    CONF_AS_ONE,
    CONF_PICKED,
    CONF_REASSERT,
    DOMAIN,
    MANAGED_DOMAINS,
)
from .logic.climate import (
    DEFAULT_MANUAL_PRIORITY,
    DEFAULT_MANUAL_TIMEOUT_S,
    DEFAULT_REPORT_WINDOW_S,
)
from .logic.model import DEFAULT_POLICIES, POLICY_TAKE_BACK
from .membership import Resolution, bullets, choice_of, name_of, resolve, waiting

CHOICE_KEYS = (CONF_AREAS, CONF_FLOORS, CONF_LABELS, CONF_PICKED, CONF_AS_ONE)
POLICY_LISTS = (CONF_EDIT_ACTIVE, CONF_BASE_KEEP, CONF_REASSERT)
SECTION_EXCEPTIONS = "exceptions"
_LIGHTS = {"domain": "light"}


def _is_climate(entity_id: str) -> bool:
    return entity_id.split(".", 1)[0] == CLIMATE_DOMAIN


# --------------------------------------------------------------------------- selectors


def _choice_fields() -> dict[Any, Any]:
    """The Lamps page: areas, floors, labels and single entities, all optional."""
    return {
        vol.Optional(CONF_AREAS): AreaSelector(AreaSelectorConfig(multiple=True, entity=_LIGHTS)),
        vol.Optional(CONF_FLOORS): FloorSelector(FloorSelectorConfig(multiple=True, entity=_LIGHTS)),
        vol.Optional(CONF_LABELS): LabelSelector(LabelSelectorConfig(multiple=True)),
        vol.Optional(CONF_PICKED): EntitySelector(
            EntitySelectorConfig(domain=sorted(MANAGED_DOMAINS), multiple=True)
        ),
        vol.Optional(CONF_AS_ONE): EntitySelector(
            EntitySelectorConfig(domain=sorted(MANAGED_DOMAINS - {CLIMATE_DOMAIN}), multiple=True)
        ),
    }


def _enrolled_selector(lamps: list[str]) -> EntitySelector:
    return EntitySelector(EntitySelectorConfig(include_entities=lamps, multiple=True))


def _number(low: float, high: float, step: float, unit: str) -> NumberSelector:
    return NumberSelector(NumberSelectorConfig(min=low, max=high, step=step,
                                               unit_of_measurement=unit,
                                               mode=NumberSelectorMode.BOX))


def _policy_selector() -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(
            options=list(DEFAULT_POLICIES), mode=SelectSelectorMode.DROPDOWN, translation_key="policy"
        )
    )


# --------------------------------------------------------------------------- the Lamps page


def _choice_from(user_input: dict[str, Any]) -> dict[str, list[str]]:
    return {key: list(user_input.get(key) or []) for key in CHOICE_KEYS}


def _choice_errors(res: Resolution, errors: dict[str, str], placeholders: dict[str, str]) -> None:
    """What makes a choice unusable, named on the page."""
    if res.no_state:
        field = CONF_AS_ONE if res.as_one.issuperset(res.no_state) else CONF_PICKED
        errors[field] = "no_state"
        placeholders["entities"] = ", ".join(sorted(res.no_state))
    elif res.both:
        # The group and its lamps at once: every command would arrive twice.
        errors[CONF_AS_ONE] = "group_and_members"
        placeholders["entities"] = "; ".join(
            unit if also == {unit} else f"{unit} (with {', '.join(sorted(also - {unit}))})"
            for unit, also in sorted(res.both.items())
        )
    elif res.empty_groups:
        errors[CONF_PICKED] = "empty_group"
        placeholders["entities"] = ", ".join(sorted(res.empty_groups))
    elif not res.entities:
        errors["base"] = "nothing_chosen"


def _check_page(hass: HomeAssistant, res: Resolution, enrolled: set[str],
                pruned: dict[str, list[str]]) -> dict[str, str]:
    """The confirm page: what a choice comes to, and what changes."""
    adds, removes = res.entities - enrolled, enrolled - res.entities
    parts: list[str] = []
    if enrolled and not adds and not removes:
        parts.append("Nothing changes: Layers already manages exactly these.")
    if adds:
        parts.append(f"**Starts managing ({len(adds)}):**\n{bullets(hass, adds)}")
    if removes:
        parts.append(f"**Stops managing ({len(removes)}):**\n{bullets(hass, removes)}")
    if res.groups:
        lines = [f"- {name_of(hass, g)}: {len(m)} member(s)" for g, m in sorted(res.groups.items())]
        parts.append("**Groups, taken apart into their members:**\n" + "\n".join(lines))
    if units := res.as_one & res.entities:
        parts.append("**Groups managed as one light** (one command to the group; a change "
                     f"to one of its lamps counts as a change to all):\n{bullets(hass, units)}")
    if res.left_out_members:
        parts.append("**Left out, because their group is managed as one light:**\n"
                     f"{bullets(hass, res.left_out_members)}")
    if res.left_out_groups:
        parts.append("**Left out, because they are groups** (their members count on "
                     f"their own):\n{bullets(hass, res.left_out_groups)}")
    if new_thermostats := {e for e in adds if _is_climate(e)}:
        parts.append(f"{len(new_thermostats)} new thermostat(s): **Apply climate** goes off, so "
                     "Layers only watches your heating until you turn it back on.")
    if gone := sorted({e for ids in pruned.values() for e in ids}):
        parts.append("Their own setting for manual changes goes with them:\n" + bullets(hass, gone))
    lamps, thermostats = len(res.lamps), len(res.thermostats)
    total = f"{lamps} lamp(s) and switch(es)" + (f" and {thermostats} thermostat(s)" if thermostats else "")
    return {"total": total, "changes": "\n\n".join(parts)}


# --------------------------------------------------------------------------- config flow


class LayersConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up Layers from the UI."""

    VERSION = 1

    def __init__(self) -> None:
        self._choice: dict[str, list[str]] = {}
        self._policy: str = POLICY_TAKE_BACK
        self._res = Resolution()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {"entities": ""}
        if user_input is not None:
            choice = _choice_from(user_input)
            res = resolve(self.hass, **choice)
            _choice_errors(res, errors, placeholders)
            if not errors:
                self._choice, self._res = choice, res
                self._policy = user_input[CONF_DEFAULT_POLICY]
                return await self.async_step_confirm()
        schema = vol.Schema({
            **_choice_fields(),
            vol.Required(CONF_DEFAULT_POLICY, default=POLICY_TAKE_BACK): _policy_selector(),
        })
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, user_input or {}),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                title="Layers",
                data={},
                options={
                    CONF_ENTITIES: sorted(self._res.entities),
                    **self._choice,
                    CONF_DEFAULT_POLICY: self._policy,
                    CONF_EDIT_ACTIVE: [],
                    CONF_BASE_KEEP: [],
                    CONF_REASSERT: [],
                },
            )
        return self.async_show_form(
            step_id="confirm",
            data_schema=vol.Schema({}),
            description_placeholders=_check_page(self.hass, self._res, set(), {}),
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> LayersOptionsFlow:
        return LayersOptionsFlow()


# --------------------------------------------------------------------------- options flow


class LayersOptionsFlow(OptionsFlowWithReload):
    """A menu of up to three pages. Saving one of them reloads the entry."""

    def __init__(self) -> None:
        self._choice: dict[str, list[str]] = {}
        self._res = Resolution()

    @property
    def _enrolled(self) -> set[str]:
        return set(self.config_entry.options.get(CONF_ENTITIES, []))

    def _engine(self) -> Any:
        if self.config_entry.state is not ConfigEntryState.LOADED:
            return None
        return self.config_entry.runtime_data.engine

    def _save(self, changes: dict[str, Any]) -> ConfigFlowResult:
        return self.async_create_entry(data={**self.config_entry.options, **changes})

    # ------------------------------------------------------------------ menu

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        menu = ["lamps", "manual"]
        if any(_is_climate(e) for e in self._enrolled):
            menu.append("climate")
        return self.async_show_menu(
            step_id="init", menu_options=menu, description_placeholders={"summary": self._summary()}
        )

    def _summary(self) -> str:
        enrolled = self._enrolled
        thermostats = sum(1 for e in enrolled if _is_climate(e))
        lines = [f"Layers manages **{len(enrolled) - thermostats}** lamp(s) and switch(es)"
                 + (f" and **{thermostats}** thermostat(s)." if thermostats else ".")]
        engine = self._engine()
        if engine is not None:
            if not engine.apply:
                lines.append("**Apply is off:** Layers works out what it would do, and sends "
                             "nothing. Turn on `switch.layers_apply` when you're happy.")
            if held := sum(1 for e in enrolled if engine.holds_layers(e)):
                lines.append(f"{held} of them hold a layer right now.")
        if waiting := self._waiting():
            lines.append(f"**{len(waiting)} not managed yet** in your areas and labels: open "
                         "Lamps and save it to add them.")
        return "\n\n".join(lines)

    def _waiting(self) -> set[str]:
        return waiting(self.hass, self.config_entry.options)

    # ------------------------------------------------------------------ lamps

    async def async_step_lamps(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {"entities": ""}
        if user_input is not None:
            choice = _choice_from(user_input)
            res = resolve(self.hass, **choice, enrolled=self._enrolled)
            _choice_errors(res, errors, placeholders)
            engine = self._engine()
            holding = sorted(e for e in self._enrolled - res.entities
                             if engine is not None and engine.holds_layers(e))
            if not errors and holding:
                # Un-enrolling a held lamp would strand it: nothing would ever release it.
                errors["base"] = "holds_layers"
                placeholders["entities"] = ", ".join(holding)
            if not errors:
                self._choice, self._res = choice, res
                return await self.async_step_lamps_confirm()
        waiting = self._waiting()
        placeholders["waiting"] = (
            f"**Not managed yet**, in your areas and labels:\n{bullets(self.hass, waiting)}\n\n"
            "Save this page to add them." if waiting else ""
        )
        return self.async_show_form(
            step_id="lamps",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(_choice_fields()),
                user_input if user_input is not None else choice_of(self.config_entry.options),
            ),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_lamps_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        options = self.config_entry.options
        keep = self._res.entities
        kept = {key: [e for e in options.get(key, []) if e in keep] for key in POLICY_LISTS}
        pruned = {key: [e for e in options.get(key, []) if e not in keep] for key in POLICY_LISTS}
        if user_input is not None:
            return self._save({CONF_ENTITIES: sorted(keep), **self._choice, **kept})
        return self.async_show_form(
            step_id="lamps_confirm",
            data_schema=vol.Schema({}),
            description_placeholders=_check_page(self.hass, self._res, self._enrolled, pruned),
        )

    # ------------------------------------------------------------------ manual changes

    async def async_step_manual(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        options = self.config_entry.options
        lamps = sorted(e for e in self._enrolled if not _is_climate(e))
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {"entities": ""}
        if user_input is not None:
            lists = user_input.get(SECTION_EXCEPTIONS) or {}
            edit, keep, reassert = (list(lists.get(key) or []) for key in POLICY_LISTS)
            if stray := sorted((set(edit) | set(keep) | set(reassert)) - set(lamps)):
                errors["base"] = "not_enrolled"
                placeholders["entities"] = ", ".join(stray)
            elif both := sorted((set(edit) & set(keep)) | (set(edit) & set(reassert))
                                | (set(keep) & set(reassert))):
                errors["base"] = "both_policies"
                placeholders["entities"] = ", ".join(both)
            else:
                return self._save({
                    CONF_DEFAULT_POLICY: user_input[CONF_DEFAULT_POLICY],
                    CONF_EDIT_ACTIVE: edit,
                    CONF_BASE_KEEP: keep,
                    CONF_REASSERT: reassert,
                })
        current = {key: list(options.get(key, [])) for key in POLICY_LISTS}
        schema = vol.Schema({
            vol.Required(CONF_DEFAULT_POLICY): _policy_selector(),
            vol.Required(SECTION_EXCEPTIONS): section(
                vol.Schema({vol.Optional(key): _enrolled_selector(lamps) for key in POLICY_LISTS}),
                {"collapsed": not any(current.values())},
            ),
        })
        suggested = user_input or {
            CONF_DEFAULT_POLICY: options.get(CONF_DEFAULT_POLICY, POLICY_TAKE_BACK),
            SECTION_EXCEPTIONS: current,
        }
        return self.async_show_form(
            step_id="manual",
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
            errors=errors,
            description_placeholders=placeholders,
        )

    # ------------------------------------------------------------------ thermostats

    async def async_step_climate(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self._save({
                CONF_CLIMATE_MANUAL_PRIORITY: int(user_input[CONF_CLIMATE_MANUAL_PRIORITY]),
                CONF_CLIMATE_MANUAL_TIMEOUT: int(user_input[CONF_CLIMATE_MANUAL_TIMEOUT]),
                CONF_CLIMATE_REPORT_WINDOW: int(user_input[CONF_CLIMATE_REPORT_WINDOW]),
            })
        options = self.config_entry.options
        schema = vol.Schema({
            vol.Required(CONF_CLIMATE_MANUAL_PRIORITY, default=options.get(
                CONF_CLIMATE_MANUAL_PRIORITY, DEFAULT_MANUAL_PRIORITY)): _number(1, 99, 1, ""),
            vol.Required(CONF_CLIMATE_MANUAL_TIMEOUT, default=options.get(
                CONF_CLIMATE_MANUAL_TIMEOUT, int(DEFAULT_MANUAL_TIMEOUT_S / 60))):
                _number(0, 7 * 24 * 60, 1, "min"),
            vol.Required(CONF_CLIMATE_REPORT_WINDOW, default=options.get(
                CONF_CLIMATE_REPORT_WINDOW, int(DEFAULT_REPORT_WINDOW_S))):
                _number(5, 600, 1, "s"),
        })
        return self.async_show_form(step_id="climate", data_schema=schema)
