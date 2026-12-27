"""Låtsasfönster som avbryter ett moment när en viss text rapporteras."""


class CancelAt:
    """Avbryter när texten rapporteras."""

    def __init__(self, text):
        self.text, self.stop = text, False

    def show(self, _heading, text, _share, _now, _locked):
        self.stop = self.stop or self.text in text

    def wants_to_cancel(self):
        return self.stop
