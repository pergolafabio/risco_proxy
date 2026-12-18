"""The Risco integration."""

from asyncio import CancelledError
import logging

from pyrisco import (
    CannotConnectError,
    OperationError,
    RiscoCloud,
    RiscoLocal,
    UnauthorizedError,
)
from pyrisco.common import Partition, System, Zone

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import (
    CONF_HOST,
    CONF_NAME,
    CONF_PASSWORD,
    CONF_PIN,
    CONF_PORT,
    CONF_TYPE,
    CONF_USERNAME,
    EVENT_HOMEASSISTANT_STOP,
    Platform,
)
from homeassistant.core import Event, HomeAssistant
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    ConfigEntryNotReady,
)
from homeassistant.helpers import (
    config_validation as cv,
    device_registry as dr,
    entity_registry as er,
)
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import slugify

from .const import (
    CONF_CLOUD_HOST,
    CONF_CLOUD_PORT,
    CONF_COMMUNICATION_DELAY,
    CONF_CONCURRENCY,
    CONF_LISTEN_HOST,
    CONF_LISTEN_PORT,
    DEFAULT_CLOUD_HOST,
    DEFAULT_CLOUD_PORT,
    DEFAULT_CONCURRENCY,
    DEFAULT_LISTEN_HOST,
    DEFAULT_LISTEN_PORT,
    DOMAIN,
    SYSTEM_UPDATE_SIGNAL,
    TYPE_LOCAL,
    TYPE_PROXY,
)
from .proxy import RiscoProxyServer
from .coordinator import (
    RiscoDataUpdateCoordinator,
    RiscoEventsDataUpdateCoordinator,
    last_event_store,
)
from .models import CloudData, LocalData, RiscoConfigEntry, RiscoData
from .services import async_setup_services

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

PLATFORMS = [
    Platform.ALARM_CONTROL_PANEL,
    Platform.BINARY_SENSOR,
    Platform.SENSOR,
    Platform.SWITCH,
]
_LOGGER = logging.getLogger(__name__)
# pyrisco exposes timeout context as message text for this case.
CLOCK_TIMEOUT_ERROR_FRAGMENT = "Timeout in command: CLOCK"


def is_local(entry: RiscoConfigEntry) -> bool:
    """Return whether the entry represents an instance with local communication."""
    return entry.data.get(CONF_TYPE) in (TYPE_LOCAL, TYPE_PROXY)


def _sync_entity_ids(hass: HomeAssistant, entry: RiscoConfigEntry) -> None:
    """Ensure all entity IDs reflect the configured custom Name prefix."""
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    for entity_entry in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        # Skip entities where the user manually set a custom entity name override
        if entity_entry.name is not None:
            continue
        ent_name = entity_entry.original_name
        device = (
            dev_reg.async_get(entity_entry.device_id)
            if entity_entry.device_id
            else None
        )
        if device is not None and entity_entry.has_entity_name:
            dev_name = (device.name_by_user or device.name or "").strip()
            full_name = f"{dev_name} {ent_name}".strip() if ent_name else dev_name
        else:
            full_name = (ent_name or "").strip()

        if not full_name:
            continue
        desired_object_id = slugify(full_name)
        if not desired_object_id:
            continue
        desired_entity_id = f"{entity_entry.domain}.{desired_object_id}"
        if (
            desired_entity_id != entity_entry.entity_id
            and ent_reg.async_get(desired_entity_id) is None
        ):
            ent_reg.async_update_entity(
                entity_entry.entity_id, new_entity_id=desired_entity_id
            )
def zone_update_signal(zone_id: int) -> str:
    """Return a signal for the dispatch of a zone update."""
    return f"{DOMAIN}_zone_update_{zone_id}"


async def async_setup_entry(hass: HomeAssistant, entry: RiscoConfigEntry) -> None:
    """Set up Risco from a config entry."""
    if is_local(entry):
        await _async_setup_local_entry(hass, entry)
        return

    await _async_setup_cloud_entry(hass, entry)


