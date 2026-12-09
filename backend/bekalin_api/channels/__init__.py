from bekalin_api.channels.base import Channel, InboundText
from bekalin_api.channels.simulator import SimulatorChannel
from bekalin_api.channels.whatsapp import WhatsAppCloudChannel

__all__ = ["Channel", "InboundText", "SimulatorChannel", "WhatsAppCloudChannel", "get_channel"]

_simulator = SimulatorChannel()


def get_simulator() -> SimulatorChannel:
    return _simulator


def get_channel() -> Channel:
    """Kanal keluar. WhatsApp hanya aktif bila dinyalakan lewat konfigurasi; selain itu simulator."""
    from bekalin_api.config import get_settings

    s = get_settings()
    if s.whatsapp_enabled:
        return WhatsAppCloudChannel(
            token=s.whatsapp_token,
            phone_number_id=s.whatsapp_phone_number_id,
            template_name=s.whatsapp_template_name,
            template_language=s.whatsapp_template_language,
        )
    return _simulator
