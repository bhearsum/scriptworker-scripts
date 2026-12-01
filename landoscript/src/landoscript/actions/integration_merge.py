import logging
from dataclasses import dataclass
from typing import Optional

from aiohttp import ClientSession
from scriptworker_client.github_client import GithubClient

from landoscript import treeherder
from landoscript.lando import LandoAction, hg2git
from landoscript.treeherder import Push, TreeherderJob

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class FailedJobs:
    intermittent: list[TreeherderJob]
    unclassified: list[TreeherderJob]
    fixed_by_commit: list[TreeherderJob]
    unknown: list[TreeherderJob]


@dataclass(frozen=True)
class IntegrationMergeInfo:
    from_branch: str
    to_branch: str
    revision: Optional[str] = None


async def run(
    session: ClientSession,
    github_client: GithubClient,
    treeherder_api: str,
    lando_api: str,
    lando_token: str,
    lando_repo: str,
    integration_info: IntegrationMergeInfo,
) -> list[LandoAction]:
    from_branch = integration_info.from_branch
    to_branch = integration_info.to_branch
    revision_to_merge = None
    cherry_picks = []

    if integration_info.revision:
        # If we were explicitly fed a revision, simply use it as the merge candidate
        # TODO: allow forcing w/ an explicit revision
        # TODO: allow specifying cherry picks explicitly
        revision_to_merge = integration_info.revision
    else:
        # If no revision was given, we need to identify a revision to merge
        # ourselves.
        # It must meet the requirements of:
        # - Not exist already on the `to_branch`
        # - Be a backstop push on the `from_branch`
        # - Have enough tasks completed to be able to confidently evaluate its
        #   good-ness.
        # - Have zero _unclassified_ failures
        # - ONE OF:
        #   - Be assessed as "good" to merge as-is
        #   - Be assessed as "good" _aside_ from needing up to 4 revisions cherry
        #     picked on top of it to fix its non-intermittent failures.
        #
        # We work our way from most recent to least recent pushes until we find
        # a revision that meets these requirements. After running into a push
        # that already exists on the `to_branch`, we abort completely, as there are
        # no more possible pushes that could be merged.
        # TODO: fetch more pushes if we run out, up to a maximum
        pushes = treeherder.get_pushes(treeherder_api, from_branch)
        for push in pushes:
            log.info(f"Evaluating whether push {push} is a merge candidate...")
            # TODO: can we simply check for the rev, or will it sometimes (always?)
            # exist on the `to_branch` under a different revision? If so, we
            # probably need to check the commit message instead.
            if github_client.rev_exists_on_branch(push.revision, to_branch):
                # If we run into a push that already exists on the `to_branch`
                # it follows that further pushes also exist on the `to_branch`;
                # we have nothing further to do.
                log.info(f"Push {push} is already on {to_branch}. No further possible merge candidates exist.")
                return []

            if not is_backstop_push(push):
                log.info(f"Push {push} is not a backstop push, and therefore not a merge candidate.")
                continue

            jobs = treeherder.get_jobs(treeherder_api, push)

            if not is_completed_enough(push, jobs):
                log.info(f"Push {push} is not completed enough, and therefore not a merge candidate.")
                continue

            failed_jobs = get_failed_jobs(jobs)

            if failed_jobs.unclassified or failed_jobs.unknown:
                log.info(f"Push {push} has unclassified and/or unknown failures, and therefore not a merge candidate.")
                continue

            required_cherry_picks = get_cherry_picks(failed_jobs.fixed_by_commit)

            if len(cherry_picks) > 4:
                log.info(f"Push {push} requires more than 4 cherry picks, and therefore not a merge candidate>")
                continue

            log.info(f"Push {push} is a mergeable, woohoo!")
            revision_to_merge = push.revision
            cherry_picks = required_cherry_picks
            break

    if not revision_to_merge:
        log.info("No mergeable revision found, doing nothing!")
        return []

    git_cherry_pick_revs = []
    # TODO: cherry pick these in the order they landed
    for revision in cherry_picks:
        if github_client.get_rev_from_ref(revision):
            git_cherry_pick_revs.append(revision)
        else:
            git_rev = hg2git(session, lando_api, lando_token, lando_repo, revision)
            git_cherry_pick_revs.append(git_rev)

    lando_actions = []
    lando_actions.append(
        {
            "action": "merge-onto",
            "target": revision_to_merge,
            "commit_message": f"Merging {from_branch} to {to_branch}",
            "strategy": None,
        }
    )
    for revision in git_cherry_pick_revs:
        # TODO: this can fail for patches that include binary files and very large patches
        # this needs to be handled somehow. perhaps we have to clone in these cases as a
        # fallback? if so, do it shallow and use whatever other optimizations exist
        # to make it faster
        # claude tested and found that binary patches are handled fine, and that
        # patches of at least 4MB were fine. patches that got too big (~120MB) ended
        # up getting a 422 error. this is probably rare enough not to worry about
        # initially, but will eventually need to be handled to be bulletproof
        patch = github_client.get_patch(revision)
        lando_actions.append(
            {
                "action": "add-commit-base64",
                "content": "",
            }
        )
    return lando_actions


def is_completed_enough(push: Push, jobs: list[TreeherderJob]) -> bool:
    return False


def is_backstop_push(push: Push) -> bool:
    return False


def get_failed_jobs(jobs: list[TreeherderJob]) -> FailedJobs:
    return FailedJobs(intermittent=[], unclassified=[], fixed_by_commit=[], unknown=[])


def unclassified_failures(jobs: list[TreeherderJob]) -> int:
    return 999


def get_cherry_picks(jobs: list[TreeherderJob]) -> set[str]:
    revisions = set()
    for job in jobs:
        # TODO: better error handling/defensive coding
        fixed_by_revision = job.comment.split("fixed by ")[-1]
        revisions.add(fixed_by_revision)

    return revisions
