class SimulatorChannel:
    """Kanal uji lokal: menyimpan pesan keluar di memori, tidak mengirim ke mana pun."""

    def __init__(self) -> None:
        self.outbox: list[tuple[str, str]] = []
        self.templates: list[
            tuple[str, str]
        ] = []  # pesan yang dikirim sebagai templat (di luar jendela 24 jam)

    def send_text(self, phone: str, text: str) -> None:
        self.outbox.append((phone, text))

    def send_template(self, phone: str, text: str) -> None:
        self.outbox.append((phone, text))
        self.templates.append((phone, text))

    def clear(self) -> None:
        self.outbox.clear()
        self.templates.clear()
