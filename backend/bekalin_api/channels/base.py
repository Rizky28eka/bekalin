from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class InboundText:
    provider_message_id: str
    phone: str
    text: str


class Channel(Protocol):
    def send_text(self, phone: str, text: str) -> None: ...
    def send_template(self, phone: str, text: str) -> None: ...
