from unittest.mock import Mock

import pytest

from app.narration import application, domain


def test_application_accepts_a_plain_port_and_skips_converted_chapters():
    port = Mock()
    voice = "fr-FR-Wavenet-G"
    chapters = [application.Chapter(voice, 12), application.Chapter(None, 97)]
    application.start_conversion(port, chapters, voice, 0, 1, None)
    application.start_conversion(port, chapters, voice, 0, 1, (voice, [1]))
    port.reserve_and_enqueue.assert_called_once_with(voice, [1], 97, azure=False)
    with pytest.raises(application.AlreadyConverting):
        application.start_conversion(port, chapters, "fr-FR-HenriNeural", 0, 1, (voice, [1]))


def test_separate_provisions_and_azure_pack_margin():
    assert domain.voice_budget(True, 0, 0) == 2.20
    assert domain.voice_budget(True, 600000, 200000) == 5.40
    assert domain.PRICES["azure"] / 100 * .718 - .25 > domain.voice_budget(False, 200000, 200000)


def test_rolling_limit_prevents_unbounded_provider_charges():
    with pytest.raises(ValueError, match="30 nouveaux"):
        domain.count_preview([1] * 30, 86400)
    assert domain.count_preview([1] * 30, 30 * 86400 + 1) == [30 * 86400 + 1]
