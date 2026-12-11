from ..core.events import EventLog
from ..core.jobs import JobManager
from ..core.settings import Settings
from ..paths import ensure_dirs
from ..ue.library import Library


class Core:
    def __init__(self):
        ensure_dirs()
        self.settings = Settings()
        self.events = EventLog()
        self.jobs = JobManager(self.events)
        self.library = Library(self.settings, self.events)

    def shutdown(self):
        self.library.unmount_all()
