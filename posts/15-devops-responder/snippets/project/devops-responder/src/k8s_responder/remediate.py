"""The tools that change the cluster. Post 16.

This is the only module in the package that can write. Everything in `inspect`
and `diagnose` reads; the `delete_` and `patch_` calls live here and nowhere
else. If you want to run this server in a mode that genuinely cannot
touch anything, delete the import of this module from `__init__.py` and the
capability is gone, not merely discouraged.

Three things are true of every tool below.

**A change is previewed before it is approved.** `ChangePreview` names the
operation, the target, the exact API call, whether it can be undone, and how far
the damage reaches. The result carries the preview too, computed again from the
same values, so its text is the one the human was asked about.

**The question holds still while a human reads it.** The SDK pins a recorded
answer to a SHA-256 digest of the rendered question, and it re-runs the resolver
on every round of the exchange. Put a live replica count or a timestamp in the
message and the second round renders a different question, the digest stops
matching, the answer looks stale, and the call loops until it hits
`input_required_max_rounds`. So restart and scale build their question from the
arguments alone. A rollback also names the revision it will restore, with its
images, which has to be looked up. Those change only when somebody deploys, rolls
back or cleans up, and then the human should be asked again. What the cluster
looked like before and after is read in the tool body and returned in the result.

**Blast-radius limits are checked in the resolver, before the human is asked.**
A resolver that raises fails the call without ever rendering an elicitation, so
nobody is invited to approve a scale to 500 replicas that the server was always
going to refuse.

And one thing that is not true: the `destructive_hint` annotation on these tools
does not make a host ask for confirmation, and `read_only_hint` on the other
modules does not stop one from asking. Annotations are hints. A host may show
them, ignore them, or invent its own policy. The approval below is real because
the server does not act until it has an answer, not because of a flag.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Annotated, Any

from kubernetes import client
from mcp.server.mcpserver import (
    AcceptedElicitation,
    CancelledElicitation,
    DeclinedElicitation,
    Elicit,
    ElicitationResult,
    Resolve,
)
from mcp_types import ToolAnnotations
from pydantic import BaseModel, Field

from .app import log, mcp
from .cluster import ClusterError, PolicyError, call, current, limits, timestamp

REVISION_ANNOTATION = "deployment.kubernetes.io/revision"
CHANGE_CAUSE_ANNOTATION = "kubernetes.io/change-cause"
POD_TEMPLATE_HASH = "pod-template-hash"

# The Deployment annotations `kubectl rollout undo` keeps from the Deployment
# rather than copying from the target ReplicaSet (`annotationsToSkip` in
# kubectl's pkg/polymorphichelpers/rollback.go).
ANNOTATIONS_TO_SKIP = (
    "kubectl.kubernetes.io/last-applied-configuration",
    REVISION_ANNOTATION,
    "deployment.kubernetes.io/revision-history",
    "deployment.kubernetes.io/desired-replicas",
    "deployment.kubernetes.io/max-replicas",
    "deprecated.deployment.rollback.to",
)

DESTRUCTIVE = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=True,
    idempotent_hint=False,
    open_world_hint=False,
)

# Scaling to a count is idempotent: doing it twice lands in the same place.
SCALING = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=True,
    idempotent_hint=True,
    open_world_hint=False,
)

READ_ONLY = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)


# --------------------------------------------------------------------------
# The approval question
# --------------------------------------------------------------------------


class Approval(BaseModel):
    """What the human is asked before anything changes."""

    approve: bool = Field(
        description="Apply this change to the cluster.",
    )
    reason: str = Field(
        default="",
        description=(
            "Optional note. If the change is made, the note goes into the server log "
            "and into the result that the model reads. A rollback also stores it on "
            "the deployment, as kubernetes.io/change-cause. Write nothing "
            "confidential in it."
        ),
    )


@dataclass
class ChangePreview:
    """What a remediation will do, in the words the human is asked to approve.

    Built from the tool's arguments and, for a rollback, from the revision it will
    restore. Nothing in here follows the state of the pods, which is what keeps
    the rendered question the same across rounds of the approval exchange.
    """

    operation: str
    target: str
    namespace: str
    change: str
    api_call: str
    reversible: str
    blast_radius: str

    def as_question(self) -> str:
        """Render the preview as the approval prompt.

        Deterministic by construction: same fields, same string, same digest.
        """
        return "\n".join(
            [
                "Approve this change to the cluster?",
                "",
                f"  operation:    {self.operation}",
                f"  target:       {self.target}",
                f"  namespace:    {self.namespace}",
                f"  change:       {self.change}",
                f"  api call:     {self.api_call}",
                f"  reversible:   {self.reversible}",
                f"  blast radius: {self.blast_radius}",
            ]
        )


# --------------------------------------------------------------------------
# Blast-radius guards
# --------------------------------------------------------------------------


# The rules of the API server (IsDNS1123Label and IsDNS1123Subdomain in
# apimachinery's pkg/util/validation). A namespace is a label, and pods and
# deployments are subdomains: labels joined by single dots.
_LABEL = "[a-z0-9]([-a-z0-9]*[a-z0-9])?"
_LABEL_NAME = re.compile(_LABEL)
_SUBDOMAIN_NAME = re.compile(rf"{_LABEL}(\.{_LABEL})*")


def guard_name(kind: str, name: str) -> None:
    """Refuse a name that no Kubernetes object of this kind can have.

    The names come from the model and stand in the question and in the URL. A line
    break could add a line of its own to the question, and ".." could point the
    URL at another object. No valid name contains either.
    """
    if kind == "namespace":
        pattern, longest, allowed = _LABEL_NAME, 63, "lowercase letters, digits and '-'"
    else:
        pattern, longest, allowed = (
            _SUBDOMAIN_NAME,
            253,
            "lowercase letters, digits, '-' and single dots",
        )
    if len(name) <= longest and pattern.fullmatch(name):
        return
    shown = name if len(name) <= 80 else name[:80] + "..."
    raise PolicyError(
        f"Refused. {shown!r} is not a valid {kind} name. Kubernetes allows at most "
        f"{longest} characters: {allowed}, with a letter or digit at both ends."
    )


def guard_namespace(namespace: str) -> None:
    """Refuse to write to a protected namespace.

    This is a local guard and it is not a security boundary. RBAC is. It exists
    because the cheapest way for an operator to be sure a model never restarts
    the DNS pods is for the tool that could do it to refuse by name.
    """
    protected = limits().protected_namespaces
    if namespace in protected:
        raise PolicyError(
            f"Refusing to change anything in namespace {namespace!r}. "
            f"Protected namespaces are: {', '.join(sorted(protected))}. "
            "Reading these namespaces is still allowed. Set "
            "K8S_RESPONDER_PROTECTED_NAMESPACES to change the list."
        )


def guard_replicas(replicas: int) -> None:
    """Refuse a replica count outside the configured range."""
    cap = limits().max_replicas
    if replicas < 0:
        raise PolicyError(
            f"Refusing to scale to {replicas}. A replica count cannot be negative."
        )
    if replicas > cap:
        raise PolicyError(
            f"Refusing to scale to {replicas}. The configured maximum is {cap}. "
            "A larger change than this should be made deliberately, by a human, "
            "with capacity in mind. Set K8S_RESPONDER_MAX_REPLICAS to raise it."
        )


# --------------------------------------------------------------------------
# Result shapes
# --------------------------------------------------------------------------


@dataclass
class RestartResult:
    """The outcome of restarting one pod."""

    approved: bool
    applied: bool
    pod: str
    namespace: str
    controller: str
    outcome: str
    preview: ChangePreview
    warnings: list[str]


@dataclass
class ScaleResult:
    """The outcome of scaling one deployment, with observed before and after.

    A count of -1 means that it was not read.
    """

    approved: bool
    applied: bool
    deployment: str
    namespace: str
    previous_replicas: int
    requested_replicas: int
    observed_replicas: int
    outcome: str
    preview: ChangePreview
    warnings: list[str]


@dataclass
class RolloutRevision:
    """One entry of a deployment's revision history."""

    revision: int
    images: list[str]
    replicas: int
    ready_replicas: int
    created: str
    current: bool
    replica_set: str


