from dataclasses import dataclass
import enum


@dataclass(frozen=True)
class Push:
    id_: int
    revision: str
    author: str


class JobState(enum.Enum):
    Unscheduled = 1
    Pending = 2
    Running = 3
    Completed = 4


class JobResult(enum.Enum):
    Success = 1
    Failure = 2
    Exception_ = 3


@dataclass(frozen=True)
class TreeherderJob:
    # TODO: it looks like this will be a de-normalized version of data from at least:
    # - the push
    # - the job
    # - push notes
    # push notes map to jobs by task_id
    revision: str
    state: JobState
    result: JobResult
    comment: str


def get_pushes(treeherder_api: str, branch: str) -> list[Push]:
    return []


def get_jobs(treeherder_api: str, push: Push) -> list[TreeherderJob]:
    return []
