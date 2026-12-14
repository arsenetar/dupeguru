from hscommon.gui.column import Column, Columns
from hscommon.testutil import CallLogger


class PrefAccess:
    def __init__(self, values=None):
        self.values = dict(values or {})

    def get_default(self, key, fallback_value):
        return self.values.get(key, fallback_value)

    def set_default(self, key, value):
        self.values[key] = value


class Table:
    COLUMNS = [Column("name", "Name"), Column("size", "Size", optional=True)]


SAVED = {
    "Table.Columns.name": {"index": 1, "width": 250},
    "Table.Columns.size": {"index": 0, "width": 80, "visible": False},
}


def test_save_before_restore_keeps_saved_attributes():
    # A table whose view was never set, because the GUI failed while building it, must not
    # replace the saved widths and visibility with its placeholders.
    prefs = PrefAccess(SAVED)
    columns = Columns(Table(), prefaccess=prefs, savename="Table")
    columns.save_columns()
    assert prefs.values == SAVED


def test_save_after_restore_writes_attributes():
    prefs = PrefAccess(SAVED)
    columns = Columns(Table(), prefaccess=prefs, savename="Table")
    columns.view = CallLogger()
    assert columns.column_width("name") == 250
    assert not columns.column_is_visible("size")
    columns.resize_column("name", 300)
    columns.save_columns()
    assert prefs.values["Table.Columns.name"] == {"index": 1, "width": 300}
    assert prefs.values["Table.Columns.size"] == {"index": 0, "width": 80, "visible": False}


def test_save_after_restore_with_nothing_saved():
    prefs = PrefAccess()
    columns = Columns(Table(), prefaccess=prefs, savename="Table")
    columns.view = CallLogger()
    columns.save_columns()
    assert prefs.values["Table.Columns.size"] == {"index": 1, "width": 0, "visible": True}