@dataclass
class RolloutHistory:
    """A deployment's revision history, newest first."""

    deployment: str
    namespace: str
    current_revision: int
    revisions: list[RolloutRevision]


@dataclass
class RollbackResult:
    """The outcome of a rollback, and an exact account of its scope.

    `restored` and `not_restored` exist because a rollback that quietly puts
    back the image and leaves a bad environment variable in place is worse than
    no rollback: it reports success and the incident continues. This tool
    replaces the entire pod template, and says so, and says what that still does
    not cover.
    """

    approved: bool
    applied: bool
    deployment: str
    namespace: str
    from_revision: int
    to_revision: int
    previous_images: list[str]
    restored_images: list[str]
    restored: list[str]
    not_restored: list[str]
    outcome: str
    preview: ChangePreview
    warnings: list[str]


# What replacing spec.template does and does not put back. Stated once, returned
# on every rollback, and repeated in the tool's docstring.
RESTORED_BY_ROLLBACK = [
    "container images, for every container and init container in the template",
    "command, args, and environment variables, including valueFrom references",
    "resource requests and limits",
    "liveness, readiness, and startup probes",
    "volumes, volume mounts, securityContext, and serviceAccountName",
    "the pod template's own labels and annotations",
    "every other field under spec.template",
    "the Deployment's own annotations, as the target revision's ReplicaSet "
    "recorded them, with kubernetes.io/change-cause set to this rollback's reason",
]

NOT_RESTORED_BY_ROLLBACK = [
    "spec.replicas: the replica count lives outside the pod template and is left "
    "exactly where it is, including if something scaled it during the incident",
    "deployment-level fields such as spec.strategy, minReadySeconds, "
    "progressDeadlineSeconds, and revisionHistoryLimit",
    "labels on the Deployment object itself, and its revision, "
    "last-applied-configuration and replica-count annotations, which keep their "
    "current values",
    "objects the template only references: ConfigMaps, Secrets, PersistentVolume"
    "Claims, Services, Ingresses, and any HorizontalPodAutoscaler",
    "anything changed outside this Deployment, such as the schema of a database",
]