async def _async_setup_local_entry(
    hass: HomeAssistant, entry: RiscoConfigEntry
) -> None:
    data = entry.data
    concurrency = entry.options.get(CONF_CONCURRENCY, DEFAULT_CONCURRENCY)

    proxy_server: RiscoProxyServer | None = None
    if data.get(CONF_TYPE) == TYPE_PROXY:
        listen_host = data.get(CONF_LISTEN_HOST, DEFAULT_LISTEN_HOST)
        listen_port = data.get(CONF_LISTEN_PORT, DEFAULT_LISTEN_PORT)
        host_label = f"{listen_host}:{listen_port}"
        proxy_key = f"{entry.entry_id}_proxy"
        domain_data = hass.data.setdefault(DOMAIN, {})
        proxy_server = domain_data.get(proxy_key)
        if proxy_server is None:
            proxy_server = RiscoProxyServer(
                listen_host=listen_host,
                listen_port=listen_port,
                cloud_host=data.get(CONF_CLOUD_HOST, DEFAULT_CLOUD_HOST),
                cloud_port=data.get(CONF_CLOUD_PORT, DEFAULT_CLOUD_PORT),
            )
            try:
                await proxy_server.start()
            except OSError as err:
                raise ConfigEntryNotReady(
                    f"Cannot bind port {listen_port} (already in use — stop the Add-on "
                    f"or other service using port {listen_port})"
                ) from err
            domain_data[proxy_key] = proxy_server
        host = "127.0.0.1"
        port = proxy_server.bridge_port
    else:
        host = data[CONF_HOST]
        port = data[CONF_PORT]
        host_label = f"{host}:{port}"

    risco = RiscoLocal(
        host,
        port,
        data[CONF_PIN],
        communication_delay=data.get(CONF_COMMUNICATION_DELAY, 0),
        concurrency=concurrency,
    )

    if hass.is_stopping:
        # A listener added now could miss the stop event.
        raise ConfigEntryNotReady

    async def _disconnect_at_stop(event: Event) -> None:
        # Entries are not unloaded at shutdown; this also stops a connect() in progress.
        await risco.disconnect()
        if proxy := hass.data.get(DOMAIN, {}).pop(f"{entry.entry_id}_proxy", None):
            await proxy.stop()

    entry.async_on_unload(
        hass.bus.async_listen(EVENT_HOMEASSISTANT_STOP, _disconnect_at_stop)
    )

    try:
        await risco.connect()
    except CannotConnectError as error:
        if proxy_server is not None and proxy_server._panel_writer is None:
            raise ConfigEntryNotReady(
                f"Waiting for Risco panel to connect on port {proxy_server.listen_port} "
                "(this can take up to 2 minutes)"
            ) from error
        raise ConfigEntryNotReady(
            f"Waiting for Risco panel / Proxy Add-on at {host_label} ({error})"
        ) from error
    except UnauthorizedError as error:
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN,
            translation_key="local_unauthorized",
        ) from error

    if entry.unique_id is None and risco.id:
        existing_ids = {
            e.unique_id
            for e in hass.config_entries.async_entries(DOMAIN)
            if e.entry_id != entry.entry_id and e.unique_id
        }
        if risco.id not in existing_ids:
            hass.config_entries.async_update_entry(entry, unique_id=risco.id)

    if proxy_server is not None:
        async def _stop_proxy() -> None:
            hass.data.get(DOMAIN, {}).pop(f"{entry.entry_id}_proxy", None)
            await proxy_server.stop()

        entry.async_on_unload(_stop_proxy)

    async def _error(error: Exception) -> None:
        if isinstance(error, ConnectionResetError):
            # ConnectionLostError is also a ConnectionResetError.
            # Also reload a connection lost before platform setup finishes.
            if hass.is_stopping or entry.state not in (
                ConfigEntryState.LOADED,
                ConfigEntryState.SETUP_IN_PROGRESS,
            ):
                return
            _LOGGER.warning(
                "Lost connection to Risco panel for entry %s (host: %s): %s",
                entry.title,
                host_label,
                error,
            )
            _LOGGER.debug("Disconnected from panel. Reloading integration")
            hass.config_entries.async_schedule_reload(entry.entry_id)
        elif isinstance(error, OperationError) and CLOCK_TIMEOUT_ERROR_FRAGMENT in str(
            error
        ):
            _LOGGER.warning(
                "Risco keep-alive timeout for entry %s (host: %s)",
                entry.title,
                host_label,
            )
        elif isinstance(error, OperationError):
            _LOGGER.warning(
                "Risco panel problem for entry %s (host: %s): %s",
                entry.title,
                host_label,
                error,
            )
        else:
            _LOGGER.error(
                "Error in Risco library",
                exc_info=error,
            )

    entry.async_on_unload(risco.add_error_handler(_error))

    async def _default(command: str, result: str, *params: list[str]) -> None:
        _LOGGER.debug(
            "Unhandled update from Risco library: %s, %s, %s", command, result, params
        )

    entry.async_on_unload(risco.add_default_handler(_default))

    local_data = LocalData(risco)

    async def _zone(zone_id: int, zone: Zone) -> None:
        _LOGGER.debug("Risco zone update for %d", zone_id)
        async_dispatcher_send(hass, zone_update_signal(zone_id))

    entry.async_on_unload(risco.add_zone_handler(_zone))

    async def _partition(partition_id: int, partition: Partition) -> None:
        _LOGGER.debug("Risco partition update for %d", partition_id)
        callback = local_data.partition_updates.get(partition_id)
        if callback:
            callback()

    entry.async_on_unload(risco.add_partition_handler(_partition))

    async def _system(system: System) -> None:
        _LOGGER.debug("Risco system update")
        async_dispatcher_send(hass, SYSTEM_UPDATE_SIGNAL)

    entry.async_on_unload(risco.add_system_handler(_system))

    entry.async_on_unload(entry.add_update_listener(_update_listener))

    entry.runtime_data = RiscoData(local_data=local_data)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    if entry.data.get(CONF_NAME) or hass.data.get(DOMAIN, {}).pop(
        f"{entry.entry_id}_resync_ids", False
    ):
        _sync_entity_ids(hass, entry)


