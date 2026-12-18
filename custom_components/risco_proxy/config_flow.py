"""Config flow for Risco integration."""

import asyncio
from collections.abc import Mapping
import logging
from typing import Any, override

try:
    import probatio
except ImportError:  # Fallback for Home Assistant versions prior to probatio
    import voluptuous as probatio  # type: ignore[no-redef]

    if not hasattr(probatio, "Secret"):
        probatio.Secret = lambda key: key  # type: ignore[attr-defined]
from pyrisco import CannotConnectError, RiscoCloud, RiscoLocal, UnauthorizedError

from homeassistant.components.alarm_control_panel import AlarmControlPanelState
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import (
    CONF_HOST,
    CONF_NAME,
    CONF_PASSWORD,
    CONF_PIN,
    CONF_PORT,
    CONF_TYPE,
    CONF_USERNAME,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import SectionConfig, section
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import (
    CONF_CLOUD_HOST,
    CONF_CLOUD_PORT,
    CONF_CODE_ARM_REQUIRED,
    CONF_CODE_DISARM_REQUIRED,
    CONF_COMMUNICATION_DELAY,
    CONF_CONCURRENCY,
    CONF_HA_STATES_TO_RISCO,
    CONF_LISTEN_HOST,
    CONF_LISTEN_PORT,
    CONF_MORE_OPTIONS,
    CONF_RISCO_STATES_TO_HA,
    DEFAULT_ADVANCED_OPTIONS,
    DEFAULT_CLOUD_HOST,
    DEFAULT_CLOUD_PORT,
    DEFAULT_LISTEN_HOST,
    DEFAULT_LISTEN_PORT,
    DEFAULT_OPTIONS,
    DOMAIN,
    MAX_COMMUNICATION_DELAY,
    RISCO_STATES,
    TYPE_LOCAL,
    TYPE_PROXY,
)
from .models import RiscoConfigEntry

_LOGGER = logging.getLogger(__name__)


CLOUD_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_USERNAME): str,
        probatio.Required(probatio.Secret(CONF_PASSWORD)): str,
        probatio.Required(probatio.Secret(CONF_PIN)): str,
    }
)
LOCAL_SCHEMA = probatio.Schema(
    {
        probatio.Optional(CONF_NAME, default=""): str,
        probatio.Required(CONF_HOST): str,
        probatio.Required(CONF_PORT, default=1000): int,
        probatio.Required(probatio.Secret(CONF_PIN)): str,
    }
)
PROXY_ADDON_SCHEMA = probatio.Schema(
    {
        probatio.Optional(CONF_NAME, default=""): str,
        probatio.Required(CONF_HOST, default="127.0.0.1"): str,
        probatio.Required(CONF_PORT, default=1000): int,
        probatio.Required(probatio.Secret(CONF_PIN)): str,
    }
)
PROXY_SCHEMA = probatio.Schema(
    {
        probatio.Optional(CONF_NAME, default=""): str,
        probatio.Required(CONF_LISTEN_HOST, default=DEFAULT_LISTEN_HOST): str,
        probatio.Required(CONF_LISTEN_PORT, default=DEFAULT_LISTEN_PORT): int,
        probatio.Required(CONF_CLOUD_HOST, default=DEFAULT_CLOUD_HOST): str,
        probatio.Required(CONF_CLOUD_PORT, default=DEFAULT_CLOUD_PORT): int,
        probatio.Required(probatio.Secret(CONF_PIN)): str,
    }
)
REAUTH_LOCAL_SCHEMA = probatio.Schema(
    {
        probatio.Required(probatio.Secret(CONF_PIN)): str,
    }
)
HA_STATES = [
    AlarmControlPanelState.ARMED_AWAY.value,
    AlarmControlPanelState.ARMED_HOME.value,
    AlarmControlPanelState.ARMED_NIGHT.value,
    AlarmControlPanelState.ARMED_CUSTOM_BYPASS.value,
]


async def validate_cloud_input(
    hass: HomeAssistant, data: dict[str, Any]
) -> dict[str, str]:
    """Validate the user input allows us to connect to Risco Cloud.

    Data has the keys from CLOUD_SCHEMA with values provided by the user.
    """
    risco = RiscoCloud(data[CONF_USERNAME], data[CONF_PASSWORD], data[CONF_PIN])

    try:
        await risco.login(async_get_clientsession(hass))
    finally:
        await risco.close()

    return {"title": risco.site_name}