# --------------------------------------------------------------------------
# Previews
# --------------------------------------------------------------------------


def preview_restart(pod_name: str, namespace: str) -> ChangePreview:
    return ChangePreview(
        operation="restart pod",
        target=f"pod/{pod_name}",
        namespace=namespace,
        change=(
            f"delete pod/{pod_name} so its controller creates a replacement with a "
            "new IP address and, unless the controller is a StatefulSet, a new name"
        ),
        api_call=f"DELETE /api/v1/namespaces/{namespace}/pods/{pod_name}",
        reversible=(
            "No. The pod is gone and everything held in its memory with it. The "
            "replacement is a new pod, not this one resumed."
        ),
        blast_radius=(
            "One pod. Requests still in flight on it when its grace period ends are "
            "dropped. If the pod turns out "
            "to have no controlling owner this tool refuses, because nothing "
            "would recreate it."
        ),
    )


def preview_scale(deployment_name: str, replicas: int, namespace: str) -> ChangePreview:
    return ChangePreview(
        operation="scale deployment",
        target=f"deployment/{deployment_name}",
        namespace=namespace,
        change=f"set spec.replicas to {replicas}",
        api_call=(
            f"PATCH /apis/apps/v1/namespaces/{namespace}/deployments/"
            f"{deployment_name}/scale"
        ),
        reversible=(
            "Partly. The replica count can be set back, but pods terminated on the "
            "way down do not come back, and pods created on the way up start cold."
        ),
        blast_radius=(
            f"Every pod of this deployment. Scaling to {replicas} "
            + (
                "stops the deployment entirely and it will serve no traffic."
                if replicas == 0
                else "changes how much traffic it can serve and how much cluster "
                "capacity it holds."
            )
        ),
    )


@dataclass(frozen=True)
class RollbackTarget:
    """The revision that a rollback will restore, looked up before the question.

    `images` is the text the question shows. `replica_set_uid` tells the tool body
    which object that text described.
    """

    revision: int
    images: str
    replica_set_uid: str


def preview_rollback(
    deployment_name: str, namespace: str, target: RollbackTarget
) -> ChangePreview:
    return ChangePreview(
        operation="roll back deployment",
        target=f"deployment/{deployment_name}",
        namespace=namespace,
        change=(
            f"go back to revision {target.revision} ({target.images}): replace the "
            "whole of spec.template with that revision's, which restores images, "
            "environment, resources, and probes together"
        ),
        api_call=(
            f"PATCH /apis/apps/v1/namespaces/{namespace}/deployments/"
            f"{deployment_name} (application/json-patch+json, replace /spec/template "
            "and /metadata/annotations)"
        ),
        reversible=(
            "Yes, by rolling forward again. The restored template gets a new "
            "revision number and gives up its old one, and Kubernetes removes the "
            "oldest revisions in time."
        ),
        blast_radius=(
            "Every pod of this deployment, replaced according to its rollout "
            "strategy. spec.replicas is NOT changed, and nothing outside this "
            "Deployment is touched, so a bad ConfigMap or Secret survives this."
        ),
    )


# --------------------------------------------------------------------------
# Resolvers. Each one guards, then asks.
# --------------------------------------------------------------------------


def confirm_restart(pod_name: str, namespace: str) -> Elicit[Approval]:
    guard_name("namespace", namespace)
    guard_name("pod", pod_name)
    guard_namespace(namespace)
    return Elicit(preview_restart(pod_name, namespace).as_question(), Approval)


def confirm_scale(
    deployment_name: str, replicas: int, namespace: str
) -> Elicit[Approval]:
    guard_name("namespace", namespace)
    guard_name("deployment", deployment_name)
    guard_namespace(namespace)
    guard_replicas(replicas)
    return Elicit(
        preview_scale(deployment_name, replicas, namespace).as_question(), Approval
    )


