import pytest

from .fakes import FakePorts


class WhisperPorts(FakePorts):
    """FakePorts, also keeping whom each whisper went to."""
    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.whispered = []

    async def say(self, guid, channel, text, *, to_guid=0, **kw):
        assert (channel == "whisper") == bool(to_guid), "a whisper names its reader, and only a whisper"
        said = await super().say(guid, channel, text, **kw)
        if said and to_guid:
            self.whispered.append((guid, to_guid, text))
        return said


@pytest.fixture
def fake(tmp_path, clock):
    ports = WhisperPorts(tmp_path, clock)
    try:
        yield ports
    finally:
        ports.close()
