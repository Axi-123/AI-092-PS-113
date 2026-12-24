"""Review cases for BR-01 and BR-04 rate card imports."""

from decimal import Decimal

import pytest

from src.addons import load_transport_rates_csv
from src.fees import load_fee_cards_csv


@pytest.mark.parametrize("loader,header,row,column", [
    (load_fee_cards_csv, "grade,tuition,development,lab,activity,exam", "6,60000,10000,0,0,0", "tuition"),
    (load_transport_rates_csv, "zone,monthly_rate", "B,2400", "monthly_rate"),
])
@pytest.mark.parametrize("case", ["duplicate", "normalized", "extra", "short", "blank"])
def test_malformed_rate_card(tmp_path, loader, header, row, column, case):
    path = tmp_path / "rates.csv"
    if case in ("duplicate", "normalized"):
        header += "," + (column if case == "duplicate" else f" {column.upper()} ")
        row += ",1"
        error = "duplicate column.*" + column
    elif case == "blank":
        header += ", "
        row += ",1"
        error = "blank column"
    else:
        row = row + ",1" if case == "extra" else row.rsplit(",", 1)[0]
        error = "line 2"
    path.write_text(f"{header}\n{row}\n", encoding="utf-8")
    with pytest.raises(ValueError, match=error):
        loader(path)


def test_valid_reordered_card_with_optional_currency(tmp_path):
    path = tmp_path / "fees.csv"
    path.write_text(
        ' Tuition ,GRADE,development,lab,activity,exam,currency\n\n"60,000",6,10000,0,0,0,INR\n',
        encoding="utf-8-sig",
    )
    assert load_fee_cards_csv(path)["6"].tuition == Decimal("60000")