async def find_rollback_target(
    deployment_name: str, namespace: str, revision: int
) -> RollbackTarget:
    """Decide which revision a rollback restores, or refuse before anyone is asked.

    The SDK runs this again on every round. As long as nobody deploys, the target
    and so the question stay the same. If the target has changed, the question
    changes with it, the old answer no longer counts, and the human is asked again.
    """
    guard_name("namespace", namespace)
    guard_name("deployment", deployment_name)
    guard_namespace(namespace)

    deployment = await fetch_deployment(deployment_name, namespace)
    if is_paused(deployment):
        raise PolicyError(paused_refusal(deployment_name, namespace))

    replica_sets = await fetch_owned_replica_sets(deployment, namespace)
    if not replica_sets:
        raise PolicyError(
            f"Refused. No ReplicaSet is owned by deployment {deployment_name!r}, "
            "so there is no recorded history to roll back to."
        )

    current_revision = revision_of(deployment)
    ordered = sorted(replica_sets, key=revision_of, reverse=True)
    if revision > 0:
        found = next((rs for rs in ordered if revision_of(rs) == revision), None)
        if found is None:
            raise PolicyError(
                f"Refused. Revision {revision} is not in the history of "
                f"{deployment_name!r}. Available revisions: {revisions_text(ordered)}."
            )
    else:
        found = next((rs for rs in ordered if revision_of(rs) < current_revision), None)
        if found is None:
            raise PolicyError(
                f"Refused. {deployment_name!r} is at revision {current_revision} "
                "and there is no earlier revision to go back to."
            )

    if revision_of(found) == current_revision:
        raise PolicyError(
            f"Nothing to do. {deployment_name!r} is already at revision "
            f"{current_revision}."
        )
    if not images_of(found.spec.template if found.spec else None):
        raise PolicyError(
            f"Refused. Revision {revision_of(found)} has no readable pod template, "
            "so there is nothing to restore."
        )
    return target_from(found)


def confirm_rollback(
    deployment_name: str,
    namespace: str,
    target: Annotated[RollbackTarget, Resolve(find_rollback_target)],
) -> Elicit[Approval]:
    return Elicit(
        preview_rollback(deployment_name, namespace, target).as_question(), Approval
    )


def _refusal(approval: ElicitationResult[Approval], what: str) -> str | None:
    """Turn a non-approval into the sentence we will report, or None if approved."""
    if isinstance(approval, DeclinedElicitation):
        return f"Not applied. The user declined to approve {what}."
    if isinstance(approval, CancelledElicitation):
        return f"Not applied. The approval prompt for {what} was dismissed."
    if isinstance(approval, AcceptedElicitation) and not approval.data.approve:
        return f"Not applied. The user answered no to {what}."
    return None


def _note(approval: ElicitationResult[Approval]) -> str:
    if isinstance(approval, AcceptedElicitation):
        return approval.data.reason.strip()
    return ""


# --------------------------------------------------------------------------
# ReplicaSet ownership
# --------------------------------------------------------------------------


def owned_replica_sets(replica_sets: list[Any], deployment: Any) -> list[Any]:
    """Keep only the ReplicaSets this Deployment actually controls.

    A label selector is not enough. The Kubernetes documentation advises against
    overlapping selectors, and nothing prevents them. Two deployments in one
    namespace that both select `app=web` each see the other's ReplicaSets
    through `list_namespaced_replica_set(label_selector=...)`. Sort those by
    revision and "the previous revision" can be a pod template that belongs to a
    different deployment entirely. Rolling back to it is not a rollback, it is a
    cross-deployment overwrite that reports success.

    The controller owner reference is the authoritative link. Kubernetes sets it
    on every ReplicaSet the Deployment controller creates, and `controller: true`
    distinguishes the owner from a merely-related object.
    """
    meta = deployment.metadata
    uid = getattr(meta, "uid", None)
    name = meta.name

    owned = []
    for rs in replica_sets:
        for ref in (rs.metadata.owner_references or []):
            if not getattr(ref, "controller", False):
                continue
            if ref.kind != "Deployment":
                continue
            # Match on uid when both sides have one; uid is unique across
            # deletions and recreations, where a name is not.
            if uid and getattr(ref, "uid", None):
                if ref.uid == uid:
                    owned.append(rs)
                    break
            elif ref.name == name:
                owned.append(rs)
                break
    return owned


def revision_of(obj: Any) -> int:
    """Read the revision annotation off a ReplicaSet or Deployment."""
    annotations = (obj.metadata.annotations or {}) if obj.metadata else {}
    try:
        return int(annotations.get(REVISION_ANNOTATION, 0))
    except (TypeError, ValueError):
        return 0


def images_of(template: Any) -> list[str]:
    """Container images in a pod template, main containers first."""
    if template is None or template.spec is None:
        return []
    containers = list(template.spec.containers or [])
    containers += list(template.spec.init_containers or [])
    return [c.image or "" for c in containers]


# The characters of an image reference. The API server accepts almost any text as
# an image, so anything else is quoted before it goes into a question.
_IMAGE = re.compile(r"[\w.:/@+-]+", re.ASCII)


def images_text(template: Any) -> str:
    """Every container of a pod template with its image, on one line."""
    parts = []
    for prefix, containers in (
        ("", template.spec.containers),
        ("init container ", template.spec.init_containers),
    ):
        for c in containers or []:
            image = c.image or ""
            shown = image if _IMAGE.fullmatch(image) else repr(image)
            parts.append(f"{prefix}{c.name}: {shown}")
    return ", ".join(parts)


def target_from(replica_set: Any) -> RollbackTarget:
    return RollbackTarget(
        revision=revision_of(replica_set),
        images=images_text(replica_set.spec.template),
        replica_set_uid=replica_set.metadata.uid,
    )


def revisions_text(replica_sets: list[Any]) -> str:
    numbers = sorted((revision_of(rs) for rs in replica_sets), reverse=True)
    return ", ".join(str(number) for number in numbers) or "none"