async def validate_local_input(
    hass: HomeAssistant, data: Mapping[str, str]
) -> dict[str, Any]:
    """Validate the user input allows us to connect to a local panel.

    Data has the keys from LOCAL_SCHEMA with values provided by the user.
    """
    comm_delay = 0
    while True:
        risco = RiscoLocal(
            data[CONF_HOST],
            data[CONF_PORT],
            data[CONF_PIN],
            communication_delay=comm_delay,
        )
        try:
            await risco.connect()
        except CannotConnectError:
            if comm_delay >= MAX_COMMUNICATION_DELAY:
                raise
            comm_delay += 1
        else:
            break

    site_id = risco.id
    await risco.disconnect()
    return {"title": site_id, "comm_delay": comm_delay}


class RiscoConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Risco."""

    VERSION = 1

    def __init__(self) -> None:
        """Init the config flow."""
        self._reauth_entry: RiscoConfigEntry | None = None

    @staticmethod
    @callback
    @override
    def async_get_options_flow(
        config_entry: RiscoConfigEntry,
    ) -> RiscoOptionsFlowHandler:
        """Define the config flow to handle options."""
        return RiscoOptionsFlowHandler(config_entry)

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial step."""
        return self.async_show_menu(
            step_id="user",
            menu_options=["cloud", "local", "proxy_addon", "proxy"],
        )

    async def async_step_proxy_addon(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Configure connection to the standalone Risco Cloud Proxy Add-on."""
        errors: dict[str, str] = {}
        if user_input is not None:
            custom_name = str(user_input.get(CONF_NAME, "")).strip()
            entry_input = {k: v for k, v in user_input.items() if k != CONF_NAME}
            if custom_name:
                entry_input[CONF_NAME] = custom_name

            host = entry_input[CONF_HOST]
            port = entry_input[CONF_PORT]
            default_title = custom_name or f"Risco Proxy Add-on ({host}:{port})"

            # Quick TCP check so we don't block when the Add-on is currently stopped
            addon_reachable = False
            try:
                async with asyncio.timeout(1.5):
                    _, writer = await asyncio.open_connection(host, port)
                    writer.close()
                    await writer.wait_closed()
                    addon_reachable = True
            except (TimeoutError, OSError):
                addon_reachable = False

            if not addon_reachable:
                # Allow adding even while the Add-on is stopped; HA will connect once online
                return self.async_create_entry(
                    title=default_title,
                    data={
                        **entry_input,
                        CONF_TYPE: TYPE_LOCAL,
                        CONF_COMMUNICATION_DELAY: 0,
                    },
                )

            risco = RiscoLocal(host, port, entry_input[CONF_PIN])
            try:
                await risco.connect()
            except UnauthorizedError:
                errors["base"] = "invalid_auth"
            except CannotConnectError as ex:
                _LOGGER.debug("Panel not connected to proxy add-on yet: %s", ex)
                return self.async_create_entry(
                    title=default_title,
                    data={
                        **entry_input,
                        CONF_TYPE: TYPE_LOCAL,
                        CONF_COMMUNICATION_DELAY: 0,
                    },
                )
            except Exception:
                _LOGGER.exception("Unexpected exception")
                errors["base"] = "unknown"
            else:
                site_id = risco.id
                await risco.disconnect()
                await self.async_set_unique_id(site_id)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=custom_name or site_id,
                    data={
                        **entry_input,
                        CONF_TYPE: TYPE_LOCAL,
                        CONF_COMMUNICATION_DELAY: 0,
                    },
                )

        return self.async_show_form(
            step_id="proxy_addon",
            data_schema=PROXY_ADDON_SCHEMA,
            errors=errors,
        )

    async def async_step_proxy(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Configure a cloud-proxied panel."""
        if user_input is not None:
            custom_name = str(user_input.get(CONF_NAME, "")).strip()
            entry_input = {k: v for k, v in user_input.items() if k != CONF_NAME}
            if custom_name:
                entry_input[CONF_NAME] = custom_name
            data = {CONF_TYPE: TYPE_PROXY, **entry_input}
            return self.async_create_entry(
                title=custom_name or f"Risco Proxy ({entry_input[CONF_LISTEN_PORT]})",
                data=data,
            )

        return self.async_show_form(
            step_id="proxy",
            data_schema=PROXY_SCHEMA,
        )

    async def async_step_cloud(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Configure a cloud based alarm."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if not self._reauth_entry:
                await self.async_set_unique_id(user_input[CONF_USERNAME])
                self._abort_if_unique_id_configured()

            try:
                info = await validate_cloud_input(self.hass, user_input)
            except CannotConnectError:
                errors["base"] = "cannot_connect"
            except UnauthorizedError:
                errors["base"] = "invalid_auth"
            except Exception:
                _LOGGER.exception("Unexpected exception")
                errors["base"] = "unknown"
            else:
                if not self._reauth_entry:
                    return self.async_create_entry(title=info["title"], data=user_input)
                self.hass.config_entries.async_update_entry(
                    self._reauth_entry,
                    data=user_input,
                    unique_id=user_input[CONF_USERNAME],
                )
                await self.hass.config_entries.async_reload(self._reauth_entry.entry_id)
                return self.async_abort(reason="reauth_successful")

        return self.async_show_form(
            step_id="cloud", data_schema=CLOUD_SCHEMA, errors=errors
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Handle configuration by re-auth (both Cloud and Local/Proxy PIN)."""
        self._reauth_entry = self.hass.config_entries.async_get_entry(
            self.context["entry_id"]
        )
        if entry_data.get(CONF_TYPE) in (TYPE_LOCAL, TYPE_PROXY):
            return await self.async_step_reauth_local()
        if CONF_USERNAME in entry_data:
            await self.async_set_unique_id(entry_data[CONF_USERNAME])
        return await self.async_step_cloud()

    async def async_step_reauth_local(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Update PIN for a local or proxied Risco panel entry."""
        if user_input is not None and self._reauth_entry is not None:
            new_data = {**self._reauth_entry.data, CONF_PIN: user_input[CONF_PIN]}
            self.hass.config_entries.async_update_entry(
                self._reauth_entry, data=new_data
            )
            await self.hass.config_entries.async_reload(self._reauth_entry.entry_id)
            return self.async_abort(reason="reauth_successful")

        return self.async_show_form(
            step_id="reauth_local",
            data_schema=REAUTH_LOCAL_SCHEMA,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Allow reconfiguring host, ports, name, or PIN without deleting entities."""
        entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        if entry is None:
            return self.async_abort(reason="unknown")

        entry_type = entry.data.get(CONF_TYPE)
        old_custom_name = str(entry.data.get(CONF_NAME, "")).strip()
        errors: dict[str, str] = {}

        def _prepare_name_resync(new_custom_name: str) -> None:
            if new_custom_name != old_custom_name:
                domain_data = self.hass.data.setdefault(DOMAIN, {})
                domain_data[f"{entry.entry_id}_resync_ids"] = True
                if old_custom_name:
                    dev_reg = dr.async_get(self.hass)
                    for dev in dr.async_entries_for_config_entry(
                        dev_reg, entry.entry_id
                    ):
                        if dev.name_by_user == old_custom_name:
                            dev_reg.async_update_device(dev.id, name_by_user=None)

        if entry_type == TYPE_PROXY:
            if user_input is not None:
                custom_name = str(user_input.get(CONF_NAME, "")).strip()
                _prepare_name_resync(custom_name)
                new_data: dict[str, Any] = {
                    CONF_TYPE: TYPE_PROXY,
                    CONF_LISTEN_HOST: user_input[CONF_LISTEN_HOST],
                    CONF_LISTEN_PORT: user_input[CONF_LISTEN_PORT],
                    CONF_CLOUD_HOST: user_input[CONF_CLOUD_HOST],
                    CONF_CLOUD_PORT: user_input[CONF_CLOUD_PORT],
                    CONF_PIN: user_input[CONF_PIN],
                }
                if custom_name:
                    new_data[CONF_NAME] = custom_name
                self.hass.config_entries.async_update_entry(
                    entry,
                    title=custom_name or f"Risco Proxy ({user_input[CONF_LISTEN_PORT]})",
                    data=new_data,
                )
                await self.hass.config_entries.async_reload(entry.entry_id)
                return self.async_abort(reason="reconfigure_successful")

            schema = probatio.Schema(
                {
                    probatio.Optional(
                        CONF_NAME, default=entry.data.get(CONF_NAME, "")
                    ): str,
                    probatio.Required(
                        CONF_LISTEN_HOST,
                        default=entry.data.get(CONF_LISTEN_HOST, DEFAULT_LISTEN_HOST),
                    ): str,
                    probatio.Required(
                        CONF_LISTEN_PORT,
                        default=entry.data.get(CONF_LISTEN_PORT, DEFAULT_LISTEN_PORT),
                    ): int,
                    probatio.Required(
                        CONF_CLOUD_HOST,
                        default=entry.data.get(CONF_CLOUD_HOST, DEFAULT_CLOUD_HOST),
                    ): str,
                    probatio.Required(
                        CONF_CLOUD_PORT,
                        default=entry.data.get(CONF_CLOUD_PORT, DEFAULT_CLOUD_PORT),
                    ): int,
                    probatio.Required(
                        probatio.Secret(CONF_PIN),
                        default=entry.data.get(CONF_PIN, ""),
                    ): str,
                }
            )
            return self.async_show_form(step_id="reconfigure", data_schema=schema)

        if entry_type == TYPE_LOCAL:
            if user_input is not None:
                custom_name = str(user_input.get(CONF_NAME, "")).strip()
                _prepare_name_resync(custom_name)
                new_data = {
                    **entry.data,
                    CONF_HOST: user_input[CONF_HOST],
                    CONF_PORT: user_input[CONF_PORT],
                    CONF_PIN: user_input[CONF_PIN],
                }
                if custom_name:
                    new_data[CONF_NAME] = custom_name
                else:
                    new_data.pop(CONF_NAME, None)
                self.hass.config_entries.async_update_entry(
                    entry,
                    title=custom_name or entry.title,
                    data=new_data,
                )
                await self.hass.config_entries.async_reload(entry.entry_id)
                return self.async_abort(reason="reconfigure_successful")

            schema = probatio.Schema(
                {
                    probatio.Optional(
                        CONF_NAME, default=entry.data.get(CONF_NAME, "")
                    ): str,
                    probatio.Required(
                        CONF_HOST, default=entry.data.get(CONF_HOST, "127.0.0.1")
                    ): str,
                    probatio.Required(
                        CONF_PORT, default=entry.data.get(CONF_PORT, 1000)
                    ): int,
                    probatio.Required(
                        probatio.Secret(CONF_PIN),
                        default=entry.data.get(CONF_PIN, ""),
                    ): str,
                }
            )
            return self.async_show_form(step_id="reconfigure", data_schema=schema)

        # Cloud entry reconfigure
        if user_input is not None:
            try:
                info = await validate_cloud_input(self.hass, user_input)
            except CannotConnectError:
                errors["base"] = "cannot_connect"
            except UnauthorizedError:
                errors["base"] = "invalid_auth"
            except Exception:
                _LOGGER.exception("Unexpected exception")
                errors["base"] = "unknown"
            else:
                self.hass.config_entries.async_update_entry(
                    entry,
                    title=info["title"],
                    data=user_input,
                    unique_id=user_input[CONF_USERNAME],
                )
                await self.hass.config_entries.async_reload(entry.entry_id)
                return self.async_abort(reason="reconfigure_successful")

        schema = probatio.Schema(
            {
                probatio.Required(
                    CONF_USERNAME, default=entry.data.get(CONF_USERNAME, "")
                ): str,
                probatio.Required(
                    probatio.Secret(CONF_PASSWORD),
                    default=entry.data.get(CONF_PASSWORD, ""),
                ): str,
                probatio.Required(
                    probatio.Secret(CONF_PIN),
                    default=entry.data.get(CONF_PIN, ""),
                ): str,
            }
        )
        return self.async_show_form(
            step_id="reconfigure", data_schema=schema, errors=errors
        )

    async def async_step_local(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Configure a local based alarm."""
        errors: dict[str, str] = {}
        if user_input is not None:
            custom_name = str(user_input.get(CONF_NAME, "")).strip()
            entry_input = {k: v for k, v in user_input.items() if k != CONF_NAME}
            if custom_name:
                entry_input[CONF_NAME] = custom_name
            try:
                info = await validate_local_input(self.hass, entry_input)
            except CannotConnectError as ex:
                _LOGGER.debug("Cannot connect", exc_info=ex)
                errors["base"] = "cannot_connect"
            except UnauthorizedError:
                errors["base"] = "invalid_auth"
            except Exception:
                _LOGGER.exception("Unexpected exception")
                errors["base"] = "unknown"
            else:
                await self.async_set_unique_id(info["title"])
                self._abort_if_unique_id_configured()

                return self.async_create_entry(
                    title=custom_name or info["title"],
                    data={
                        **entry_input,
                        CONF_TYPE: TYPE_LOCAL,
                        CONF_COMMUNICATION_DELAY: info["comm_delay"],
                    },
                )

        return self.async_show_form(
            step_id="local", data_schema=LOCAL_SCHEMA, errors=errors
        )


class RiscoOptionsFlowHandler(OptionsFlow):
    """Handle a Risco options flow."""

    def __init__(self, config_entry: RiscoConfigEntry) -> None:
        """Initialize."""
        self._data = {**DEFAULT_OPTIONS, **config_entry.options}

    def _options_schema(self) -> probatio.Schema:
        self._data = {**DEFAULT_ADVANCED_OPTIONS, **self._data}
        return probatio.Schema(
            {
                probatio.Required(
                    CONF_CODE_ARM_REQUIRED, default=self._data[CONF_CODE_ARM_REQUIRED]
                ): bool,
                probatio.Required(
                    CONF_CODE_DISARM_REQUIRED,
                    default=self._data[CONF_CODE_DISARM_REQUIRED],
                ): bool,
                probatio.Required(CONF_MORE_OPTIONS): section(
                    probatio.Schema(
                        {
                            probatio.Required(
                                CONF_CONCURRENCY,
                                default=self._data[CONF_CONCURRENCY],
                            ): int,
                        }
                    ),
                    SectionConfig(collapsed=True),
                ),
            }
        )

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage the options."""
        if user_input is not None:
            more_options = user_input.pop(CONF_MORE_OPTIONS, {})
            user_input.update(more_options)
            self._data = {**self._data, **user_input}
            return await self.async_step_risco_to_ha()

        return self.async_show_form(step_id="init", data_schema=self._options_schema())

    async def async_step_risco_to_ha(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Map Risco states to HA states."""
        if user_input is not None:
            self._data[CONF_RISCO_STATES_TO_HA] = user_input
            return await self.async_step_ha_to_risco()

        risco_to_ha = self._data[CONF_RISCO_STATES_TO_HA]
        options = probatio.Schema(
            {
                probatio.Required(
                    risco_state, default=risco_to_ha[risco_state]
                ): probatio.In(HA_STATES)
                for risco_state in RISCO_STATES
            }
        )

        return self.async_show_form(step_id="risco_to_ha", data_schema=options)

    async def async_step_ha_to_risco(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Map HA states to Risco states."""
        if user_input is not None:
            self._data[CONF_HA_STATES_TO_RISCO] = user_input
            return self.async_create_entry(title="", data=self._data)

        options = {}
        risco_to_ha = self._data[CONF_RISCO_STATES_TO_HA]
        # we iterate over HA_STATES, instead of set(self._risco_to_ha.values())
        # to ensure a consistent order
        for ha_state in HA_STATES:
            if ha_state not in risco_to_ha.values():
                continue

            values = [
                risco_state
                for risco_state in RISCO_STATES
                if risco_to_ha[risco_state] == ha_state
            ]
            current = self._data[CONF_HA_STATES_TO_RISCO].get(ha_state)
            if current not in values:
                current = values[0]
            options[probatio.Required(ha_state, default=current)] = probatio.In(values)

        return self.async_show_form(
            step_id="ha_to_risco", data_schema=probatio.Schema(options)
        )
