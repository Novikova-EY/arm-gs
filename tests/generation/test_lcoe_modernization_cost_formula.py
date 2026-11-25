from app.generation.services.lcoe_calculation_parameters import _populate_modernization_cost_row


def test_modernization_row_is_calculated_from_each_scenario_capital_investment():
    rows = [
        {
            "key": "1023",
            "source_rows": {"open": "1023", "closed": "2049"},
            "source_values": {"open-group": "100.9", "closed-group": "80"},
        },
        {
            "key": "1039",
            "source_rows": {"open": "1039", "closed": "2055"},
            "source_values": {},
            "display_values": {},
        },
    ]

    columns = [
        {"key": "open-group", "availability": "open"},
        {"key": "closed-group", "availability": "closed"},
    ]
    _populate_modernization_cost_row(rows, columns)

    modernization_row = rows[1]
    assert modernization_row["source_values"] == {
        "open-group": "60.54",
        "closed-group": "48",
    }
    assert modernization_row["display_values"] == {
        "open-group": "61",
        "closed-group": "48",
    }