def is_paused(deployment: Any) -> bool:
    return bool(deployment.spec and deployment.spec.paused)


def paused_refusal(deployment_name: str, namespace: str) -> str:
    """`kubectl rollout undo` refuses here too: nothing would roll out."""
    return (
        f"Refused. The rollouts of {deployment_name!r} are paused, so a rollback "
        "would change the template and no pod. Resume them first: kubectl rollout "
        f"resume deployment/{deployment_name} -n {namespace}"
    )


_serializer: Any = None


def template_as_dict(template: Any) -> dict:
    """A pod template as plain JSON, with the controller's own label removed.

    `pod-template-hash` is computed and applied by the Deployment controller. It
    identifies the ReplicaSet the template belongs to, so copying it from an old
    ReplicaSet into the Deployment's template would be claiming to be that
    ReplicaSet. `kubectl rollout undo` strips it for the same reason.
    """
    global _serializer
    if _serializer is None:
        _serializer = client.ApiClient()

    body = _serializer.sanitize_for_serialization(template) or {}
    labels = (body.get("metadata") or {}).get("labels")
    if isinstance(labels, dict):
        labels.pop(POD_TEMPLATE_HASH, None)
    return body


def rollback_annotations(deployment: Any, replica_set: Any) -> dict[str, str]:
    """The Deployment's annotations after a rollback, computed as kubectl does.

    The Deployment keeps its own values for the keys in `ANNOTATIONS_TO_SKIP`
    (its revision counter, the last-applied configuration, the replica-count
    bookkeeping) and takes every other annotation from the target ReplicaSet,
    which the Deployment controller copied from the Deployment when it created
    that revision.
    """
    current_annotations = (
        (deployment.metadata.annotations or {}) if deployment.metadata else {}
    )
    target_annotations = (
        (replica_set.metadata.annotations or {}) if replica_set.metadata else {}
    )
    annotations = {
        key: current_annotations[key]
        for key in ANNOTATIONS_TO_SKIP
        if key in current_annotations
    }
    for key, value in target_annotations.items():
        if key not in ANNOTATIONS_TO_SKIP:
            annotations[key] = value
    return annotations


async def fetch_deployment(name: str, namespace: str) -> Any:
    conn = await current()
    try:
        return await call(
            conn.apps_v1.read_namespaced_deployment, name=name, namespace=namespace
        )
    except ClusterError as err:
        if err.status == 404:
            raise ClusterError(
                f"No deployment named {name!r} in namespace {namespace!r}.", status=404
            ) from err
        raise


async def fetch_owned_replica_sets(deployment: Any, namespace: str) -> list[Any]:
    """List the deployment's ReplicaSets: selector to narrow, ownership to decide."""
    conn = await current()
    selector = deployment.spec.selector if deployment.spec else None
    match_labels = (selector.match_labels or {}) if selector else {}
    label_selector = ",".join(f"{k}={v}" for k, v in sorted(match_labels.items()))

    result = await call(
        conn.apps_v1.list_namespaced_replica_set,
        namespace=namespace,
        label_selector=label_selector,
    )
    return owned_replica_sets(list(result.items), deployment)


# --------------------------------------------------------------------------
# Tools
# --------------------------------------------------------------------------


