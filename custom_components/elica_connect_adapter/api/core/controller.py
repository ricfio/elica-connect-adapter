"""Async Controller (framework-agnostic)."""

import logging
from collections.abc import Awaitable, Callable
from functools import wraps
from typing import Any, ParamSpec, TypeVar

from aiohttp import ClientConnectionError, ClientResponseError

from ..core.constants import (
    MQTT_HOST,
    MQTT_KEEPALIVE,  # noqa: TID252
    MQTT_PORT,
    MQTT_TLS,
    MQTT_TOPIC_FORMAT,
)
from ..domain import Capability, Device  # noqa: TID252
from ..interfaces import (
    MqttClientInterface,  # noqa: TID252
    OnMqttConnectionCallback,
    OnMqttMessageCallback,
    RestClientInterface,
)
from .auth import AuthProviderAuthenticationError, AuthProviderBase

_LOGGER = logging.getLogger(__name__)


class ApiAuthenticationError(Exception):
    """Authentication was rejected by the Elica API."""


class ApiConnectionError(Exception):
    """The Elica API could not be reached."""


P = ParamSpec("P")
R = TypeVar("R")


def handle_network_errors(
    action: str,
) -> Callable[[Callable[..., Awaitable[R]]], Callable[..., Awaitable[R | None]]]:
    """Decorator for consistent async network error handling."""

    def decorator(func: Callable[P, Awaitable[R]]):
        @wraps(func)
        async def wrapper(self, *args: P.args, **kwargs: P.kwargs) -> R | None:
            try:
                return await func(self, *args, **kwargs)  # type: ignore
            except ClientResponseError as e:
                _LOGGER.error("%s failed: HTTP %d - %s", action, e.status, e.message)
            except ClientConnectionError as e:
                _LOGGER.error("%s failed: %s", action, e)
            except TimeoutError:
                _LOGGER.error("%s failed: Timeout", action)
            return None

        return wrapper

    return decorator