async def _async_setup_cloud_entry(
    hass: HomeAssistant, entry: RiscoConfigEntry
) -> None:
    data = entry.data
    risco = RiscoCloud(data[CONF_USERNAME], data[CONF_PASSWORD], data[CONF_PIN])
    try:
        await risco.login(async_get_clientsession(hass))
    except CannotConnectError as error:
        raise ConfigEntryNotReady from error
    except UnauthorizedError as error:
        raise ConfigEntryAuthFailed from error

    coordinator = RiscoDataUpdateCoordinator(hass, entry, risco)
    await coordinator.async_config_entry_first_refresh()
    events_coordinator = RiscoEventsDataUpdateCoordinator(hass, entry, risco)

    entry.async_on_unload(entry.add_update_listener(_update_listener))

    entry.runtime_data = RiscoData(
        cloud_data=CloudData(
            coordinator=coordinator,
            events_coordinator=events_coordinator,
        )
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await events_coordinator.async_refresh()
    if entry.data.get(CONF_NAME) or hass.data.get(DOMAIN, {}).pop(
        f"{entry.entry_id}_resync_ids", False
    ):
        _sync_entity_ids(hass, entry)


async def async_unload_entry(hass: HomeAssistant, entry: RiscoConfigEntry) -> None:
    """Unload a config entry."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)
    if local_data := entry.runtime_data.local_data:
        try:
            await local_data.system.disconnect()
        except CancelledError:
            raise
        except Exception:
            _LOGGER.exception(
                "Failed to disconnect from local Risco panel for entry %s (host: %s)",
                entry.title,
                entry.data.get(CONF_HOST, "unknown"),
            )


async def async_remove_entry(hass: HomeAssistant, entry: RiscoConfigEntry) -> None:
    """Remove the stored last event timestamp and stop any pending proxy server."""
    if proxy_server := hass.data.get(DOMAIN, {}).pop(f"{entry.entry_id}_proxy", None):
        await proxy_server.stop()
    await last_event_store(hass, entry.entry_id).async_remove()


async def _update_listener(hass: HomeAssistant, entry: RiscoConfigEntry) -> None:
    """Handle options update."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the Risco integration services."""

    async_setup_services(hass)

    return True