@mcp.tool(title="Restart a pod", annotations=DESTRUCTIVE)
async def restart_pod(
    pod_name: str,
    approval: Annotated[ElicitationResult[Approval], Resolve(confirm_restart)],
    namespace: str = "default",
) -> RestartResult:
    """Restart a pod by deleting it, once a human approves.

    Kubernetes has no restart verb for a pod. Deleting one that a controller
    owns is the restart: the ReplicaSet notices the shortfall and creates a
    replacement. The replacement is a new pod with a new name and a new IP.

    The tool refuses if the pod has no controlling owner, because deleting a
    bare pod means it is simply gone. That case is not covered by the approval
    the human gave, so it is not something this tool will do on their behalf.

    Args:
        pod_name: Exact pod name, for example "checkout-7d8f9-abc12".
        namespace: Kubernetes namespace. Defaults to "default".
    """
    preview = preview_restart(pod_name, namespace)

    refused = _refusal(approval, f"deleting pod {pod_name}")
    if refused is not None:
        return RestartResult(
            approved=False,
            applied=False,
            pod=pod_name,
            namespace=namespace,
            controller="",
            outcome=refused,
            preview=preview,
            warnings=[],
        )

    conn = await current()
    try:
        pod = await call(
            conn.core_v1.read_namespaced_pod, name=pod_name, namespace=namespace
        )
    except ClusterError as err:
        if err.status == 404:
            return RestartResult(
                approved=True,
                applied=False,
                pod=pod_name,
                namespace=namespace,
                controller="",
                outcome=(
                    f"Nothing done. No pod named {pod_name!r} exists in namespace "
                    f"{namespace!r}."
                ),
                preview=preview,
                warnings=[],
            )
        raise

    controller = ""
    for ref in (pod.metadata.owner_references or []):
        if getattr(ref, "controller", False):
            controller = f"{ref.kind}/{ref.name}"
            break

    if not controller:
        return RestartResult(
            approved=True,
            applied=False,
            pod=pod_name,
            namespace=namespace,
            controller="",
            outcome=(
                f"Refused. Pod {pod_name!r} has no controlling owner, so deleting it "
                "would not restart it, it would remove it permanently. Delete it "
                "with kubectl if that is genuinely what you want."
            ),
            preview=preview,
            warnings=[
                "A pod with no controller is usually either created by hand or "
                "left behind by a deleted controller."
            ],
        )

    # The pod that was just read, and not whichever pod has its name by now.
    await call(
        conn.core_v1.delete_namespaced_pod,
        name=pod_name,
        namespace=namespace,
        body=client.V1DeleteOptions(
            preconditions=client.V1Preconditions(uid=pod.metadata.uid)
        ),
    )

    note = _note(approval)
    log.info(
        "deleted pod %s/%s owned by %s, reason=%s",
        namespace,
        pod_name,
        controller,
        note or "(none)",
    )

    # Verify rather than assume. Kubernetes accepting a delete means the object
    # is marked for deletion, not that it is gone or that a replacement exists.
    warnings: list[str] = []
    try:
        after = await call(
            conn.core_v1.read_namespaced_pod, name=pod_name, namespace=namespace
        )
        if after.metadata.uid != pod.metadata.uid:
            state = "It is gone, and a new pod already has its name."
        elif after.metadata.deletion_timestamp:
            state = "It is terminating."
        else:
            state = "It is still present with no deletion timestamp."
    except ClusterError as err:
        if err.status == 404:
            state = "It is gone."
        else:
            state = f"The state after it could not be read ({err})."
            warnings.append("Could not read the pod back to confirm the delete.")

    outcome = (
        (
            f"Kubernetes accepted the deletion of pod {pod_name!r} in namespace "
            f"{namespace!r}. "
            if warnings
            else f"Deleted pod {pod_name!r} in namespace {namespace!r}. "
        )
        + f"{state} {controller} is responsible for creating the replacement; call "
        "list_pods to see it appear."
    )
    if note:
        outcome += f" Reason given: {note}"

    return RestartResult(
        approved=True,
        applied=True,
        pod=pod_name,
        namespace=namespace,
        controller=controller,
        outcome=outcome,
        preview=preview,
        warnings=warnings,
    )


@mcp.tool(title="Scale a deployment", annotations=SCALING)
async def scale_deployment(
    deployment_name: str,
    replicas: int,
    approval: Annotated[ElicitationResult[Approval], Resolve(confirm_scale)],
    namespace: str = "default",
) -> ScaleResult:
    """Set a deployment's replica count, once a human approves.

    The count is checked against a configured maximum before the human is asked,
    so an obviously wrong number is refused rather than put to a vote. Scaling
    to zero is allowed: stopping a service that is melting a database is a
    legitimate first response, and the preview says plainly that it will serve
    no traffic.

    Args:
        deployment_name: Name of the deployment, for example "checkout".
        replicas: Desired replica count. Must be between 0 and the configured
            maximum, which defaults to 20.
        namespace: Kubernetes namespace. Defaults to "default".
    """
    preview = preview_scale(deployment_name, replicas, namespace)

    refused = _refusal(
        approval, f"scaling {deployment_name} to {replicas} replica(s)"
    )
    if refused is not None:
        return ScaleResult(
            approved=False,
            applied=False,
            deployment=deployment_name,
            namespace=namespace,
            previous_replicas=-1,
            requested_replicas=replicas,
            observed_replicas=-1,
            outcome=refused,
            preview=preview,
            warnings=[],
        )

    conn = await current()
    deployment = await fetch_deployment(deployment_name, namespace)
    previous = (
        deployment.spec.replicas
        if deployment.spec and deployment.spec.replicas is not None
        else 0
    )

    if previous == replicas:
        return ScaleResult(
            approved=True,
            applied=False,
            deployment=deployment_name,
            namespace=namespace,
            previous_replicas=previous,
            requested_replicas=replicas,
            observed_replicas=previous,
            outcome=(
                f"Nothing to do. {deployment_name!r} is already set to {replicas} "
                "replica(s)."
            ),
            preview=preview,
            warnings=[],
        )

    await call(
        conn.apps_v1.patch_namespaced_deployment_scale,
        name=deployment_name,
        namespace=namespace,
        body={"spec": {"replicas": replicas}},
        _content_type="application/merge-patch+json",
    )

    note = _note(approval)
    log.info(
        "scaled deployment %s/%s from %s to %s, reason=%s",
        namespace,
        deployment_name,
        previous,
        replicas,
        note or "(none)",
    )

    # Accepted is all we know until the deployment has been read again.
    warnings: list[str] = []
    try:
        after = await fetch_deployment(deployment_name, namespace)
        observed = after.spec.replicas
        direction = "up" if replicas > previous else "down"
        outcome = (
            f"Scaled {deployment_name!r} {direction} from {previous} to {replicas} "
            f"replica(s) in namespace {namespace!r}. spec.replicas now reads "
            f"{observed}. The pods themselves take time to follow; call list_pods to "
            "watch them converge."
        )
        if observed != replicas:
            warnings.append(
                f"The deployment reads back as {observed} replica(s), not {replicas}. "
                "A HorizontalPodAutoscaler or an admission webhook may be overriding "
                "this setting."
            )
    except ClusterError as err:
        observed = -1
        outcome = (
            f"Kubernetes accepted the change of {deployment_name!r} from {previous} to "
            f"{replicas} replica(s) in namespace {namespace!r}. The state after it "
            f"could not be read ({err}). Call list_deployments to check the count."
        )
        warnings.append("Could not read the deployment back to confirm the new count.")

    if note:
        outcome += f" Reason given: {note}"

    return ScaleResult(
        approved=True,
        applied=True,
        deployment=deployment_name,
        namespace=namespace,
        previous_replicas=previous,
        requested_replicas=replicas,
        observed_replicas=observed,
        outcome=outcome,
        preview=preview,
        warnings=warnings,
    )


