"""USSD menu handler for Africa's Talking callbacks."""

from __future__ import annotations

from apps.agrobot.services import ContextBuilderService, USSDSessionService
from django.utils import translation
from django.utils.translation import gettext as _


class USSDHandler:
    """Build Africa's Talking `CON` / `END` responses from a text path."""

    def __init__(self):
        self.session_service = USSDSessionService
        self.context_service = ContextBuilderService

    @staticmethod
    def _con(message: str) -> str:
        return f"CON {message}"[:160]

    @staticmethod
    def _end(message: str) -> str:
        return f"END {message}"[:160]

    @staticmethod
    def _canonical_steps(text: str) -> list[str]:
        raw_steps = [part.strip() for part in str(text or "").split("*")]
        steps: list[str] = []
        for part in raw_steps:
            if not part:
                continue
            if part == "0":
                if steps:
                    steps.pop()
                continue
            steps.append(part)
        return steps

    @staticmethod
    def _main_menu() -> str:
        return _(
            "Welcome to Ulimi Connect\n"
            "1. My Payments\n"
            "2. My Listings\n"
            "3. Market Prices"
        )

    @staticmethod
    def _payments_menu() -> str:
        return _("Select option:\n1. Latest payment\n2. Payment history (last 3)\n0. Back")

    @staticmethod
    def _listings_menu() -> str:
        return _("Select option:\n1. Open listings\n2. Latest listing\n0. Back")

    @staticmethod
    def _market_menu() -> str:
        return _("Select crop:\n1. Maize\n2. Groundnuts\n3. Cassava\n0. Back")

    def _finish(self, session_id: str, message: str) -> str:
        self.session_service.clear_session(session_id)
        return self._end(message)

    def _continue(self, session_id: str, phone_number: str, steps: list[str], menu: str) -> str:
        self.session_service.save_session(
            session_id,
            {
                "phone_number": phone_number,
                "path": steps,
                "menu": menu.split("\n", 1)[0],
            },
        )
        return self._con(menu)

    def handle(self, session_id: str, phone_number: str, text: str) -> str:
        steps = self._canonical_steps(text)
        farmer = self.context_service.get_farmer_by_phone(phone_number)
        if farmer is None:
            self.session_service.clear_session(session_id)
            return self._end(
                _("Sorry, your number is not registered on Ulimi Connect. Contact your extension officer.")
            )

        session = self.session_service.get_session(session_id)
        if session and session.get("language"):
            translation.activate(session.get("language"))

        if not steps:
            return self._continue(session_id, phone_number, steps, self._main_menu())

        top_level = steps[0]

        if top_level == "1":
            if len(steps) == 1:
                return self._continue(session_id, phone_number, steps, self._payments_menu())
            if steps[1] == "1":
                return self._finish(session_id, self.context_service.get_latest_payment(farmer))
            if steps[1] == "2":
                return self._finish(session_id, self.context_service.get_payment_history(farmer))
            return self._continue(session_id, phone_number, ["1"], "Invalid option.\n" + self._payments_menu())

        if top_level == "2":
            if len(steps) == 1:
                return self._continue(session_id, phone_number, steps, self._listings_menu())
            if steps[1] == "1":
                return self._finish(session_id, self.context_service.get_open_listings(farmer))
            if steps[1] == "2":
                return self._finish(session_id, self.context_service.get_latest_listing(farmer))
            return self._continue(session_id, phone_number, ["2"], "Invalid option.\n" + self._listings_menu())

        if top_level == "3":
            if len(steps) == 1:
                return self._continue(session_id, phone_number, steps, self._market_menu())
            crop_map = {
                "1": "Maize",
                "2": "Groundnuts",
                "3": "Cassava",
            }
            commodity = crop_map.get(steps[1])
            if commodity:
                return self._finish(session_id, self.context_service.get_market_price(commodity))
            return self._continue(session_id, phone_number, ["3"], "Invalid option.\n" + self._market_menu())

        return self._continue(session_id, phone_number, [], "Invalid option.\n" + self._main_menu())