class Controller:
    """Asynchronous, framework-independent controller."""

    def __init__(
        self,
        auth_provider: AuthProviderBase,
        rest_client: RestClientInterface,
        mqtt_client: MqttClientInterface,
        command_timeout: int = 30000,
    ) -> None:
        """Initialize controller."""
        self.auth_provider = auth_provider
        self.rest = rest_client
        self._mqtt_subscriber = mqtt_client
        self._command_timeout = command_timeout

    # --------------------------
    #  Helpers
    # --------------------------

    async def _invalidate_auth(self) -> None:
        await self.auth_provider.clear_tokens()

    async def _ensure_mqtt_initialized(self):
        """Ensure MQTT client is initialized."""
        auth = await self.auth_provider.get_auth()
        if auth is None:
            raise RuntimeError("Auth data missing")

        if auth.get("mqtt_usr") and auth.get("mqtt_psw"):
            await self._mqtt_subscriber.initialize(
                hostname=MQTT_HOST,
                port=MQTT_PORT,
                identifier=auth["mqtt_usr"],
                username=auth["mqtt_usr"],
                password=auth["mqtt_psw"],
                tls=MQTT_TLS,
                keepalive=MQTT_KEEPALIVE,
            )

    # --------------------------
    #  Authentication
    # --------------------------

    async def login(self) -> str | None:
        """Authenticate and Return the access token."""
        try:
            access_token = await self.auth_provider.ensure_authenticated()
        except ClientResponseError as err:
            if err.status in (400, 401, 403):
                raise ApiAuthenticationError from err
            raise ApiConnectionError from err
        except (ClientConnectionError, TimeoutError) as err:
            raise ApiConnectionError from err
        except AuthProviderAuthenticationError as err:
            raise ApiAuthenticationError from err

        _LOGGER.info("Login success")
        return access_token

    @handle_network_errors("Logout")
    async def logout(self) -> None:
        """Logout the client."""
        await self._invalidate_auth()
        _LOGGER.info("Logout success")

    async def is_logged_in(self) -> bool:
        """Return True if authenticated."""
        return await self.auth_provider.is_authenticated()

    # --------------------------
    #  REST endpoints
    # --------------------------

    async def get_account(self) -> dict[str, Any]:
        """Return the account information."""
        await self.auth_provider.ensure_authenticated()
        headers = await self.auth_provider.get_header_for_user_auth()
        return await self.rest.get("me", headers=headers)

    async def get_localized_content(self) -> dict[str, Any]:
        """Return the localized content."""
        headers = self.auth_provider.get_header_for_client_auth()
        return await self.rest.get("localizedContent", headers=headers)

    async def get_devices(self) -> list[Device]:
        """Return the list of devices associated with the account."""
        await self.auth_provider.ensure_authenticated()
        headers = await self.auth_provider.get_header_for_user_auth()

        json_list = await self.rest.get("devices", headers=headers)

        await Device.preload_products_data()
        return [Device.create_from_json(json) for json in json_list]

    async def get_device(self, device_id: str) -> Device:
        """Return the device information."""
        if not device_id:
            raise ValueError("Missing required parameter: device_id")

        await self.auth_provider.ensure_authenticated()
        headers = await self.auth_provider.get_header_for_user_auth()

        json = await self.rest.get(f"devices/{device_id}", headers=headers)
        await Device.preload_products_data()
        return Device.create_from_json(json)

    # --------------------------
    #  Device control
    # --------------------------

    def _get_command_capabilities(
        self, speed: int, boost: bool, airmatic: bool
    ) -> dict[str, int]:
        fan = speed >= 1 and speed <= 3
        boost = boost and fan

        mode = 0
        if fan:
            mode += 1
        if boost:
            mode += 4
        if airmatic:
            mode += 32

        capabilities = {Capability.FAN_MODE: mode}
        if not boost:
            capabilities[Capability.FAN_SPEED] = speed
        return capabilities

    async def get_airmatic_state(self, device_id: str) -> bool:
        """Return the Airmatic state for the device."""
        device = await self.get_device(device_id)
        return device.state.airmatic

    async def get_fan_speed(self, device_id: str) -> int:
        """Return the fan speed for the device."""
        device = await self.get_device(device_id)
        return device.state.fan_speed

    async def get_fan_boost(self, device_id: str) -> bool:
        """Return the fan boost state for the device."""
        device = await self.get_device(device_id)
        return device.state.fan_boost

    async def get_light_brightness(self, device_id: str) -> int:
        """Return the light brightness for the device."""
        device = await self.get_device(device_id)
        return device.state.light_brightness

    async def set_fan_mode(
        self,
        device: Device,
        airmatic: bool,
        speed: int,
        boost: bool,
    ) -> bool:
        """Set the fan mode for the device."""
        capabilities = self._get_command_capabilities(speed, boost, airmatic)
        await self.auth_provider.ensure_authenticated()
        headers = await self.auth_provider.get_header_for_user_auth()

        data = await self.rest.post(
            f"devices/{device.uid}/commands",
            json={
                "async": True,
                "capabilities": capabilities,
                "name": "capabilities",
                "type": device.device_type or "Hood",
                "timeout": self._command_timeout,
            },
            headers=headers,
        )
        return data["status"] == "accepted"

    async def set_fan_speed(
        self, device: Device, speed: int, boost: bool = False
    ) -> bool:
        """Set the fan speed for the device."""
        if not (0 <= speed <= 3):
            raise ValueError("Speed must be between 0 and 3")

        return await self.set_fan_mode(device, device.state.airmatic, speed, boost)

    async def toggle_airmatic(
        self, device: Device, enabled: bool | None = None
    ) -> bool:
        """Toggle the Airmatic mode for the device."""
        return await self.set_fan_mode(
            device,
            enabled if enabled is not None else not device.state.airmatic,
            device.state.fan_speed,
            device.state.fan_boost,
        )

    async def toggle_boost(self, device: Device, enabled: bool | None = None) -> bool:
        """Toggle the Boost mode for the device."""
        boost = enabled if enabled is not None else not device.state.fan_boost
        speed = (
            3
            if boost
            else (device.state.fan_speed if device.state.fan_speed > 0 else 3)
        )
        return await self.set_fan_mode(
            device,
            device.state.airmatic,
            speed,
            boost,
        )

    async def set_light_brightness(self, device: Device, brightness: int) -> bool:
        """Set the light brightness for the device."""
        if not (0 <= brightness <= 100):
            raise ValueError("Brightness must be between 0 and 100")

        await self.auth_provider.ensure_authenticated()
        headers = await self.auth_provider.get_header_for_user_auth()

        data = await self.rest.post(
            f"devices/{device.uid}/commands",
            json={
                "async": True,
                "capabilities": {Capability.LIGHT_BRIGHTNESS: brightness},
                "name": "capabilities",
                "type": device.device_type or "Hood",
                "timeout": self._command_timeout,
            },
            headers=headers,
        )
        return data["status"] == "accepted"

    async def set_fan_shutoff_timer(self, device: Device, minutes: int) -> bool:
        """Set or stop the fan shut-off timer."""
        if not (0 <= minutes <= 180):
            raise ValueError("Shut-off timer must be between 0 and 180 minutes")

        await self.auth_provider.ensure_authenticated()
        headers = await self.auth_provider.get_header_for_user_auth()

        data = await self.rest.post(
            f"devices/{device.uid}/commands",
            json={
                "async": True,
                "capabilities": {Capability.FAN_SHUTOFF_TIMER: minutes},
                "name": "capabilities",
                "type": device.device_type or "Hood",
                "timeout": self._command_timeout,
            },
            headers=headers,
        )
        return data["status"] == "accepted"

    async def reset_filter(self, device: Device, filter_id: int) -> None:
        """Mark a device filter as clean."""
        await self.auth_provider.ensure_authenticated()
        headers = await self.auth_provider.get_header_for_user_auth()

        await self.rest.post(
            f"devices/{device.uid}/resetFilter?filterId={filter_id}",
            json={},
            headers=headers,
        )

    async def toggle_light(self, device: Device, value: bool | None = None) -> bool:
        """Toggle the light for the device."""
        if value is None:
            value = not device.state.light_on

        brightness = 0 if not value else (device.state.light_brightness or 100)
        return await self.set_light_brightness(device, brightness)

    # async def listen(self, callback: Callable[[str, Any], None]):
    async def listen(
        self,
        callback: OnMqttMessageCallback,
        on_connection: OnMqttConnectionCallback | None = None,
    ):
        """Start listening for device updates via MQTT."""
        await self._ensure_mqtt_initialized()

        devices = await self.get_devices()
        cuids = [device.cuid for device in devices if device.cuid]
        topics = [MQTT_TOPIC_FORMAT.format(CUID=cuid) for cuid in cuids]
        _LOGGER.debug("Listening for updates from %s devices", len(topics))
        try:
            await self._mqtt_subscriber.start(
                topics=topics,
                on_message=callback,
                on_connection=on_connection,
            )
        except KeyboardInterrupt:
            _LOGGER.info("Keyboard interrupt received, stopping MQTT client...")
        # finally:
        # await self.mqtt.stop()

    async def stop_listening(self) -> None:
        """Stop the MQTT listener and release its broker connection."""
        await self._mqtt_subscriber.stop()