@mcp.tool(title="Show rollout history", annotations=READ_ONLY)
async def get_rollout_history(
    deployment_name: str, namespace: str = "default"
) -> RolloutHistory:
    """List a deployment's revisions, newest first.

    Each revision is a ReplicaSet the Deployment controller kept. Call this
    before `rollback_deployment` to see which revision you are going back to and
    what image it was running.

    The listing is filtered by controller owner reference, not only by label
    selector. Two deployments that select the same labels would otherwise appear
    in each other's history.

    Args:
        deployment_name: Name of the deployment.
        namespace: Kubernetes namespace. Defaults to "default".
    """
    deployment = await fetch_deployment(deployment_name, namespace)
    current_revision = revision_of(deployment)
    replica_sets = await fetch_owned_replica_sets(deployment, namespace)

    revisions = [
        RolloutRevision(
            revision=revision_of(rs),
            images=images_of(rs.spec.template if rs.spec else None),
            replicas=(rs.status.replicas or 0) if rs.status else 0,
            ready_replicas=(rs.status.ready_replicas or 0) if rs.status else 0,
            created=timestamp(rs.metadata.creation_timestamp),
            current=revision_of(rs) == current_revision,
            replica_set=rs.metadata.name,
        )
        for rs in replica_sets
    ]
    revisions.sort(key=lambda r: r.revision, reverse=True)

    return RolloutHistory(
        deployment=deployment_name,
        namespace=namespace,
        current_revision=current_revision,
        revisions=revisions,
    )


