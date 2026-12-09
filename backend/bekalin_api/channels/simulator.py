class SimulatorChannel:
    """Kanal uji lokal: menyimpan pesan keluar di memori, tidak mengirim ke mana pun."""

    def __init__(self) -> None:
        self.outbox: list[tuple[str, str]] = []

    def send_text(self, phone: str, text: str) -> None:
        self.outbox.append((phone, text))

    def clear(self) -> None:
        self.outbox.clear()
