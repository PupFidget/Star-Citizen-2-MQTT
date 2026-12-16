"""Main entry point for the Star Citizen Telemetry Home Assistant App."""

from __future__ import annotations

import asyncio
import logging
import signal
import sys
from typing import Any

from .config import AppConfig, load_config
from .ingress import IngressServer
from .mock_simulator import LocalMockSimulator
from .mqtt_publisher import MqttPublisher
from .privacy import configure_redacting_logging
from .ws_server import TelemetryWsServer

logger = logging.getLogger(__name__)


def _configure_logging(
    level_name: str,
    *,
    secrets: tuple[str, ...] = (),
    scrub_lan_ips: bool = False,
) -> None:
    configure_redacting_logging(level_name, secrets=secrets, scrub_lan_ips=scrub_lan_ips)


class TelemetryAppRunner:
    """Coordinates MQTT publisher, WebSocket server, Mock simulator, and Ingress UI."""

    def __init__(self, config: AppConfig, *, mqtt_client: Any | None = None) -> None:
        self._config = config
        self._stop_event = asyncio.Event()

        self.mock_simulator = LocalMockSimulator(
            on_frame=self._on_mock_frame,
            on_state_change=self._on_mock_state_change,
        )
        self.mqtt_publisher = MqttPublisher(
            config,
            on_command_dispatch=self._dispatch_command,
            mqtt_client=mqtt_client,
        )
        self.ws_server = TelemetryWsServer(
            config,
            on_hello=self._on_bridge_hello,
            on_telemetry=self._on_bridge_telemetry,
            on_status=self._on_bridge_status,
            on_config_update=self._on_bridge_config_update,
            on_command_ack=self.mqtt_publisher.handle_command_ack,
            on_disconnect=self._on_bridge_disconnect,
            mqtt_connected_fn=lambda: self.mqtt_publisher.is_connected,
            mock_mode_requested_fn=lambda: self.ingress_server.bridge_mock_requested,
        )
        self.ingress_server = IngressServer(
            config,
            self.mqtt_publisher,
            self.ws_server,
            self.mock_simulator,
        )

    async def _on_mock_frame(self, payload: dict[str, Any]) -> None:
        if not self.mock_simulator.is_running:
            return
        self.mqtt_publisher.handle_telemetry(payload, from_local_mock=True)
        entry = self.ingress_server.record_telemetry(payload)
        self.ingress_server.schedule_ui_update(history_entry=entry)

    def _on_mock_state_change(self, active: bool) -> None:
        self.mqtt_publisher.set_local_mock_active(active)
        self.ingress_server.schedule_ui_update()

    async def _on_bridge_hello(self, payload: dict[str, Any]) -> None:
        self.mqtt_publisher.handle_hello(payload)
        if self.mock_simulator.is_running:
            await self.mock_simulator.stop()
        self.ingress_server.schedule_ui_update()

    async def _on_bridge_telemetry(self, payload: dict[str, Any]) -> None:
        self.mqtt_publisher.handle_telemetry(payload, from_local_mock=False)
        entry = self.ingress_server.record_telemetry(payload)
        self.ingress_server.schedule_ui_update(history_entry=entry)

    async def _on_bridge_status(self, payload: dict[str, Any]) -> None:
        self.mqtt_publisher.handle_status(payload)
        self.ingress_server.schedule_ui_update()

    async def _on_bridge_config_update(self, payload: dict[str, Any]) -> None:
        self.mqtt_publisher.handle_config_update(payload)
        self.ingress_server.schedule_ui_update()

    async def _on_bridge_disconnect(self, reason: str) -> None:
        self.mqtt_publisher.handle_bridge_disconnect(reason)
        self.ingress_server.schedule_ui_update()

    async def _dispatch_command(self, command_payload: dict[str, Any]) -> bool | dict[str, Any]:
        if self.ws_server.is_connected:
            return await self.ws_server.send_command(command_payload)
        if self.mock_simulator.is_running:
            return await self.mock_simulator.apply_action(command_payload)
        return False

    async def start(self) -> None:
        loop = asyncio.get_running_loop()
        self.mqtt_publisher.set_event_loop(loop)
        logger.info("Starting Star Citizen 2 MQTT (SC2M) App v%s config=%s", self._config.app_version, self._config.redacted_dict())
        self.mqtt_publisher.start()
        await self.ws_server.start()
        await self.ingress_server.start()

    async def stop(self) -> None:
        logger.info("Shutting down Star Citizen 2 MQTT (SC2M) App")
        await self.mock_simulator.stop()
        await self.ingress_server.stop()
        await self.ws_server.stop()
        self.mqtt_publisher.stop()

    def request_stop(self) -> None:
        self._stop_event.set()

    async def run_forever(self) -> None:
        await self.start()
        try:
            await self._stop_event.wait()
        finally:
            await self.stop()


async def _async_main() -> None:
    config = load_config()
    _configure_logging(
        config.log_level,
        secrets=(config.ws_token, config.mqtt_password),
        scrub_lan_ips=config.scrub_lan_ips,
    )
    runner = TelemetryAppRunner(config)

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, runner.request_stop)
        except NotImplementedError:
            pass

    await runner.run_forever()


def main() -> None:
    try:
        asyncio.run(_async_main())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
