from decimal import Decimal

import pytest

from voicebot.calculator import split_bill


@pytest.mark.parametrize(
    "args, insured, insurer",
    [
        ((1000, 300), 370, 630),  # data_description.md, case 02
        ((1200, 500), 570, 630),  # synthetic_leistungsabrechnung.pdf
        ((1200, 2500), 1200, 0),  # synthetic_leistungsabrechnung_v2.pdf
        ((200, 300), 200, 0),
        ((20000, 300), 1000, 19000),  # annual co-payment cap
        ((1000, 300, 300, 650), 50, 950),  # franchise used up, cap nearly reached
    ],
)
def test_split(args, insured, insurer):
    result = split_bill(*args)
    assert (result.insured, result.insurer) == (Decimal(insured), Decimal(insurer))


@pytest.mark.parametrize("args", [(-1, 300), (100, 300, 400), (100, 300, 0, 701), ("NaN", 300)])
def test_rejects_invalid(args):
    with pytest.raises(ValueError):
        split_bill(*args)
