# -*- coding: utf-8 -*-
# This file is part of McIndi's Automated Solutions Tool (MAST).
#
# SPDX-License-Identifier: BUSL-1.1
# MAST is licensed under the Business Source License 1.1. The LICENSE
# file of its distribution has the terms and the Additional Use Grant.
#
# Copyright 2015-2026, McIndi Solutions, All rights reserved.
"""
Chaos tests of the job queue: real worker processes (`mast worker`)
share one job database while the test kills them (SIGKILL) at random,
or takes the database away, and the queue must keep its promises
(`mast.jobs.queue`):

* Each job ends: it succeeded, or it was lost because its worker died.
* No job runs twice, and no two jobs hold one device at the same time.
* The jobs that no killed worker held succeed, but for a job that a
  worker that was not killed could not keep for a whole lease: that
  worker reports it as lost and stops it. The workers that were not
  killed are still running when the database comes back.

The jobs are `conformance.hold`, which writes when it starts and ends
with each device in a file that the test reads.

The bounded load test uses the same workers and device log. It waits
for every job to succeed with no duplicate or overlapping use.

These tests take minutes. Run them with

    MAST_CHAOS=1 uv run pytest mast/testsuite/chaos

and set MAST_TEST_JOBS_DB_URL to run them against PostgreSQL too. To
take PostgreSQL away, the test pauses its container:
MAST_CHAOS_PG_CONTAINER names it (podman or docker, see
MAST_TEST_CONTAINER_RUNTIME). MAST_CHAOS_SEED reuses the random inputs,
and MAST_CHAOS_ARTIFACT_DIR names a directory for the test logs.
"""
import collections
import json
import os
from pathlib import Path
import random
import secrets
import shutil
import signal
import sqlite3
import statistics
import subprocess
import sys
import time
import unittest

from mast import jobs
from mast.config import MAST_HOME
from mast.jobs import queue
from mast.testsuite.unit.test_mast_jobs import PostgresMixin, SqliteCase, wait_for

CHAOS = os.environ.get("MAST_CHAOS") == "1"
SEED = None
if CHAOS:
    supplied = os.environ.get("MAST_CHAOS_SEED")
    SEED = int(supplied) if supplied else secrets.randbits(64)
    print("MAST_CHAOS_SEED={}".format(SEED), flush=True)
PG_CONTAINER = os.environ.get("MAST_CHAOS_PG_CONTAINER")
RUNTIME = os.environ.get("MAST_TEST_CONTAINER_RUNTIME", "podman")

DEVICES = ["dev{}".format(n) for n in range(1, 6)]
LEASE_SECONDS = 3
JOBS_CONF = """[worker]
lease_seconds = {}
recheck_seconds = 1
cancel_poll_seconds = 0.2
schedules = false
"""


def _read_log(path):
    """{(job, device): [start, end or None]}, and the jobs that started
    with a device more than once."""
    spans, twice = {}, []
    if not os.path.exists(path):
        return spans, twice
    with open(path, encoding="utf-8") as fin:
        for line in fin:
            what, job, device, at = line.split(" ", 3)
            device = device.strip("'")
            key = (job, device)
            if what == "start":
                if key in spans:
                    twice.append(key)
                spans[key] = [float(at), None]
            else:
                spans[key][1] = float(at)
    return spans, twice


