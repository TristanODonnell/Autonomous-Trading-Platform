from __future__ import annotations

import logging
from collections.abc import Callable

from autonomous_trading_platform.config.enums import TradingEnvironment
from autonomous_trading_platform.observability.swallowed_faults import record_swallowed_fault
from autonomous_trading_platform.safety.environment_policy import (
    EnvironmentIsolationError,
    EnvironmentSafetyPolicy,
)
from autonomous_trading_platform.safety.errors import (
    BuildGateDisabledError,
    ConfigGateDisabledError,
    LiveTradingBlockedError,
    SafetyError,
)
from autonomous_trading_platform.safety.services.kill_switch_service import (
    KillSwitchService,
)
from autonomous_trading_platform.safety.services.runtime_gate_service import (
    RuntimeGateService,
)

logger = logging.getLogger(__name__)

# A gate saying "no". Anything else caught below is a fault (a failed read, a bug):
# the gate still reads closed, and the fault is logged and counted.
_GATE_SAYS_NO: tuple[type[Exception], ...] = (SafetyError, EnvironmentIsolationError)


class LiveTradingGateService:
    """
    Coordinate all required live-trading safety gates.

    Live trading is permitted only when:
    - environment/build/config policy allows it
    - target account is allowlisted
    - runtime gate is armed
    - kill switch is not enabled
    """

    def __init__(
        self,
        environment_policy: EnvironmentSafetyPolicy,
        runtime_gate_service: RuntimeGateService,
        kill_switch_service: KillSwitchService,
    ) -> None:
        self.environment_policy = environment_policy
        self.runtime_gate_service = runtime_gate_service
        self.kill_switch_service = kill_switch_service

    def assert_live_trading_allowed(self, account_id: str) -> None:
        """
        Raise if live trading is not currently permitted for the given account.
        """
        settings = self.environment_policy.settings

        if settings.trading_environment is not TradingEnvironment.LIVE:
            raise LiveTradingBlockedError(
                "Live trading gate check called while trading environment is not LIVE."
            )

        try:
            self.environment_policy.assert_environment_allowed()
            self.environment_policy.assert_account_allowed(account_id)
        except EnvironmentIsolationError as exc:
            message = str(exc)

            if "modules are not included in this build" in message:
                raise BuildGateDisabledError(message) from exc

            if "requires ENABLE_LIVE_TRADING=true" in message:
                raise ConfigGateDisabledError(message) from exc

            raise LiveTradingBlockedError(message) from exc

        self.runtime_gate_service.assert_runtime_gate_open()
        self.kill_switch_service.assert_not_enabled()

    def can_trade_live(self, account_id: str) -> bool:
        """
        Return True if live trading is allowed, else False.
        """
        return self._passes("all_gates", lambda: self.assert_live_trading_allowed(account_id))

    def get_gate_status(self, account_id: str) -> dict[str, bool]:
        """
        Return per-gate pass/fail status for inspection/CLI use.
        """
        build_and_config_ok = self._passes(
            "build_and_config", self.environment_policy.assert_environment_allowed
        )
        account_ok = self._passes(
            "account", lambda: self.environment_policy.assert_account_allowed(account_id)
        )
        runtime_ok = self._passes("runtime", self.runtime_gate_service.assert_runtime_gate_open)
        kill_switch_ok = self._passes("kill_switch", self.kill_switch_service.assert_not_enabled)

        return {
            "build_and_config_ok": build_and_config_ok,
            "account_ok": account_ok,
            "runtime_ok": runtime_ok,
            "kill_switch_ok": kill_switch_ok,
            "overall_ok": (build_and_config_ok and account_ok and runtime_ok and kill_switch_ok),
        }

    @staticmethod
    def _passes(gate: str, check: Callable[[], None]) -> bool:
        """
        Run one gate check. Any exception closes the gate (fail closed).

        A gate refusing is the gate working and is not logged here. An exception
        that is not a gate refusal means the gate could not be read; it is closed
        all the same, and reported, so an outage does not look like "disarmed".
        """
        try:
            check()
        except _GATE_SAYS_NO:
            return False
        except Exception as exc:
            record_swallowed_fault(
                logger,
                "live_trading_gate.check_errored_gate_closed",
                component="safety.live_trading_gate",
                exc=exc,
                gate=gate,
            )
            return False
        return True
