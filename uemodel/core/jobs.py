import itertools
import threading
import time


class Job:
    def __init__(self, job_id, title):
        self.id = job_id
        self.title = title
        self.state = "executando"
        self.total = 0
        self.done = 0
        self.message = ""
        self.result = None
        self.started = time.time()
        self.stopped = False
        self._lock = threading.Lock()

    def stop(self):
        self.stopped = True

    def set_total(self, total):
        with self._lock:
            self.total = total

    def advance(self, message=None, amount=1):
        with self._lock:
            self.done += amount
            if message is not None:
                self.message = message

    def snapshot(self):
        with self._lock:
            return {
                "id": self.id,
                "title": self.title,
                "state": self.state,
                "total": self.total,
                "done": self.done,
                "message": self.message,
                "result": self.result,
                "elapsed": round(time.time() - self.started, 1),
            }


class JobManager:
    def __init__(self, events):
        self._events = events
        self._jobs = {}
        self._ids = itertools.count(1)
        self._lock = threading.Lock()

    def start(self, title, worker):
        job = Job(next(self._ids), title)
        with self._lock:
            self._jobs[job.id] = job
        thread = threading.Thread(target=self._run, args=(job, worker), daemon=True)
        thread.start()
        return job.id

    def _run(self, job, worker):
        try:
            job.result = worker(job)
            job.state = "parado" if job.stopped else "concluido"
        except Exception as exc:
            job.state = "erro"
            job.message = str(exc)
            self._events.push("error", f"{job.title}: {exc}")

    def status(self, job_id):
        with self._lock:
            job = self._jobs.get(job_id)
        if job is None:
            raise ValueError("tarefa inexistente")
        return job.snapshot()

    def stop(self, job_id):
        with self._lock:
            job = self._jobs.get(job_id)
        if job is not None:
            job.stop()