@unittest.skipUnless(CHAOS, "chaos tests: set MAST_CHAOS=1")
@unittest.skipUnless(os.name == "posix", "the chaos tests send POSIX signals")
class WorkersCase(SqliteCase):
    """The workers of each test run in the test home with a short
    lease (JOBS_CONF)."""

    known_targets = ()
    lease_seconds = LEASE_SECONDS

    def setUp(self):
        super().setUp()
        from mast import registry
        for name in DEVICES:
            registry.add(name, "device", "127.0.0.1")
        conf = os.path.join(MAST_HOME, "etc", "local", "jobs.conf")
        if os.path.exists(conf):
            shutil.copy(conf, conf + ".chaos")
            self.addCleanup(shutil.move, conf + ".chaos", conf)
        else:
            self.addCleanup(os.remove, conf)
        with open(conf, "w", encoding="utf-8") as fout:
            fout.write(JOBS_CONF.format(self.lease_seconds))
        self.artifacts = Path(os.environ.get("MAST_CHAOS_ARTIFACT_DIR", self.tmp))
        self.artifacts /= "{}.{}".format(type(self).__name__, self._testMethodName)
        self.artifacts.mkdir(parents=True, exist_ok=True)
        self.log = self.artifacts / "hold.log"
        # conformance.hold appends: a directory that an earlier run used
        # (MAST_CHAOS_ARTIFACT_DIR, a seed that is run again) must not
        # leave its spans in this run
        self.log.unlink(missing_ok=True)
        self.submitted = []
        self.workload = []
        self.job_events = {}
        self.workers = []
        self.killed = set()
        self.addCleanup(self.save_artifacts)
        self.addCleanup(self.stop_workers)
        self.random = random.Random(SEED)

    def write_json(self, name, value):
        (self.artifacts / name).write_text(
            json.dumps(value, indent=2) + "\n", encoding="utf-8")

    def save_workload(self):
        self.write_json("workload.json", {
            "seed": SEED,
            "jobs": self.workload,
            "worker_pids": [process.pid for process in self.workers],
            "killed_pids": sorted(self.killed),
        })

    def save_artifacts(self):
        self.save_workload()
        path = self.artifacts / "job-events.jsonl"
        with path.open("w", encoding="utf-8") as log:
            for job_id in self.submitted:
                try:
                    job = jobs.get(job_id).model_dump(mode="json", exclude={"params"})
                    events = [event.model_dump(mode="json")
                              for event in self.events_for(job_id)]
                    entry = {"job": job, "events": events}
                except Exception as error:
                    entry = {"job_id": job_id, "read_error": str(error)}
                log.write(json.dumps(entry) + "\n")

    def events_for(self, job_id):
        if job_id not in self.job_events:
            self.job_events[job_id] = jobs.events(job_id)
        return self.job_events[job_id]

    def spawn(self):
        env = dict(os.environ, MAST_JOBS_DB_URL=self.url, PYTHONUNBUFFERED="1")
        path = self.artifacts / "worker-{}.log".format(len(self.workers) + 1)
        with path.open("wb") as log:
            process = subprocess.Popen(
                [sys.executable, "-m", "mast", "worker", "-p", "0.05", "-c", "2"],
                env=env, stdout=log, stderr=subprocess.STDOUT)
        self.workers.append(process)
        return process

    def kill_one(self):
        alive = [p for p in self.workers if p.poll() is None]
        if alive:
            victim = self.random.choice(alive)
            victim.send_signal(signal.SIGKILL)
            victim.wait(10)
            self.killed.add(victim.pid)

    def stop_workers(self):
        for process in self.workers:
            if process.poll() is None:
                process.send_signal(signal.SIGTERM)
        deadline = time.monotonic() + 30
        for process in self.workers:
            try:
                process.wait(max(0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(10)

    def submit_jobs(self, count):
        submitted = []
        for _ in range(count):
            devices = self.random.sample(DEVICES, self.random.choice((1, 2)))
            seconds = self.random.uniform(0.1, 0.4)
            job_id = jobs.submit("conformance.hold", {
                "appliances": devices, "seconds": seconds, "log": str(self.log)})
            submitted.append(job_id)
            self.submitted.append(job_id)
            self.workload.append({
                "job_id": job_id, "targets": devices, "hold_seconds": seconds})
        self.save_workload()
        return submitted

    def settled(self, submitted):
        return all(jobs.get(job_id).status in jobs.FINISHED
                   for job_id in submitted)

    def check(self, submitted, *, may_be_lost=True):
        """The promises of the queue, from the jobs and the log."""
        spans, twice = _read_log(self.log)
        self.assertEqual(twice, [], "a job held a device twice")
        infos = {job_id: jobs.get(job_id) for job_id in submitted}
        statuses = collections.Counter(i.status for i in infos.values())
        allowed = {jobs.SUCCEEDED} | ({jobs.LOST} if may_be_lost else set())
        self.assertLessEqual(set(statuses), allowed, statuses)
        for job_id, info in infos.items():
            held = [(device, span) for (job, device), span in spans.items()
                    if job == job_id]
            if info.status == jobs.SUCCEEDED:
                # It held each of its devices, start to end
                self.assertEqual(
                    sorted(device for device, _ in held),
                    sorted(info.params["appliances"]), job_id)
                self.assertTrue(all(end is not None for _, (_, end) in held))
        # No two jobs held a device at the same time, but for one case
        # that the queue allows: a job that was lost while its worker
        # lives (it could not renew its lease) gives up its devices when
        # the lease runs out, and its command stops at its next check
        # (before a request to a device, or a line of progress). What it
        # was doing goes on: hold sleeps between two checks, so it can
        # overlap the next job by at most one sleep (0.4 s).
        self.overlaps = []
        by_device = collections.defaultdict(list)
        for (job, device), (start, end) in spans.items():
            by_device[device].append((start, end, job))
        for device, held in by_device.items():
            held.sort()
            for (start, end, job), (next_start, _, next_job) in zip(
                    held, held[1:]):
                if end is None or end <= next_start:
                    continue
                self.overlaps.append((device, job, next_job, end - next_start))
                self.assertIn(jobs.LOST, (infos[job].status,
                                          infos[next_job].status), (
                    "two jobs held a device", device, job, next_job))
                self.assertLess(end - next_start, 0.5, (device, job, next_job))
        return statuses


class KilledWorkers(WorkersCase):

    def test_workers_killed_at_random(self):
        submitted = self.submit_jobs(60)
        for _ in range(4):
            self.spawn()
        deadline = time.monotonic() + 240
        while not self.settled(submitted) and time.monotonic() < deadline:
            time.sleep(self.random.uniform(0.5, 1.5))
            if len(self.killed) < 6:
                self.kill_one()
                self.spawn()
        self.assertTrue(self.settled(submitted), collections.Counter(
            jobs.get(j).status for j in submitted))
        statuses = self.check(submitted)
        self.assertGreater(statuses[jobs.SUCCEEDED], 0)
        lost = [jobs.get(j) for j in submitted if jobs.get(j).status == jobs.LOST]
        # A job names the slot of its worker: <host>:<pid>:<random>/<slot>
        owner = {job.id: int(job.worker_id.split("/")[0].split(":")[1])
                 for job in lost}
        # The jobs of the killed workers are lost, at most two each
        of_killed = [job for job in lost if owner[job.id] in self.killed]
        self.assertLessEqual(len(of_killed), len(self.killed) * 2)
        # A worker that was not killed can also lose a job, but only one
        # that it could not keep: on a loaded machine its heartbeats do not
        # reach the queue for a whole lease (3 s). It must have found that
        # out itself and stopped the job, so that the queue never lost a
        # job that the worker went on with ("job <id> lost" in its log).
        # (It says so when its command stops, up to one hold after the
        # queue lost the job.)
        unknown = [job.id for job in lost if owner[job.id] not in self.killed]
        wait_for(lambda: set(unknown) <= self.workers_that_lost(), 15)
        self.assertEqual(
            sorted(set(unknown) - self.workers_that_lost()), [],
            "the queue lost a job of a worker that did not know it")

    def workers_that_lost(self):
        """The ids of the jobs that a worker reported as lost."""
        found = set()
        for log in self.artifacts.glob("worker-*.log"):
            for line in log.read_text(encoding="utf-8",
                                      errors="replace").splitlines():
                parts = line.split()
                if len(parts) == 3 and parts[0] == "job" and parts[2] == "lost":
                    found.add(parts[1])
        return found

    def test_every_worker_killed_then_new_ones(self):
        submitted = self.submit_jobs(20)
        for _ in range(3):
            self.spawn()
        self.assertTrue(wait_for(lambda: any(
            jobs.get(j).status == jobs.RUNNING for j in submitted), 60))
        for _ in range(3):
            self.kill_one()
        # Nobody runs a job now; new workers reap the lost ones and go on
        for _ in range(2):
            self.spawn()
        self.assertTrue(wait_for(lambda: self.settled(submitted), 240))
        statuses = self.check(submitted)
        self.assertGreater(statuses[jobs.SUCCEEDED], 0)


@unittest.skipUnless(CHAOS, "chaos tests: set MAST_CHAOS=1")
class KilledWorkersPostgres(PostgresMixin, KilledWorkers):
    pass


class DatabaseAway(WorkersCase):

    def take_database_away(self, seconds):
        """Hold an exclusive lock on the SQLite database for `seconds`:
        no worker can read or write it."""
        path = self.url[len("sqlite:///"):]
        connection = sqlite3.connect(path, timeout=30)
        try:
            connection.execute("BEGIN EXCLUSIVE")
            time.sleep(seconds)
        finally:
            connection.close()

    def test_the_workers_survive_while_the_database_is_away(self):
        submitted = self.submit_jobs(30)
        workers = [self.spawn() for _ in range(3)]
        self.assertTrue(wait_for(lambda: any(
            jobs.get(j).status == jobs.SUCCEEDED for j in submitted), 60))
        # In this thread: if the database cannot be taken away, the test
        # fails (in a thread of its own, the error was lost and the test
        # passed with the database there all along)
        self.take_database_away(8)
        self.assertTrue(wait_for(lambda: self.settled(submitted), 240))
        self.assertEqual([p.poll() for p in workers], [None] * len(workers),
                         "a worker died while the database was away")
        # A job may be lost: its worker could not renew its lease
        self.check(submitted)


@unittest.skipUnless(CHAOS and PG_CONTAINER,
                     "set MAST_CHAOS=1 and MAST_CHAOS_PG_CONTAINER")
class DatabaseAwayPostgres(PostgresMixin, DatabaseAway):

    def take_database_away(self, seconds):
        """Pause the container of PostgreSQL: connections hang."""
        try:
            subprocess.run([RUNTIME, "pause", PG_CONTAINER], check=True, timeout=30)
            time.sleep(seconds)
        finally:
            subprocess.run([RUNTIME, "unpause", PG_CONTAINER], check=True, timeout=30)


def _worker_memory(workers):
    """_function_: `mast.testsuite.chaos.test_chaos_workers._worker_memory(workers)`

    Read the combined resident memory of the workers on Linux.
    """
    samples = []
    for worker in workers:
        path = Path("/proc") / str(worker.pid) / "status"
        try:
            status = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            continue
        for line in status.splitlines():
            if line.startswith("VmRSS:"):
                samples.append(int(line.split()[1]) * 1024)
                break
    return sum(samples) if samples else None


class SustainedLoad(WorkersCase):
    lease_seconds = 30

    def check_ownership(self, infos):
        by_target = collections.defaultdict(list)
        for job in infos:
            events = [event for event in self.events_for(job.id) if event.kind == "state"]
            started = [event.id for event in events
                       if event.message.startswith(jobs.RUNNING + " on ")]
            ended = [event.id for event in events if event.message == jobs.SUCCEEDED]
            self.assertEqual(len(started), 1, job.id)
            self.assertEqual(len(ended), 1, job.id)
            for name in job.params["appliances"]:
                by_target[name].append((started[0], ended[0], job.id))
        for name, claims in by_target.items():
            claims.sort()
            for (_, ended, previous), (started, _, following) in zip(claims, claims[1:]):
                self.assertLess(ended, started, (name, previous, following))

    def test_overlapping_jobs_finish_once(self):
        count = 120
        workers = [self.spawn() for _ in range(4)]
        self.assertTrue(wait_for(lambda: len(jobs.workers()) == len(workers), 60))
        started = time.monotonic()
        submitted = self.submit_jobs(count)
        deadline = started + 240
        peak_memory = _worker_memory(workers)
        while queue.count_jobs(status=jobs.FINISHED) < count:
            memory = _worker_memory(workers)
            if memory is not None:
                peak_memory = max(peak_memory or 0, memory)
            if time.monotonic() >= deadline:
                break
            time.sleep(0.2)
        elapsed = time.monotonic() - started
        infos = jobs.list_jobs(limit=count)
        completed = sum(job.finished for job in infos)
        delays = [(job.started_at - job.created_at).total_seconds()
                  for job in infos if job.started_at is not None]
        self.write_json("load.json", {
            "submitted": count, "completed": completed, "elapsed_seconds": elapsed,
            "jobs_per_second": completed / elapsed,
            "median_queue_seconds": statistics.median(delays) if delays else None,
            "p95_queue_seconds": (
                statistics.quantiles(delays, n=100, method="inclusive")[94]
                if len(delays) > 1 else None),
            "peak_worker_rss_bytes": peak_memory,
        })
        self.assertEqual(completed, count, collections.Counter(job.status for job in infos))
        self.check(submitted, may_be_lost=False)
        self.check_ownership(infos)
        self.assertGreater(len({job.worker_id.rsplit("/", 1)[0] for job in infos}), 1)


class SustainedLoadPostgres(PostgresMixin, SustainedLoad):
    pass
