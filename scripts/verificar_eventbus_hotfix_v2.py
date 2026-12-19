from __future__ import annotations

import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / 'nucleo'
sys.path.insert(0, str(CORE))

from event_bus import AlfredEvent, EventBus  # noqa: E402


def main() -> None:
    logger = logging.getLogger('alfred-test')
    bus1 = EventBus(logger)
    assert bus1.logger is logger
    assert bus1.caminho.name == 'eventos_alfred.jsonl'

    explicit = ROOT / 'tmp_events.jsonl'
    bus2 = EventBus(logger, explicit, 20)
    assert bus2.logger is logger
    assert bus2.caminho == explicit
    assert bus2._eventos.maxlen == 20

    bus3 = EventBus(explicit)
    assert bus3.caminho == explicit

    ev = AlfredEvent('BootTest', origem='test', payload={'ok': True})
    got = []
    bus1.subscribe('BootTest', got.append)
    returned = bus1.publish(ev)
    assert returned.evento == 'BootTest'
    assert got and got[0].evento == 'BootTest'

    print('OK: EventBus aceita EventBus(logger), EventBus(path) e a assinatura explícita.')


if __name__ == '__main__':
    main()