@mcp.tool(title="Roll back a deployment", annotations=DESTRUCTIVE)
async def rollback_deployment(
    deployment_name: str,
    target: Annotated[RollbackTarget, Resolve(find_rollback_target)],
    approval: Annotated[ElicitationResult[Approval], Resolve(confirm_rollback)],
    namespace: str = "default",
    revision: int = 0,
) -> RollbackResult:
    """Roll a deployment back to a previous revision, once a human approves.

    **What this restores.** The whole pod template. The patch is a JSON Patch,
    the one `kubectl rollout undo` sends: it replaces `/spec/template` outright
    with the template from the target revision's ReplicaSet, and
    `/metadata/annotations` with that ReplicaSet's annotations, the reason for
    the rollback recorded as `kubernetes.io/change-cause`. Images,
    command, args, environment variables, resource requests and limits, probes,
    volumes, and securityContext all go back together. A rollback that restored
    only the container image would report success while leaving the environment
    variable that actually broke the service in place, and the incident would
    continue with everyone believing it was over.

    **What this does not restore.** `spec.replicas`, which lives outside the pod
    template and is deliberately left alone. Deployment-level fields such as
    `spec.strategy` and `minReadySeconds`. Labels on the Deployment object,
    and its revision and bookkeeping annotations. And everything the template
    merely references: ConfigMaps, Secrets, PersistentVolumeClaims, Services, and
    any HorizontalPodAutoscaler. The same lists are returned in `restored` and
    `not_restored` so the answer travels with the result.

    The human is asked about one revision, by number and with its images, and that
    revision is the one restored. If it has left the history since, nothing is
    changed. A deployment whose rollouts are paused is refused.

    Args:
        deployment_name: Name of the deployment.
        namespace: Kubernetes namespace. Defaults to "default".
        revision: Revision number to return to. 0, the default, means the
            revision immediately before the current one. Use
            `get_rollout_history` to see what is available.
    """
    preview = preview_rollback(deployment_name, namespace, target)

    refused = _refusal(
        approval, f"rolling {deployment_name} back to revision {target.revision}"
    )
    if refused is not None:
        return _rollback_not_applied(
            deployment_name, namespace, preview, refused, approved=False
        )

    # Look again. The target was found before the question on a connection that
    # asks in the middle of the call, and a moment ago on one that retries.
    conn = await current()
    deployment = await fetch_deployment(deployment_name, namespace)
    current_revision = revision_of(deployment)
    previous_images = images_of(
        deployment.spec.template if deployment.spec else None
    )
    if is_paused(deployment):
        return _rollback_not_applied(
            deployment_name,
            namespace,
            preview,
            paused_refusal(deployment_name, namespace),
            approved=True,
            from_revision=current_revision,
            previous_images=previous_images,
        )

    replica_sets = await fetch_owned_replica_sets(deployment, namespace)
    source = next((rs for rs in replica_sets if target_from(rs) == target), None)
    if source is None:
        return _rollback_not_applied(
            deployment_name,
            namespace,
            preview,
            (
                f"Refused. The approved revision {target.revision} is no longer in the "
                f"history of {deployment_name!r}. Available revisions: "
                f"{revisions_text(replica_sets)}. Call the tool again to be asked "
                "about one of them."
            ),
            approved=True,
            from_revision=current_revision,
            previous_images=previous_images,
        )

    template = template_as_dict(source.spec.template)
    note = _note(approval)

    # The Deployment's annotations as `kubectl rollout undo` computes them, with
    # the reason for this rollback as the change cause. It goes on the
    # Deployment, not into the template: the template stays byte for byte the
    # target revision's, so the controller reuses that revision's ReplicaSet,
    # and the ReplicaSet inherits the cause, where `kubectl rollout history`
    # reads it.
    annotations = rollback_annotations(deployment, source)
    annotations[CHANGE_CAUSE_ANNOTATION] = (
        f"rollback to revision {target.revision} via k8s-responder"
        + (f": {note}" if note else "")
    )

    # JSON Patch `replace`, not a strategic merge. A strategic merge patch
    # merges lists by key, so a container's environment variable that exists in
    # the current template and not in the target would survive the rollback.
    # `replace` swaps the whole subtree, which is the only thing that means
    # "put it back the way it was". The two operations are the two kubectl sends.
    patch = [
        {"op": "replace", "path": "/spec/template", "value": template},
        {"op": "replace", "path": "/metadata/annotations", "value": annotations},
    ]

    await call(
        conn.apps_v1.patch_namespaced_deployment,
        name=deployment_name,
        namespace=namespace,
        body=patch,
        _content_type="application/json-patch+json",
    )

    log.info(
        "rolled back deployment %s/%s from revision %s to %s, reason=%s",
        namespace,
        deployment_name,
        current_revision,
        target.revision,
        note or "(none)",
    )

    restored_images = images_of(source.spec.template)
    done = (
        f"Rolled {deployment_name!r} back from revision {current_revision} to "
        f"{target.revision} in namespace {namespace!r}, by replacing the entire pod "
        "template. Kubernetes now rolls the pods according to the deployment's "
        "strategy; call"
    )
    warnings: list[str] = []
    try:
        after = await fetch_deployment(deployment_name, namespace)
        observed = images_of(after.spec.template if after.spec else None)
        if observed and observed != restored_images:
            warnings.append(
                f"The deployment reads back with images {observed}, not "
                f"{restored_images}. Something else may have written to it."
            )
    except ClusterError as err:
        done = (
            f"Kubernetes accepted the rollback of {deployment_name!r} from revision "
            f"{current_revision} to {target.revision} in namespace {namespace!r}. The "
            f"state after it could not be read ({err}). Call"
        )
        warnings.append("Could not read the deployment back to confirm the rollback.")

    replicas_now = (
        deployment.spec.replicas
        if deployment.spec and deployment.spec.replicas is not None
        else 0
    )
    warnings.append(
        f"spec.replicas was left at {replicas_now}. A rollback does not restore "
        "the replica count."
    )

    outcome = f"{done} list_pods and list_deployments to watch it finish."
    if note:
        outcome += f" Reason given: {note}"

    return RollbackResult(
        approved=True,
        applied=True,
        deployment=deployment_name,
        namespace=namespace,
        from_revision=current_revision,
        to_revision=target.revision,
        previous_images=previous_images,
        restored_images=restored_images,
        restored=list(RESTORED_BY_ROLLBACK),
        not_restored=list(NOT_RESTORED_BY_ROLLBACK),
        outcome=outcome,
        preview=preview,
        warnings=warnings,
    )


def _rollback_not_applied(
    deployment_name: str,
    namespace: str,
    preview: ChangePreview,
    outcome: str,
    approved: bool,
    from_revision: int = 0,
    previous_images: list[str] | None = None,
) -> RollbackResult:
    """A rollback that did not happen, still carrying its preview and scope."""
    return RollbackResult(
        approved=approved,
        applied=False,
        deployment=deployment_name,
        namespace=namespace,
        from_revision=from_revision,
        to_revision=0,
        previous_images=previous_images or [],
        restored_images=[],
        restored=list(RESTORED_BY_ROLLBACK),
        not_restored=list(NOT_RESTORED_BY_ROLLBACK),
        outcome=outcome,
        preview=preview,
        warnings=[],
    )
