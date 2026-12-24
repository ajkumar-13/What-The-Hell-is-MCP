"""Post 16, sections 4 and 7: what happens when the cluster moves under an approval.

The other scripts of this post keep the cluster still while the user decides.
This one does not. It prints five things:

1. a throwaway tool whose question names a position, "the revision before the
   current one": a colleague deploys revision 4 while the user reads;
2. the same deploy under the project's question, which names the revision and
   its image, first without a revision number and then with one;
3. somebody scales the deployment while the scaling question is open;
4. one approved retry that arrives twice, as it can after a network fault: for
   a pod that comes back under its old name, and for a rollback;
5. a rollback of a deployment whose rollouts are paused.

Look at which revision each rollback lands on, and at how often the user is
asked. The cluster is the fake one from the project's tests, and nothing outside
this process is contacted.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Annotated

sys.dont_write_bytecode = True  # leave no __pycache__ behind in the project
ROOT = Path(__file__).resolve().parents[3]
PROJECT = ROOT / "posts" / "15-devops-responder" / "snippets" / "project" / "devops-responder"

sys.path[:0] = [str(PROJECT / "src"), str(PROJECT / "tests")]

import logging  # noqa: E402

from conftest import make_pod, make_template, populated  # noqa: E402
from mcp import Client  # noqa: E402
from mcp.server.mcpserver import Elicit, MCPServer, Resolve  # noqa: E402
from mcp_types import ElicitResult  # noqa: E402
from pydantic import BaseModel  # noqa: E402

import k8s_responder  # noqa: E402
from k8s_responder import cluster, remediate  # noqa: E402

logging.getLogger().setLevel(logging.CRITICAL)
YES = ElicitResult(action="accept", content={"approve": True})
NO = ElicitResult(action="decline")


def install():
    state = populated()
    cluster.use(cluster.Connection(core_v1=state.core, apps_v1=state.apps, describe="fake"))
    return state


class Approval(BaseModel):
    approve: bool


throwaway = MCPServer("names-a-position")


def confirm_position(deployment_name: str) -> Elicit[Approval]:
    return Elicit(f"change: roll {deployment_name} back to the revision before the current one", Approval)


@throwaway.tool()
async def rollback(
    deployment_name: str, approval: Annotated[Approval, Resolve(confirm_position)]
) -> str:
    # Here, after the answer, the tool works out which revision that is.
    deployment = await remediate.fetch_deployment(deployment_name, "default")
    current = remediate.revision_of(deployment)
    owned = await remediate.fetch_owned_replica_sets(deployment, "default")
    target = max(
        (rs for rs in owned if remediate.revision_of(rs) < current), key=remediate.revision_of
    )
    template = remediate.template_as_dict(target.spec.template)
    connection = await cluster.current()
    await cluster.call(
        connection.apps_v1.patch_namespaced_deployment,
        name=deployment_name,
        namespace="default",
        body=[{"op": "replace", "path": "/spec/template", "value": template}],
        _content_type="application/json-patch+json",
    )
    return (f"applied=true from_revision={current} to_revision={remediate.revision_of(target)} "
            f"restored_images={remediate.images_of(target.spec.template)}")


async def call(server, name: str, arguments: dict, meanwhile=lambda: None, answers=(YES,)):
    """One call. `meanwhile` happens to the cluster while the first question is open."""
    questions: list[str] = []

    async def user(context, params):
        questions.append(params.message)
        if len(questions) == 1:
            meanwhile()
        return answers[len(questions) - 1]

    async with Client(server, elicitation_callback=user) as client:
        result = await client.call_tool(name, arguments)
    return questions, result


async def send_twice(name: str, arguments: dict, resolver: str, between) -> list:
    """Ask once, answer once, and send the approved retry two times."""
    async def unused(context, params):
        raise AssertionError("the loop below is driven by hand")

    async with Client(k8s_responder.mcp, elicitation_callback=unused) as client:
        first = await client.session.call_tool(name, arguments, allow_input_required=True)
        results = []
        for _ in range(2):
            results.append(await client.session.call_tool(
                name,
                arguments,
                input_responses={f"k8s_responder.remediate:{resolver}": YES},
                request_state=first.request_state,
                allow_input_required=True,
            ))
            between()
    return results


def change(question: str) -> str:
    """The part of a question that says where the rollback goes."""
    line = next(line for line in question.splitlines() if "change:" in line)
    return line.split("change:")[1].split(": replace the")[0].strip()


def rollback_line(data: dict) -> str:
    return (f"applied={json.dumps(data['applied'])} from_revision={data['from_revision']} "
            f"to_revision={data['to_revision']} restored_images={data['restored_images']}")


async def main() -> None:
    repair = make_template({"app": "registry.example.com/app:1.4.1"}, env={"DB_HOST": "db-primary"})

    print("== checkout is at revision 3; a colleague deploys revision 4 while the question is open ==")
    print("-- a tool that names a position")
    state = install()
    questions, result = await call(
        throwaway, "rollback", {"deployment_name": "checkout"}, lambda: state.deploy("checkout", repair)
    )
    print(f"asked:  {change(questions[0])}")
    print(f"        {result.content[0].text}")

    for arguments in ({"deployment_name": "checkout"}, {"deployment_name": "checkout", "revision": 2}):
        print(f"-- the project, rollback_deployment {arguments}")
        state = install()
        questions, result = await call(
            k8s_responder.mcp, "rollback_deployment", arguments,
            lambda: state.deploy("checkout", repair), answers=(YES, NO),
        )
        for question, answer in zip(questions, ("yes", "no")):
            print(f"asked:  {change(question)}  -> {answer}")
        data = result.structured_content
        print(f"        {rollback_line(data) if data['applied'] else data['outcome']}")

    print("\n== scale checkout to 5; it goes from 3 to 12 while the question is open ==")
    state = install()
    _, result = await call(
        k8s_responder.mcp,
        "scale_deployment",
        {"deployment_name": "checkout", "replicas": 5},
        lambda: setattr(state.deployments[0].spec, "replicas", 12),
    )
    data = result.structured_content
    print(f"        applied={json.dumps(data['applied'])} {data['outcome'].split('. ')[0]}.")

    print("\n== one approval, and the same retry sent twice ==")
    state = install()

    def recreate() -> None:  # a StatefulSet gives the new pod the old name
        if not any(pod.metadata.name == "db-0" for pod in state.pods):
            state.pods.append(make_pod("db-0", owner="StatefulSet/db"))

    recreate()
    for result in await send_twice("restart_pod", {"pod_name": "db-0"}, "confirm_restart", recreate):
        print(f"db-0:     applied={json.dumps(result.structured_content['applied'])}")
    print(f"          deleted: {state.deleted}")

    state = install()
    first, second = await send_twice(
        "rollback_deployment",
        {"deployment_name": "checkout"},
        "confirm_rollback",
        lambda: state.number_revision("checkout"),
    )
    print(f"checkout: {rollback_line(first.structured_content)}")
    (request,) = second.input_requests.values()
    print(f"          asked again: {change(request.params.message)}")

    print("\n== roll back a deployment that is paused ==")
    state = install()
    state.deployments[0].spec.paused = True
    questions, result = await call(k8s_responder.mcp, "rollback_deployment", {"deployment_name": "checkout"})
    print(f"questions shown: {len(questions)}")
    print(result.content[0].text)
    cluster.use(None)


if __name__ == "__main__":
    asyncio.run(main())
