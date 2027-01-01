"""MQTT Subscriber AioMqtt."""

import asyncio
import logging
import ssl

from aiomqtt import Client, MqttError

from ...interfaces import (
    MqttClientInterface,  # noqa: TID252
    OnMqttConnectionCallback,
    OnMqttMessageCallback,
)

_LOGGER = logging.getLogger(__name__)
_LOGGER.setLevel(logging.DEBUG)


class MqttClientAiomqtt(MqttClientInterface):
    """MQTT Subscriber using AioMqtt."""

    def __init__(self) -> None:
        """Initialize the MQTT subscriber."""
        super().__init__()
        self._client: Client | None = None
        self._topics: list[str] = []
        self._on_message: OnMqttMessageCallback | None = None
        self._on_connection: OnMqttConnectionCallback | None = None
        self._task: asyncio.Task | None = None
        self._running: bool = False

    async def initialize(
        self,
        hostname: str,
        port: int,
        identifier: str,
        username: str,
        password: str,
        tls: bool = True,
        keepalive: int = 60,
    ) -> None:
        """Configure the MQTT client."""
        self.hostname = hostname
        self.port = port

        tls_context = None
        if tls:
            tls_context = await asyncio.to_thread(ssl.create_default_context)
            tls_context.check_hostname = True
            tls_context.verify_mode = ssl.CERT_REQUIRED

        self._client = Client(
            hostname=hostname,
            port=port,
            identifier=identifier,
            username=username,
            password=password,
            tls_context=tls_context,
            keepalive=keepalive,
        )  # type: ignore

        _LOGGER.info(
            f"MQTT client configured for {self.hostname}:{self.port} "
            f"(TLS={'on' if tls else 'off'}, keepalive={keepalive}s)"
        )

    async def start(
        self,
        topics: list[str],
        on_message: OnMqttMessageCallback,
        on_connection: OnMqttConnectionCallback | None = None,
    ) -> None:
        """Start subscription and message handling loop."""
        if self._running:
            _LOGGER.warning("MQTT subscriber already running")
            return

        if self._client is None:
            raise RuntimeError("Client not initialized. Call initialize() first.")

        if not topics:
            _LOGGER.warning("No MQTT topics to subscribe to")
            return

        self._topics = topics
        self._on_message = on_message
        self._on_connection = on_connection
        self._running = True
        self._task = asyncio.create_task(self._message_loop())

        _LOGGER.info("MQTT subscriber task started")

    async def _message_loop(self) -> None:  # noqa: C901
        """Handle MQTT connection, subscribe to topics, and dispatch messages.
        Automatically reconnects on MqttError with exponential backoff while running.
        """
        if self._client is None:
            _LOGGER.error("MQTT client not initialized in message loop")
            return

        reconnect_delay = 5
        max_reconnect = 60

        try:
            while self._running:
                try:
                    # connect with timeout
                    # async with asyncio.timeout(30):
                    _LOGGER.debug("Attempting MQTT connection...")
                    async with self._client as client:
                        _LOGGER.debug("MQTT connection established, subscribing...")
                        for topic in self._topics:
                            # Use QoS 1 (At Least Once) to guarantee delivery of control/telemetry messages.
                            # Revert: change qos=1 to qos=0 if QoS 1 causes message duplication or broker queues.
                            await client.subscribe(topic, qos=1)
                        _LOGGER.info(
                            "Connected to %s:%s and subscribed to %s topics",
                            self.hostname,
                            self.port,
                            len(self._topics),
                        )
                        if self._on_connection:
                            res = self._on_connection(True)
                            if asyncio.iscoroutine(res):
                                await res

                        # reset backoff after successful connection
                        reconnect_delay = 5

                        async for message in client.messages:  # type: ignore
                            if not self._running:
                                break
                            await self._handle_message(message)

                except asyncio.CancelledError:
                    _LOGGER.debug("MQTT message loop cancelled")
                    raise

                except TimeoutError:
                    if not self._running:
                        break
                    _LOGGER.warning(
                        "MQTT timeout; reconnecting in %s seconds", reconnect_delay
                    )
                    if self._on_connection:
                        res = self._on_connection(False)
                        if asyncio.iscoroutine(res):
                            await res
                    await asyncio.sleep(reconnect_delay)
                    reconnect_delay = min(reconnect_delay * 2, max_reconnect)

                except MqttError as err:
                    if not self._running:
                        break
                    _LOGGER.warning(
                        "MQTT error (%s); reconnecting in %s seconds",
                        type(err).__name__,
                        reconnect_delay,
                    )
                    if self._on_connection:
                        res = self._on_connection(False)
                        if asyncio.iscoroutine(res):
                            await res
                    await asyncio.sleep(reconnect_delay)
                    reconnect_delay = min(reconnect_delay * 2, max_reconnect)

                except Exception as err:
                    _LOGGER.error(
                        "Unexpected error in MQTT loop (%s)", type(err).__name__
                    )
                    if self._on_connection:
                        res = self._on_connection(False)
                        if asyncio.iscoroutine(res):
                            await res
                    await asyncio.sleep(reconnect_delay)
                    reconnect_delay = min(reconnect_delay * 2, max_reconnect)
        finally:
            if self._on_connection:
                try:
                    res = self._on_connection(False)
                    if asyncio.iscoroutine(res):
                        await res
                except Exception:
                    _LOGGER.exception("Error in on_connection callback during shutdown")

            # clean internal state after stopping
            self._on_message = None
            self._on_connection = None
            self._topics.clear()
            self._task = None
            _LOGGER.info("MQTT subscriber loop terminated")

    async def _handle_message(self, message) -> None:
        """Decode payload and call the callback."""
        if self._on_message:
            payload = message.payload.decode("utf-8", errors="replace")
            retain = getattr(message, "retain", False)
            try:
                result = self._on_message(message.topic.value, payload, retain)
            except TypeError:
                result = self._on_message(message.topic.value, payload)
            if asyncio.iscoroutine(result):
                await result

    async def stop(self) -> None:
        """Stop the subscriber safely."""
        if not self._running:
            _LOGGER.debug("MQTT subscriber already stopped")
            return

        self._running = False

        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                _LOGGER.debug("MQTT task cancelled successfully")
            except Exception as err:
                _LOGGER.warning(f"Error while stopping MQTT subscriber: {err}")
            finally:
                self._task = None

        # clean internal state
        self._on_message = None
        self._topics.clear()

        _LOGGER.info("MQTT subscriber stopped")
